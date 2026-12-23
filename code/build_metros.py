# Written by AI
# Builds one TopoJSON file per metro for the housing maps website (data/).
# Tracts: HHUUD10 (fixed 2010 boundaries). Water: TIGER 2019. City limits: Census 2019 cartographic boundaries.
# Usage: python build_metros.py HHUUD10.gdb CACHE_DIR 35620 38060 12420   (CBSA codes; none = all top 40)

import io, json, subprocess, sys, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import geopandas as gpd, pandas as pd
from shapely.geometry import MultiPolygon, Polygon, box

GDB, CACHE, CODES = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
SITE = Path(__file__).resolve().parents[1]
WINDOW = (400e3, 800e3 / 3)          # one window for all metros in meters: the smallest round size that fits all 40
LABEL_POP = 50_000                   # label the cities the metro is named for and those with more people than this in 2020
TOWN_STATES = {"09", "23", "25", "26", "33", "34", "36", "42", "44", "50"}  # New England, NY, NJ, PA, MI
CACHE.mkdir(exist_ok=True)


def fetch(url):
    f = CACHE / url.split("/")[-1]
    if not f.exists():
        urllib.request.urlretrieve(url, f)
    return f


# Canada and Mexico, so that land across the border is not drawn as water ----
NE = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_"
foreign = gpd.read_file(fetch(NE + "admin_0_countries.geojson")).query("ADM0_A3 in ['CAN', 'MEX']")[["geometry"]]
lakes = gpd.read_file(fetch(NE + "lakes.geojson")).cx[-125:-65, 25:50][["geometry"]]

# Metro definitions (2023 delineation) and tracts ----
cbsa = pd.read_excel(fetch("https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2023/delineation-files/list1_2023.xlsx"), skiprows=2, dtype=str)
cbsa = cbsa[cbsa["Metropolitan/Micropolitan Statistical Area"] == "Metropolitan Statistical Area"]
cbsa = pd.DataFrame({"cty": cbsa["FIPS State Code"].str.zfill(2) + cbsa["FIPS County Code"].str.zfill(3),
                     "cbsa": cbsa["CBSA Code"], "name": cbsa["CBSA Title"]}).drop_duplicates("cty")
tracts = gpd.read_file(GDB, columns=["GEOID10", "hu00", "hu10", "hu19", "pdev01", "pdev11"])
tracts["GEOID10"] = tracts.GEOID10.str.zfill(11)
tracts["cty"] = tracts.GEOID10.str[:5]
tracts = tracts.merge(cbsa, on="cty", how="left")
hu20 = pd.read_csv(Path(__file__).with_name("units_2020.csv"), dtype={"GEOID10": str})  # from units_2020.py
tracts = tracts.merge(hu20, on="GEOID10", how="left").fillna({"hu20": 0})
tracts["pt"] = tracts.representative_point()
# Non-residential: Census special land-use codes (98xx), or never 100 housing units
tracts["nonres"] = (tracts.GEOID10.str[5:7].eq("98") | (tracts[["hu00", "hu10", "hu20"]].max(axis=1) < 100)).astype(int)
top40 = tracts.groupby("cbsa").hu00.sum().nlargest(40).index
people = json.loads(Path(__file__).with_name("population_2020.json").read_text())  # from population_2020.py; also orders the list of metros

# Land area of each tract in sq km (Census 2010 Gazetteer)
gaz = pd.read_csv(fetch("https://www2.census.gov/geo/docs/maps-data/data/gazetteer/Gaz_tracts_national.zip"), sep="\t",
                  dtype={"GEOID": str}, encoding="latin1")
tracts["km2"] = tracts.GEOID10.map(gaz.set_index("GEOID").ALAND / 1e6)
# Developed land, from the NLCD shares in HHUUD10. Growth is divided by developed land at the start of
# each decade (2001 and 2011), counting at least 1 sq km
# (or the whole tract, if smaller) and at least 10% of the tract, so that slivers of development do not spike
tracts["dev01"] = (100 * tracts.pdev01).round(1)
floor = pd.concat([tracts.km2.clip(upper=1), 0.1 * tracts.km2], axis=1).max(axis=1)
for y in ("01", "11"):
    tracts["dkm" + y] = pd.concat([tracts.km2 * tracts["pdev" + y], floor], axis=1).max(axis=1)

t = tracts[tracts.cbsa.isin(top40) & (tracts.nonres == 0) & (tracts.km2 > 0)]
print("highest units added per developed sq km:", ((t.hu10 - t.hu00) / t.dkm01).max(), ((t.hu20 - t.hu10) / t.dkm11).max())

# City (place) boundaries and housing units by place (tract-to-place crosswalk by Scott Markley) ----
places = gpd.read_file(fetch("https://www2.census.gov/geo/tiger/GENZ2019/shp/cb_2019_us_place_500k.zip"))
cross = pd.read_csv(fetch("https://raw.githubusercontent.com/snmarkley1/Tracts-by-Census-Place-Using-Centroids/main/file_download/tracts_by_place_centroid_USA_t2010_p2021.csv"), dtype=str)
cross["TRACTID"] = cross.TRACTID.str.zfill(11)
cross["GEOID"] = cross.TRACTID.str[:2] + cross.PLACEID.str.zfill(5)
cross = cross.merge(tracts[["GEOID10", "hu19", "cbsa"]], left_on="TRACTID", right_on="GEOID10")
place_units = cross.groupby(["cbsa", "GEOID"], as_index=False).hu19.sum()


states = gpd.read_file(fetch("https://www2.census.gov/geo/tiger/GENZ2019/shp/cb_2019_us_state_500k.zip"))
STATE = dict(zip(states.STATEFP, states.STUSPS))


# 2020 population of every place and county subdivision, from the state files that units_2020.py downloads
pop20 = {}
for f in CACHE.glob("??2020.pl.zip"):
    with zipfile.ZipFile(f).open(f"{f.name[:2]}geo2020.pl") as geo:
        for line in io.TextIOWrapper(geo, encoding="latin1"):
            v = line.split("|")
            if v[2] in ("060", "160") and v[3:5] == ["00", "00"]:
                pop20[v[9]] = int(v[90])


def build(code):
    metro = tracts[tracts.cbsa == code]
    title = metro.name.iloc[0]
    city = title.split(",")[0].split("-")[0].strip()
    city = city.split("/")[0]
    slug = city.lower().replace(".", "").replace(" ", "-")

    # Local transverse Mercator projection: north is up. The window is centered on the metro
    lonlat = metro.pt.set_crs(tracts.crs).to_crs(4326).union_all().centroid
    crs = f"+proj=tmerc +lat_0={lonlat.y} +lon_0={lonlat.x} +datum=NAD83 +units=m"
    x0, y0, x1, y1 = metro.to_crs(crs).total_bounds
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    crs = f"+proj=tmerc +lat_0={lonlat.y} +lon_0={lonlat.x} +x_0={-cx} +y_0={-cy} +datum=NAD83 +units=m"
    win = box(-WINDOW[0] / 2, -WINDOW[1] / 2, WINDOW[0] / 2, WINDOW[1] / 2)

    here = tracts.cx[slice(*gpd.GeoSeries([win.buffer(3e4)], crs=crs).to_crs(tracts.crs).total_bounds[[0, 2]]),
                     slice(*gpd.GeoSeries([win.buffer(3e4)], crs=crs).to_crs(tracts.crs).total_bounds[[1, 3]])]
    here = here.drop(columns="pt").to_crs(crs)
    here = here[here.intersects(win)]
    outside = here[here.cbsa != code][["geometry"]].clip(win).dissolve()
    abroad = foreign.clip(gpd.GeoSeries([win.buffer(3e4)], crs=crs).to_crs(4326).total_bounds).to_crs(crs)
    if len(abroad):                  # buffered to meet the more detailed U.S. border; tracts are drawn on top
        abroad["geometry"] = abroad.buffer(2e3)
        outside = pd.concat([outside, abroad[["geometry"]].overlay(lakes.to_crs(crs), how="difference").clip(win)]).dissolve()
    here = here[here.cbsa == code]

    # Water larger than 0.25 sq km in the metro's counties
    urls = [f"https://www2.census.gov/geo/tiger/TIGER2019/AREAWATER/tl_2019_{c}_areawater.zip" for c in here.cty.unique()]
    with ThreadPoolExecutor(8) as ex:
        water = pd.concat([gpd.read_file(f).to_crs(crs) for f in ex.map(fetch, urls)])

    water = water[water.intersects(win)].dissolve().explode()
    water = water[water.area > 2.5e5][["geometry"]].clip(win).dissolve()

    # Central city outline, and candidate labels: incorporated places, plus towns and townships where those are the
    # local governments.
    units = place_units[place_units.cbsa == code].merge(places, on="GEOID").sort_values("hu19", ascending=False)
    units = gpd.GeoDataFrame(units, crs=places.crs).to_crs(crs)
    units = units[(units.LSAD != "57") | units.NAME.isin(title.split(",")[0].split("-"))]  # census designated places only if in the metro's name
    central = units[units.NAME.str.startswith(city)].iloc[[0]]
    pts = metro[["hu19", "pt"]].set_geometry("pt", crs=tracts.crs).to_crs(crs)
    towns = [gpd.read_file(fetch(f"https://www2.census.gov/geo/tiger/GENZ2019/shp/cb_2019_{st}_cousub_500k.zip"))
             for st in metro.cty.str[:2].unique() if st in TOWN_STATES]
    if towns:
        towns = pd.concat(towns).query("LSAD in ['43', '44']").to_crs(crs)
        inside = gpd.sjoin(pts, towns[["GEOID", "geometry"]], predicate="within").groupby("GEOID").hu19.sum()
        towns = towns.assign(hu19=towns.GEOID.map(inside)).dropna(subset="hu19")
        units = pd.concat([units, towns[~towns.NAME.isin(units.NAME)]]).sort_values("hu19", ascending=False)
    parts = [Polygon(p.exterior) for p in central.geometry.explode() if p.area > 2e6]  # drop holes and specks from the outline
    units = units[(units.GEOID.map(pop20) > LABEL_POP) | units.NAME.isin(title.split(",")[0].split("-"))]
    outline = gpd.GeoDataFrame(geometry=[MultiPolygon(parts)], crs=crs)
    labels = []
    for r in pd.concat([central, units]).itertuples():
        p = r.geometry.centroid
        if not r.geometry.contains(p):  # inside the largest piece
            p = max(getattr(r.geometry, "geoms", [r.geometry]), key=lambda g: g.area).representative_point()
        name = r.NAME if labels else city
        if labels and name == city and r.STATEFP != central.STATEFP.iloc[0]:  # Kansas City, KS
            name = f"{name}, {STATE[r.STATEFP]}"
        if win.contains(p) and name not in [a["n"] for a in labels] and not (labels and r.GEOID == central.GEOID.iloc[0]):
            labels.append({"n": name, "x": round(p.x), "y": round(p.y)})

    # Simplify shared borders together, then write one TopoJSON per metro
    tmp = CACHE / slug
    tmp.mkdir(exist_ok=True)
    (here[["km2", "dkm01", "dkm11", "dev01", "hu00", "hu10", "hu20", "nonres", "geometry"]].clip(win)
     .round({"km2": 3, "dkm01": 3, "dkm11": 3, "hu00": 0, "hu10": 0}).to_file(tmp / "tracts.gpkg"))
    for name, layer, tol in [("tracts", None, 30), ("water", water, 60), ("city", outline, 60), ("outside", outside, 200)]:
        if layer is not None:
            layer.to_file(tmp / f"{name}.gpkg")
        gpd.read_file(tmp / f"{name}.gpkg").to_file(tmp / f"{name}.shp")
        subprocess.run(["npx", "mapshaper", tmp / f"{name}.shp", "-simplify", f"interval={tol}", "keep-shapes",
                        "-o", tmp / f"{name}.json", "format=topojson", "quantization=20000"], check=True, capture_output=True)
    layers = {k: json.loads((tmp / f"{k}.json").read_text()) for k in ("tracts", "water", "city", "outside")}
    out = {"name": city, "title": title, "labels": labels, **layers}
    f = SITE / "data" / f"{slug}.json"
    f.write_text(json.dumps(out, separators=(",", ":")))
    inside = metro.pt.set_crs(tracts.crs).to_crs(crs).within(win)
    print(slug, f"{f.stat().st_size / 1e6:.1f} MB", f"{metro.hu19[inside].sum() / metro.hu19.sum():.0%} of units in window",
          [a["n"] for a in labels[:8]], flush=True)
    return {"slug": slug, "name": city, "hu00": round(metro.hu00.sum()), "hu10": round(metro.hu10.sum()), "hu20": round(metro.hu20.sum()), **people[code]}


index = SITE / "data/index.json"
built = {m["slug"]: m for m in (json.loads(index.read_text()) if index.exists() else [])}
built |= {m["slug"]: m for m in map(build, CODES or top40)}
index.write_text(json.dumps(sorted(built.values(), key=lambda m: -m["pop"]), indent=0))

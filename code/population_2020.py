# Written by AI
# 2020 census population and land area (2023 Census Gazetteer) of each top-40 metro, and population of its main cities (site data input). Metros are summed from their counties.
# Cities: every place the metro is named for, then its largest other incorporated places, N_CITIES in all.
# Places are matched to a metro by their internal point.
# Run units_2020.py first: it downloads the state files. Usage: python population_2020.py HHUUD10.gdb CACHE_DIR

import io, json, re, sys, urllib.request, zipfile
from pathlib import Path
import geopandas as gpd, pandas as pd

GDB, CACHE = sys.argv[1], Path(sys.argv[2])
LIST = CACHE / "list1_2023.xlsx"  # metro definitions, from units_2020.py

cbsa = pd.read_excel(LIST, skiprows=2, dtype=str)
cbsa = cbsa[cbsa["Metropolitan/Micropolitan Statistical Area"] == "Metropolitan Statistical Area"]
cbsa = pd.DataFrame({"cty": cbsa["FIPS State Code"].str.zfill(2) + cbsa["FIPS County Code"].str.zfill(3),
                     "code": cbsa["CBSA Code"], "title": cbsa["CBSA Title"]}).drop_duplicates("cty")
tracts = gpd.read_file(GDB, columns=["GEOID10", "hu00"])
tracts["cty"] = tracts.GEOID10.str.zfill(11).str[:5]
tracts = tracts.merge(cbsa, on="cty")
tracts = tracts[tracts.code.isin(tracts.groupby("code").hu00.sum().nlargest(40).index)]
cbsa = cbsa[cbsa.code.isin(tracts.code)]

N_CITIES = 8

def named(title):  # the cities in a metro's name
    parts = title.split(",")[0].split("--" if "--" in title else "-")
    return [re.split("-", p)[0].strip() if "--" in title else p.strip() for p in parts]

NAMED = {n for t in cbsa.title for n in named(t)}
county, place = {}, []
for f in sorted(CACHE.glob("??2020.pl.zip")):
    st = f.name[:2]
    with zipfile.ZipFile(f).open(f"{st}geo2020.pl") as geo:
        for line in io.TextIOWrapper(geo, encoding="latin1"):
            v = line.split("|", 5)
            if v[2] not in ("050", "060", "160") or v[3:5] != ["00", "00"]:
                continue
            v = line.split("|")
            if v[2] == "050":
                county[v[9]] = int(v[90])
            else:  # kind 0 = incorporated place; 1 = town and 2 = census designated place, used only if a metro is named for it
                kind = 1 if v[2] == "060" else 2 if v[87].endswith("CDP") else 0
                if kind == 1 and not v[87].endswith(" town") or kind and v[86] not in NAMED:
                    continue
                name = re.split(r"-Davidson|/", v[86])[0].replace(" city (balance)", "").replace("'", "’")
                place.append((f"{name}, {st.upper()}", int(v[90]), kind, float(v[92]), float(v[93])))

assert set(cbsa.cty) <= set(county), set(cbsa.cty) - set(county)
place = pd.DataFrame(place, columns=["name", "pop", "kind", "lat", "lon"])
place = gpd.GeoDataFrame(place, geometry=gpd.points_from_xy(place.lon, place.lat), crs=4326).to_crs(tracts.crs)
place = gpd.sjoin(place, tracts[["code", "geometry"]], predicate="within").sort_values("kind").drop_duplicates(["name", "code"])

def official(title):  # en dashes; Census writes "--" where a city name has its own hyphen
    return title.replace("--", "–") if "--" in title else title.replace("-", "–")

# Land area in square km
gaz = CACHE / "2023_Gaz_cbsa_national.zip"
if not gaz.exists():
    urllib.request.urlretrieve(f"https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/{gaz.name}", gaz)
gaz = pd.read_csv(gaz, sep="\t", dtype={"GEOID": str}, encoding="latin1").rename(columns=str.strip)
land = gaz.set_index("GEOID").ALAND / 1e6

out = {}
for code, m in cbsa.groupby("code"):
    here = place[place.code == code].sort_values("pop", ascending=False)
    short = here["name"].str.rsplit(", ", n=1).str[0]
    names = [n.replace("'", "’") for n in named(m["title"].iloc[0])]
    is_named = short.isin(names) & ~short.duplicated()  # the largest place of that name
    assert set(names) <= set(short), set(names) - set(short)
    rest = here[~is_named & (here.kind == 0)]
    cities = pd.concat([here[is_named], rest.head(N_CITIES - is_named.sum())]).sort_values("pop", ascending=False)
    out[code] = {"title": official(m["title"].iloc[0]), "pop": sum(county[c] for c in m.cty),
                 "km2": round(land[code]),
                 "cities": [[n, int(p)] for n, p in zip(cities["name"], cities["pop"])]}
Path(__file__).with_suffix(".json").write_text(json.dumps(out, indent=0, ensure_ascii=False))

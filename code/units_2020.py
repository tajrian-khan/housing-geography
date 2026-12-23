# Written by AI
# 2020 census housing units on 2010 tracts, for the counties of the top-40 metros (site data input).
# Each 2020 block's count goes to the 2010 tract that contains the block's internal point.
# Usage: python units_2020.py HHUUD10.gdb CACHE_DIR

import io, sys, urllib.request, zipfile
from pathlib import Path
import geopandas as gpd, pandas as pd

GDB, CACHE = sys.argv[1], Path(sys.argv[2])
CACHE.mkdir(exist_ok=True)
LIST = CACHE / "list1_2023.xlsx"  # metro definitions, July 2023
if not LIST.exists():
    urllib.request.urlretrieve("https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2023/delineation-files/list1_2023.xlsx", LIST)
OUT = Path(__file__).resolve().parent / "units_2020.csv"
URL = "https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/{}/{}2020.pl.zip"

cbsa = pd.read_excel(LIST, skiprows=2, dtype=str)
cbsa = cbsa[cbsa["Metropolitan/Micropolitan Statistical Area"] == "Metropolitan Statistical Area"]
cbsa["cty"] = cbsa["FIPS State Code"].str.zfill(2) + cbsa["FIPS County Code"].str.zfill(3)
tracts = gpd.read_file(GDB, columns=["GEOID10", "hu00"])
tracts["GEOID10"] = tracts.GEOID10.str.zfill(11)
tracts["cty"] = tracts.GEOID10.str[:5]
tracts = tracts.merge(cbsa[["cty", "CBSA Code", "State Name"]].drop_duplicates("cty"), on="cty")
tracts = tracts[tracts["CBSA Code"].isin(tracts.groupby("CBSA Code").hu00.sum().nlargest(40).index)]

POSTAL = pd.read_csv(io.StringIO("""Alabama,al\nArizona,az\nCalifornia,ca\nColorado,co\nDelaware,de\nDistrict of Columbia,dc
Florida,fl\nGeorgia,ga\nIllinois,il\nIndiana,in\nKansas,ks\nKentucky,ky\nMaryland,md\nMassachusetts,ma\nMichigan,mi\nMinnesota,mn
Missouri,mo\nNevada,nv\nNew Hampshire,nh\nNew Jersey,nj\nNew York,ny\nNorth Carolina,nc\nOhio,oh\nOregon,or\nPennsylvania,pa
Rhode Island,ri\nSouth Carolina,sc\nTennessee,tn\nTexas,tx\nVirginia,va\nWashington,wa\nWest Virginia,wv\nWisconsin,wi"""),
                     header=None, index_col=0)[1]


def blocks(state):
    st, f = POSTAL[state], CACHE / f"{POSTAL[state]}2020.pl.zip"
    if not f.exists():
        urllib.request.urlretrieve(URL.format(state.replace(" ", "_"), st), f)
    keep, rows = set(tracts.cty[tracts["State Name"] == state]), []
    with zipfile.ZipFile(f).open(f"{st}geo2020.pl") as geo:
        for line in io.TextIOWrapper(geo, encoding="latin1"):
            if line[14:17] == "750" or "|750|" in line[:30]:
                v = line.split("|")
                if v[9][:5] in keep and v[91] != "0":
                    rows.append((int(v[91]), float(v[92]), float(v[93])))
    return pd.DataFrame(rows, columns=["hu20", "lat", "lon"])


out = []
for state, t in tracts.groupby("State Name"):
    b = blocks(state)
    b = gpd.GeoDataFrame(b[["hu20"]], geometry=gpd.points_from_xy(b.lon, b.lat), crs=4326).to_crs(t.crs)
    m = gpd.sjoin_nearest(b, t[["GEOID10", "geometry"]], distance_col="m").loc[lambda d: ~d.index.duplicated()]
    out.append(m.groupby("GEOID10").hu20.sum())
    print(state, len(b), b.hu20.sum(), "units;", m.hu20[m.m > 0].sum(), "outside any tract", flush=True)
hu20 = pd.concat(out).groupby(level=0).sum().reindex(tracts.GEOID10.unique(), fill_value=0)
hu20.rename_axis("GEOID10").to_csv(OUT)

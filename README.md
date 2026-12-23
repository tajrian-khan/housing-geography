# The Geography of New Housing in American Cities

Interactive census tract maps of the 40 largest US metros, showing where housing was in 2000 and where it was added in 2000–10 and 2010–20.

| Path | What it is |
|---|---|
| `index.html` | The whole website: plain HTML with no build step and no outside code |
| `data/` | One map file per metro, plus `index.json`, the list of metros with their summary statistics |
| `code/` | Python scripts that build `data/` |

## The maps

- **Housing density, 2000:** housing units per square km of land.
- **New housing, 2000–10 and 2010–20:** net housing units added per developed square km. Developed land is measured at the start of the decade (2001 and 2011). It counts as at least 1 square km (or the whole tract, if smaller) and at least 10% of the tract, so tracts with very little developed land do not spike.
- **Lost units:** tracts that lost more than 10% of their units. Smaller losses count as no change, and so do tracts with under 100 units at both ends.
- **Non-residential tracts:** tracts the Census codes as special land use (98xx), and tracts that never reach 100 units.

The 40 metros are those with the most housing units in 2000, using July 2023 metro definitions. All years use 2010 tract boundaries. Every metro uses the same color scales and distance scale, which are set at the top of the script in `index.html`.

## Data sources

| Data | Source |
|---|---|
| Housing units in 2000 and 2010, developed land, tract boundaries | HHUUD10, Markley et al. (2022), https://doi.org/10.1038/s41597-022-01184-x (data: https://osf.io/fzv5e/) |
| Housing units and population in 2020 | 2020 Census redistricting files (PL 94-171). Block counts are summed to 2010 tracts. |
| Land area | Census Gazetteer files, 2010 for tracts and 2023 for metros |
| Metro definitions | Census Bureau delineation file, July 2023 |
| City limits | Census cartographic boundary files, 2019 |
| Water | Census TIGER/Line, 2019 |
| Which city each tract is in | Scott Markley, https://github.com/snmarkley1/Tracts-by-Census-Place-Using-Centroids (CC BY 4.0) |
| Canada, Mexico and the Great Lakes | Natural Earth |

## Rebuilding the data

The website runs without this step. To rebuild `data/`, download the HHUUD10 geodatabase from https://osf.io/fzv5e/ and unzip it. The scripts download everything else into `cache/`. Python 3 and Node.js are needed.

    pip install geopandas pyogrio pandas openpyxl
    npm install mapshaper
    python code/units_2020.py HHUUD10.gdb cache        # 2020 housing units by tract
    python code/population_2020.py HHUUD10.gdb cache   # population and land area
    python code/build_metros.py HHUUD10.gdb cache      # all 40 metros
    python code/build_metros.py HHUUD10.gdb cache 12420   # or one metro, by its Census (CBSA) code

To see the site on your own computer, run `python -m http.server` in this folder and open http://localhost:8000. Opening `index.html` by double-clicking will not work, because browsers block pages opened that way from loading the data files.

## Replication data

The data for the paper is on Yale Dataverse: https://doi.org/10.60600/YU/WSDXCZ

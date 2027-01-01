"""Builds ../index.html from the files in this folder.

Run order:
  1. python municipal_export.py      (rebuilds the municipal and transfer-station CSVs from INEGI's ZIP)
  2. python build_preview.py         (checks the numbers, joins the map, writes the page)
The 2022 figures come from mexico-2022-comparison.csv (typed from INEGI's 2023 results presentation).
SEMARNAT's 2026 diagnostic figures come from semarnat-dbgir-2026-figures.csv (page numbers included);
SEMARNAT republishes INEGI's 2022 census data, so INEGI is the original source for most of them.
"""
import csv
import datetime
import json
import re
import html as htmllib
import statistics
from pathlib import Path

here = Path(__file__).resolve().parent


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def whole(text):
    return int(text) if text else 0


comparison_2022 = read_csv(here / "mexico-2022-comparison.csv")


def value_2022(topic, item):
    rows = [r for r in comparison_2022 if r["topic"] == topic and r["item"] == item]
    assert len(rows) == 1, (topic, item)
    return float(rows[0]["value"])


municipal = read_csv(here / "mexico-municipal-waste-2024.csv")
oaxaca = {r["cvegeo"]: r for r in municipal if r["state_code"] == "20"}
raw = json.loads((here / "oaxaca-raw.geojson").read_text())
population = {f["properties"]["cvegeo"]: int(f["properties"]["pob_total"]) for f in raw["features"]}
no_service = [r for r in oaxaca.values() if r["service_status"] == "no"]
assert len(no_service) == 118 and set(population) == set(oaxaca)
comparison = max(no_service, key=lambda row: population[row["cvegeo"]])
assert comparison["cvegeo"] == "20190" and population["20190"] == 22444

# Map features: join service data to the simplified boundaries by five-digit code.
features = json.loads((here / "oaxaca-slim.geojson").read_text())["features"]
assert len(features) == len(oaxaca) == 570
assert {f["properties"]["cvegeo"] for f in features} == set(oaxaca)
status = {"yes": "Service reported", "no": "No service reported", "unspecified": "Unspecified"}
name_count = {}
for row in oaxaca.values():
    name_count[row["municipality"]] = name_count.get(row["municipality"], 0) + 1
for feature in features:
    p = feature["properties"]
    code = p["cvegeo"]
    r = oaxaca[code]
    separate = (float(r["separate_share_of_own_collection_pct"]) if r["separate_share_of_own_collection_pct"]
                else 0 if r["separate_reported"] == "no" else None)
    # Names repeat in Oaxaca (two San Pedro Mixtepec, two San Juan Mixtepec): add the code only to those.
    label = r["municipality"] if name_count[r["municipality"]] == 1 else f'{r["municipality"]} ({code})'
    p.update(name=r["municipality"], label=label, status=status[r["service_status"]], separate=separate,
             population=population[code],
             access=float(r["population_access_pct"]) if r["population_access_pct"] else None)
assert sum(name_count[r["municipality"]] > 1 for r in oaxaca.values()) == 4

# National trend in reported daily collection.
timeline = []
for row in read_csv(here / "mexico-total-collection-2010-2024.csv"):
    year = int(row["reference_year"])
    weight = int(row["collected_kg_per_day"])
    timeline.append({"year": year, "thousandTonnes": weight / 1_000_000})
assert [x["year"] for x in timeline] == list(range(2010, 2025, 2))

# Chart 1: how many municipalities have a service, report separate pickup, or report no service.
groups = [
    ("Any collection service", sum(r["service_status"] == "yes" for r in municipal)),
    ("Separate pickup", sum(r["separate_reported"] == "yes" for r in municipal)),
    ("No collection service", sum(r["service_status"] == "no" for r in municipal)),
]
n = len(municipal)
assert n == 2478 and [x[1] for x in groups] == [2322, 222, 143]
summary = [{"label": name, "count": count, "share": count / n, "display": f"{count:,} · {count/n:.1%}"} for name, count in groups]

# Chart 1 (two small waffles, 100 squares each): one message per panel.
served_separate = sum(r["service_status"] == "yes" and r["separate_reported"] == "yes" for r in municipal)
unserved_count = sum(r["service_status"] == "no" for r in municipal)
unspecified_count = sum(r["service_status"] == "unspecified" for r in municipal)
served_count = sum(r["service_status"] == "yes" for r in municipal)
assert (served_count, served_separate, unserved_count, unspecified_count) == (2322, 222, 143, 13)
assert served_count + unserved_count + unspecified_count == n == 2478


def panel(key, title_count, subtitle, groups):
    squares = []
    cursor = 0
    for label, color, k in groups:
        for _ in range(k):
            squares.append({"col": cursor % 10, "row": cursor // 10, "label": label})
            cursor += 1
    assert cursor == 100
    return {"key": key, "title": f"{title_count} of every 100", "subtitle": subtitle,
            "groups": [{"label": g[0], "color": g[1]} for g in groups], "squares": squares}


served_squares = round(100 * served_count / n)          # 94
separate_squares = round(100 * served_separate / n)      # 9
waffle = {
    "panels": [
        panel("service", served_squares, "municipalities reported a collection service",
              [("Service reported", "#1d6f82", served_squares), ("No service reported", "#d9642a", 100 - served_squares)]),
        panel("separate", separate_squares, "reported separate collection",
              [("Separate collection reported", "#1d6f82", separate_squares), ("No separate collection reported", "#dcd8cc", 100 - separate_squares)]),
    ],
    "unspecified": unspecified_count,
    "table": [
        {"label": "Reported a collection service", "count": served_count, "share": served_count / n},
        {"label": "Reported no collection service", "count": unserved_count, "share": unserved_count / n},
        {"label": "Service status not given", "count": unspecified_count, "share": unspecified_count / n},
        {"label": "Reported separate collection", "count": served_separate, "share": served_separate / n},
    ],
}
assert served_squares == 94 and separate_squares == 9

# Chart 2: share of each area's reported collected weight that was picked up separately.
def weight_share(rows):
    separate = sum(whole(r["separate_kg_per_day"]) for r in rows)
    collected = sum(whole(r["collected_kg_per_day"]) for r in rows)
    return separate, collected

area_rows = [
    ("Mexico City", [r for r in municipal if r["state_code"] == "09"], "area"),
    ("Oaxaca", [r for r in municipal if r["state_code"] == "20"], "area"),
    ("Oaxaca excluding Oaxaca de Juárez", [r for r in municipal if r["state_code"] == "20" and r["cvegeo"] != "20067"], "area"),
    ("Mexico overall, 2024", municipal, "national"),
    ("Mexico excluding Mexico City", [r for r in municipal if r["state_code"] != "09"], "area"),
]
areas = []
for label, rows, kind in area_rows:
    separate, collected = weight_share(rows)
    areas.append({"label": label, "lines": label.replace(" excluding ", " excluding|"), "kind": kind, "share": separate / collected, "display": f"{separate / collected:.1%}",
                  "separateTonnes": round(separate / 1000), "collectedTonnes": round(collected / 1000)})
expected = {"Mexico City": 0.8635, "Oaxaca": 0.5086, "Oaxaca excluding Oaxaca de Juárez": 0.299,
            "Mexico overall, 2024": 0.1536, "Mexico excluding Mexico City": 0.0368}
for item in areas:
    assert abs(item["share"] - expected[item["label"]]) < 0.0006, item
shares_sorted = sorted(areas, key=lambda item: -item["share"])
areas = shares_sorted
share_2022 = value_2022("separate_share_of_weight", "Mexico")
assert abs(value_2022("separate_kg_per_day", "Mexico") / value_2022("collected_kg_per_day", "Mexico") - share_2022) < 0.001
areas.append({"label": "Mexico overall, 2022", "lines": "Mexico overall, 2022", "kind": "national2022", "share": share_2022,
              "display": f"{share_2022:.1%}", "separateTonnes": round(value_2022("separate_kg_per_day", "Mexico") / 1000),
              "collectedTonnes": round(value_2022("collected_kg_per_day", "Mexico") / 1000)})
areas.sort(key=lambda item: -item["share"])
assert [a["label"] for a in areas][:3] == ["Mexico City", "Oaxaca", "Oaxaca excluding Oaxaca de Juárez"]

# Chart 3: where the 143 municipalities without a service are, by state.
short_names = {"Veracruz de Ignacio de la Llave": "Veracruz", "Michoacán de Ocampo": "Michoacán",
               "Coahuila de Zaragoza": "Coahuila"}
by_state = {}
for r in municipal:
    entry = by_state.setdefault(r["state"], {"without": 0, "total": 0})
    entry["total"] += 1
    entry["without"] += r["service_status"] == "no"
ranked = sorted(by_state.items(), key=lambda kv: (-kv[1]["without"], kv[0]))
top = ranked[:5]
others = ranked[5:]
assert top[0][0] == "Oaxaca" and top[0][1] == {"without": 118, "total": 570}
unserved_2022 = {r["item"]: int(r["value"]) for r in comparison_2022
                 if r["topic"] == "unserved_jurisdictions" and r["item"] != "Mexico"}
assert sum(unserved_2022.values()) == 150 == int(value_2022("unserved_jurisdictions", "Mexico"))
states = []
named_2022 = 0
for name, v in top:
    states.append({"label": short_names.get(name, name), "year": "2024", "count": v["without"], "total": v["total"],
                   "display": f'{v["without"]} of {v["total"]:,}'})
    count_2022 = unserved_2022[short_names.get(name, name)]
    named_2022 += count_2022
    states.append({"label": short_names.get(name, name), "year": "2022", "count": count_2022, "total": None,
                   "display": f"{count_2022}"})
other_without = sum(v["without"] for _, v in others)
other_total = sum(v["total"] for _, v in others)
states.append({"label": "All other states", "year": "2024", "count": other_without, "total": other_total,
               "display": f"{other_without} of {other_total:,}"})
states.append({"label": "All other states", "year": "2022", "count": 150 - named_2022, "total": None,
               "display": f"{150 - named_2022}"})
assert sum(s["count"] for s in states if s["year"] == "2024") == 143
assert sum(s["count"] for s in states if s["year"] == "2022") == 150

# Chart 3: tile-grid map of Mexico's 32 states (approximate geography, one equal tile per state).
tile_layout = {  # INEGI state code: (abbreviation, column, row)
    "02": ("BC", 0, 0), "26": ("SON", 1, 0), "08": ("CHIH", 2, 0), "05": ("COAH", 3, 0), "19": ("NL", 4, 0), "28": ("TAMPS", 5, 0),
    "03": ("BCS", 0, 1), "25": ("SIN", 1, 1), "10": ("DGO", 2, 1), "32": ("ZAC", 3, 1), "24": ("SLP", 4, 1), "30": ("VER", 6, 1),
    "18": ("NAY", 1, 2), "14": ("JAL", 2, 2), "01": ("AGS", 3, 2), "11": ("GTO", 4, 2), "22": ("QRO", 5, 2), "13": ("HGO", 6, 2), "31": ("YUC", 10, 2),
    "06": ("COL", 1, 3), "16": ("MICH", 2, 3), "15": ("MEX", 4, 3), "09": ("CDMX", 5, 3), "29": ("TLAX", 6, 3), "21": ("PUE", 7, 3),
    "27": ("TAB", 8, 3), "04": ("CAMP", 9, 3), "23": ("QROO", 10, 3),
    "12": ("GRO", 3, 4), "17": ("MOR", 5, 4), "20": ("OAX", 7, 4), "07": ("CHIS", 8, 4),
}
assert len(tile_layout) == 32 and len({(c, r) for _, c, r in tile_layout.values()}) == 32
state_rows = read_csv(here / "mexico-state-waste-2024.csv")
code_2022 = {"20": "Oaxaca", "21": "Puebla", "30": "Veracruz", "07": "Chiapas", "12": "Guerrero", "13": "Hidalgo",
             "24": "San Luis Potosí", "28": "Tamaulipas", "31": "Yucatán"}
tiles = []
for r in state_rows:
    abbr, col, row = tile_layout[r["state_code"]]
    tiles.append({"code": r["state_code"], "name": r["state"], "abbr": abbr, "col": col, "row": row,
                  "municipalities": int(r["municipalities"]), "without": int(r["without_collection"]),
                  "withSeparate": int(r["with_separate_collection"]),
                  "sharePct": float(r["separate_share_of_reported_collection_pct"]),
                  "unserved2022": unserved_2022.get(code_2022.get(r["state_code"], ""), 0)})
assert len(tiles) == 32 and sum(t["without"] for t in tiles) == 143 and sum(t["unserved2022"] for t in tiles) == 150
by_code = {t["code"]: t for t in tiles}
assert abs(by_code["09"]["sharePct"] - 86.35) < 0.01 and by_code["20"]["without"] == 118 and by_code["20"]["unserved2022"] == 127

# Chart 5: what municipalities without a service reported residents do (more than one answer is possible).
unserved_codes = {r["cvegeo"] for r in municipal if r["service_status"] == "no"}
with __import__("zipfile").ZipFile(here / "conjunto_de_datos_rec_rsu_cngmd2025_csv.zip") as archive:
    service_rows = list(csv.DictReader(__import__("io").StringIO(
        archive.read("conjunto_de_datos/servicio_cngmd2025.csv").decode("utf-8-sig"))))
unserved = [r for r in service_rows if r["serv_rec"] == "2"]
assert len(unserved) == 143 and {r["cvegeo"] for r in unserved} == unserved_codes
practice_fields = [
    ("quema", "Burn waste"),
    ("bas_terr", "Leave organic waste on land"),
    ("bas_sepa", "Sort inorganic waste to sell"),
    ("enterrar", "Bury waste"),
    ("bas_tira", "Dump in an open dump"),
    ("bas_otro", "Other practice"),
    ("bar_grie", "Dump in a ravine or crack"),
]
practice_fields.append(("bas_rio", "Dump in a river or stream"))
practice_breaks = {"Leave organic waste on land": "Leave organic waste|on land", "Sort inorganic waste to sell": "Sort inorganic waste|to sell",
                   "Dump in a ravine or crack": "Dump in a ravine|or crack", "Dump in a river or stream": "Dump in a river|or stream"}
practices_2024 = []
for field, label in practice_fields:
    count = sum(r[field].strip() == "1" for r in unserved)
    practices_2024.append((label, count))
practices_2024.sort(key=lambda item: (-item[1], item[0]))
practices = []
for label, count in practices_2024:
    lines = practice_breaks.get(label, label)
    practices.append({"label": label, "lines": lines, "year": "2024", "count": count, "denominator": 143, "display": f"{count} of 143"})
    count_2022 = int(value_2022("practice", label))
    practices.append({"label": label, "lines": lines, "year": "2022", "count": count_2022, "denominator": 150, "display": f"{count_2022} of 150"})
dumbbell = []
for label, _count in practices_2024:
    p24 = next(p for p in practices if p["label"] == label and p["year"] == "2024")
    p22 = next(p for p in practices if p["label"] == label and p["year"] == "2022")
    dumbbell.append({"label": label, "lines": p24["lines"], "c2022": p22["count"], "c2024": p24["count"],
                     "d2022": p22["display"], "d2024": p24["display"]})
counts = {p["label"]: p["count"] for p in practices if p["year"] == "2024"}
assert counts["Burn waste"] == 124 and counts["Bury waste"] == 61 and counts["Dump in an open dump"] == 58

# Chart 6: transfer stations that reported sorting.
station_rows = read_csv(here / "mexico-transfer-stations-2024.csv")
stations_total = sum(int(r["stations"]) for r in station_rows)
stations_sorting = sum(int(r["with_sorting"]) for r in station_rows)
assert (stations_total, stations_sorting) == (169, 39)
stations = [
    {"label": "Reported sorting", "count": stations_sorting, "display": f"{stations_sorting} of {stations_total}"},
    {"label": "Did not report sorting", "count": stations_total - stations_sorting,
     "display": f"{stations_total - stations_sorting} of {stations_total}"},
]

station_dots = []
ordered_states = sorted(station_rows, key=lambda r: (-int(r["stations"]), r["state"]))
for order, r in enumerate(ordered_states):
    total, sorting = int(r["stations"]), int(r["with_sorting"])
    for i in range(total):
        station_dots.append({"state": short_names.get(r["state"], r["state"]), "order": order, "idx": i + 1, "sorting": i < sorting,
                             "status": "Reported sorting" if i < sorting else "Did not report sorting"})
assert len(station_dots) == 169 and sum(d["sorting"] for d in station_dots) == 39
def ring_centroid(ring):
    area = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if area == 0:
        return ring[0][0], ring[0][1], 0.0
    return cx / (3 * area), cy / (3 * area), abs(area) / 2


def feature_centroid(geometry):
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    best = max((ring_centroid([tuple(p[:2]) for p in poly[0]]) for poly in polygons), key=lambda c: c[2])
    return best[0], best[1]


centroids = []
for feature in features:
    p = feature["properties"]
    lon, lat = feature_centroid(feature["geometry"])
    centroids.append({"code": p["cvegeo"], "label": p["label"], "pop": p["population"], "status": p["status"],
                      "access": p["access"], "lon": round(lon, 4), "lat": round(lat, 4)})
assert len(centroids) == 570 and all(-99 < c["lon"] < -94 and 15 < c["lat"] < 19 for c in centroids)
raw_points = json.loads((here / "opening-points.geojson").read_text())["features"]
points = [{"code": f["properties"]["cvegeo"], "number": 1 if f["properties"]["cvegeo"] == "20067" else 2,
           "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]} for f in raw_points]
assert {p["number"] for p in points} == {1, 2}

# Context figures shown under the state chart, the map and the station chart.
semarnat = read_csv(here / "semarnat-dbgir-2026-figures.csv")


def semarnat_value(topic, item="Mexico"):
    rows = [r for r in semarnat if r["topic"] == topic and r["item"] == item]
    assert len(rows) == 1, (topic, item)
    return float(rows[0]["value"])


assert semarnat_value("unserved_jurisdictions") == value_2022("unserved_jurisdictions", "Mexico") == 150
assert round(semarnat_value("collected") * 1000) == round(value_2022("collected_kg_per_day", "Mexico") / 1000) * 1000
assert semarnat_value("transfer_stations") == 132 and semarnat_value("transfer_stations_with_separation") == 43

unserved_pop_2022 = value_2022("population_in_unserved_jurisdictions", "Mexico")
oaxaca_pop_2022 = value_2022("population_in_unserved_jurisdictions", "Oaxaca")
unserved_codes_oax = [c for c, r in oaxaca.items() if r["service_status"] == "no"]
oaxaca_total = sum(population.values())
oaxaca_unserved_pop = sum(population[c] for c in unserved_codes_oax)
assert oaxaca_total == 4132148 and oaxaca_unserved_pop == 386640
with_estimate = [(population[c], float(r["population_access_pct"])) for c, r in oaxaca.items()
                 if r["service_status"] == "yes" and r["population_access_pct"]]
weighted_access = sum(p * a for p, a in with_estimate) / sum(p for p, _ in with_estimate)
median_access = statistics.median(a for _, a in with_estimate)
people_without_access = sum(p * (1 - a / 100) for p, a in with_estimate)
assert len(with_estimate) == 442 and abs(weighted_access - 75.3) < 0.1

def n(value):
    return f"{int(round(value)):,}"

facts = {
    "states": {
        "title": "Residents of municipalities that reported no collection service",
        "items": [
            {"label": "Mexico, 2022 (CONAPO 2022 population)", "value": n(unserved_pop_2022)},
            {"label": "Share of Mexico's 2022 population", "value": f"{100 * unserved_pop_2022 / semarnat_value('population'):.2f}%"},
            {"label": "Oaxaca, 2022 (127 municipalities)", "value": n(oaxaca_pop_2022)},
            {"label": "Oaxaca, 2024 (118 municipalities, 2020 census)", "value": n(oaxaca_unserved_pop)},
            {"label": "Share of Oaxaca's 2020 population", "value": f"{100 * oaxaca_unserved_pop / oaxaca_total:.1f}%"},
        ],
        "source": [("INEGI, CNGMD 2023 results presentation", "https://en.www.inegi.org.mx/contenidos/programas/cngmd/2023/doc/cngmd2023_resultados_geogr_amb.pdf"),
                   ("INEGI, 2020 population census", "https://www.inegi.org.mx/programas/ccpv/2020/")],
    },
    "map": {
        "title": "Oaxaca: estimated access in municipalities that reported a service and gave an estimate",
        "items": [
            {"label": "Municipalities with a reported service", "value": f"{len(with_estimate)} (all gave an estimate)"},
            {"label": "Residents they cover (2020 census)", "value": f"{100 * sum(p for p, _ in with_estimate) / oaxaca_total:.1f}% of Oaxaca"},
            {"label": "Median municipality's estimate", "value": f"{median_access:.0f}%"},
            {"label": "Resident-weighted estimate", "value": f"{weighted_access:.1f}%"},
            {"label": "Residents estimated without access there", "value": f"about {n(round(people_without_access, -3))}"},
        ],
        "source": [("INEGI, CNGMD 2025 microdata", "https://www.inegi.org.mx/programas/cngmd/2025/"),
                   ("INEGI, 2020 population census", "https://www.inegi.org.mx/programas/ccpv/2020/")],
    },
    "stations": {
        "title": "After collection, 2022 reference year (SEMARNAT's 2026 diagnostic, using INEGI's 2023 census)",
        "items": [
            {"label": "Transfer stations", "value": n(semarnat_value("transfer_stations"))},
            {"label": "Of which with separation", "value": n(semarnat_value("transfer_stations_with_separation"))},
            {"label": "Sorting plants (a different facility type)", "value": n(semarnat_value("sorting_plants"))},
            {"label": "Composting facilities", "value": n(semarnat_value("composting_facilities"))},
            {"label": "Final disposal sites", "value": n(semarnat_value("final_disposal_sites"))},
            {"label": "Of which sanitary landfills", "value": n(semarnat_value("sanitary_landfills"))},
        ],
        "source": [("SEMARNAT, Diagnóstico Básico para la Gestión Integral de los Residuos 2026, pp. 31 and 55", "https://www.gob.mx/cms/uploads/attachment/file/1078946/Diagn_stico_B_sico_Gesti_n_Integral_Residuos.pdf"),
                   ("Original source: INEGI, CNGMD 2023", "https://www.inegi.org.mx/programas/cngmd/2023/")],
    },
}

# Hero figures (computed, so they update when the data do) and the national lookup table.
TOTAL = len(municipal)
sep_all = sum(whole(r["separate_kg_per_day"]) for r in municipal)
col_all = sum(whole(r["collected_kg_per_day"]) for r in municipal)
sep_cdmx = sum(whole(r["separate_kg_per_day"]) for r in municipal if r["state_code"] == "09")
oax_unserved = sum(r["service_status"] == "no" and r["state_code"] == "20" for r in municipal)
oax_share_of_unserved = oax_unserved / unserved_count
assert oax_unserved == 118
hero = [
    {"value": f"{unserved_count}", "label": "municipalities reported no collection service", "sub": f"of {TOTAL:,} ({unserved_count / TOTAL:.1%})"},
    {"value": f"{oax_unserved}", "label": "of them are in Oaxaca", "sub": f"{oax_share_of_unserved:.0%} of all municipalities without service"},
    {"value": f"{sep_all / col_all:.1%}", "label": "of collected weight was picked up separately", "sub": f"{sep_cdmx / sep_all:.0%} of it in Mexico City"},
]
assert unserved_count == 143 and abs(sep_all / col_all - 0.1536) < 0.0005
state_names = {}
for r in municipal:
    state_names[r["state_code"]] = r["state"]
lookup = {
    "states": [{"code": c, "name": short_names.get(s, s)} for c, s in sorted(state_names.items(), key=lambda kv: kv[1])],
    "rows": [[r["cvegeo"], r["municipality"], r["state_code"], r["service_status"],
              float(r["population_access_pct"]) if r["population_access_pct"] else None,
              whole(r["collected_kg_per_day"]),
              float(r["separate_share_of_own_collection_pct"]) if r["separate_share_of_own_collection_pct"] else None,
              r["separate_reported"]] for r in municipal],
}
assert len(lookup["states"]) == 32 and len(lookup["rows"]) == 2478
# Households (INEGI Intercensal Survey 2025; fieldwork Oct-Nov 2025; published 22 September 2026).
hh = {r["item"]: r for r in read_csv(here / "inegi-household-survey-2025.csv")}
def hh_now(item):
    return float(hh[item]["value_2025"])
def hh_then(item):
    return float(hh[item]["value_2020"])
assert abs(hh_now("Gave waste to a collection truck or cart") + hh_now("Left waste in a container or deposit") + hh_now("Burned or buried waste")
           + hh_now("Took waste to the public dump") + hh_now("Threw waste elsewhere") - 100) < 1.0
facts["hh_disposal"] = {
    "title": "What homes did with their waste, October 2025: share of occupied homes (INEGI household survey; 2020 in brackets)",
    "items": [
        {"label": "Gave it to a collection truck or cart", "value": f"{hh_now('Gave waste to a collection truck or cart'):.1f}% ({hh_then('Gave waste to a collection truck or cart'):.1f}%)"},
        {"label": "Left it in a container or deposit", "value": f"{hh_now('Left waste in a container or deposit'):.1f}% ({hh_then('Left waste in a container or deposit'):.1f}%)"},
        {"label": "Burned or buried it", "value": f"{hh_now('Burned or buried waste'):.1f}% ({hh_then('Burned or buried waste'):.1f}%)"},
        {"label": "Burned it, localities under 2,500 residents", "value": f"{hh_now('Burned waste: localities under 2500 residents'):.1f}%"},
        {"label": "Burned or buried it, Oaxaca", "value": f"{hh_now('Burned or buried waste: Oaxaca'):.1f}% ({hh_then('Burned or buried waste: Oaxaca'):.1f}%)"},
    ],
    "source": [("INEGI, Intercensal Survey 2025, housing results (solid waste)", "https://www.inegi.org.mx/contenidos/programas/eic/2025/doc/eic2025_tema_vivienda.pdf")],
}
facts["hh_separation"] = {
    "title": "Homes separating waste, October 2025: share of occupied homes (INEGI household survey; 2020 in brackets)",
    "items": [
        {"label": "Separated organic and inorganic waste", "value": f"{hh_now('Separated organic and inorganic waste'):.1f}% ({hh_then('Separated organic and inorganic waste'):.1f}%)"},
        {"label": "Kept cardboard, cans or plastics to sell, give or reuse", "value": f"{hh_now('Kept cardboard cans or plastics to sell give or reuse'):.1f}% ({hh_then('Kept cardboard cans or plastics to sell give or reuse'):.1f}%)"},
        {"label": "Neither separated nor reused waste", "value": f"{hh_now('Neither separated nor reused waste'):.1f}% ({hh_then('Neither separated nor reused waste'):.1f}%)"},
    ],
    "source": [("INEGI, Intercensal Survey 2025, housing results (solid waste)", "https://www.inegi.org.mx/contenidos/programas/eic/2025/doc/eic2025_tema_vivienda.pdf")],
}
payload = {"map": features, "trend": timeline, "services": summary, "points": points, "areas": areas,
           "practices": practices, "stations": stations, "facts": facts,
           "tiles": tiles, "dumbbell": dumbbell, "stationDots": station_dots, "centroids": centroids, "waffle": waffle, "lookup": lookup}
template = (here / "juchitan-template.html").read_text()
build_date = datetime.date.today().strftime("%d %B %Y").lstrip("0")
page_text = json.loads((here / "page-text.json").read_text(encoding="utf-8"))  # title, subtitle and description: edit page-text.json


def fmt(text):
    """Escape the text and turn [^n] into a link to footnote n."""
    text = htmllib.escape(text, quote=False)
    return re.sub(r"\[\^(\d+)\]", lambda m: f'<sup><a href="#fn-{m.group(1)}" id="ref-{m.group(1)}" aria-label="Note {m.group(1)}">{m.group(1)}</a></sup>', text)


def paragraphs(items):
    return "".join(f"<p>{fmt(p)}</p>" for p in items)


def lead_bold(text):
    """In the short captions, the first sentence is a bold lead-in."""
    head, sep, rest = text.partition(". ")
    return f"<strong>{htmllib.escape(head, quote=False)}.</strong> {fmt(rest)}" if sep else fmt(text)


style = page_text.get("caption_style", "long")
assert style in ("long", "short"), "caption_style must be long or short"
long_caps, short_caps = page_text["captions_long"], page_text["captions_short"]


def caption_html(key):
    if style == "short":
        items = short_caps.get(key, [])
        return "<figcaption>" + "".join(f"<p>{lead_bold(p)}</p>" for p in items) + "</figcaption>" if items else ""
    items = long_caps.get(key, [])
    return "<figcaption>" + paragraphs(items) + "</figcaption>" if items else ""


def hint_html(key):
    text = long_caps.get(key + "_hint", "")
    if style == "short" and key != "lookup":
        return ""           # the short set leaves out the how-to lines for the two maps
    return f'<p class="hint">{fmt(text)}</p>' if text else ""


def render_text(html_text):
    html_text = html_text.replace("{{opening}}", fmt(page_text["opening"])).replace("{{law}}", fmt(page_text["law"]))
    html_text = html_text.replace("{{steps_note}}", fmt(page_text["steps_note"]))
    html_text = html_text.replace("{{aims}}", paragraphs(page_text["aims"]))
    html_text = html_text.replace("{{data}}", paragraphs([page_text["data"]]))
    html_text = html_text.replace("{{challenges}}", paragraphs([page_text["challenges"]]))
    html_text = html_text.replace("{{conclusions}}", paragraphs([page_text["conclusions"]]) + "<h3>Recommendations</h3>" + paragraphs([page_text["recommendations"]]))
    notes = "".join(f'<li id="fn-{i}">{fmt(n)} <a href="#ref-{i}" aria-label="Back to the text">↩</a></li>' for i, n in enumerate(page_text["footnotes"], 1))
    html_text = html_text.replace("{{footnotes}}", f'<ol class="footnotes">{notes}</ol>')
    for key, heading in page_text["headings"].items():
        html_text = html_text.replace("{{h:%s}}" % key, htmllib.escape(heading, quote=False))
        html_text = html_text.replace("{{figcaption:%s}}" % key, caption_html(key))
        html_text = html_text.replace("{{hint:%s}}" % key, hint_html(key))
    leftover = re.findall(r"\{\{[^}]+\}\}", html_text)
    assert not leftover, f"unfilled placeholders: {leftover}"
    return html_text


template = render_text(template)
page = (template.replace("__BUILD_DATE__", build_date)
        .replace("__TITLE__", page_text["title"]).replace("__SUBTITLE__", page_text["subtitle"])
        .replace("__DESCRIPTION__", page_text["description"])
        .replace("__PREVIEW_DATA__", json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")))
(here.parent / "index.html").write_text(page)
placeholders = page.count('class="todo"')
print(f"Joined {len(oaxaca)} Oaxaca codes, selected {comparison['municipality']}, checked {len(timeline)} trend points.")
print("Waffle panels:", [(p["title"], p["subtitle"]) for p in waffle["panels"]])
print("Areas:", [(a["label"], a["display"]) for a in areas])
print("States:", [(s["label"], s["year"], s["display"]) for s in states])
print("Practices (2024):", [(p["label"], p["count"]) for p in practices if p["year"] == "2024"])
print("Practices (2022):", [(p["label"], p["count"]) for p in practices if p["year"] == "2022"])
print("Stations:", stations_sorting, "of", stations_total)
print("Oaxaca residents in unserved municipalities (2020 census):", n(oaxaca_unserved_pop), f"({100 * oaxaca_unserved_pop / oaxaca_total:.1f}%)")
print(f"Oaxaca access: median {median_access:.0f}%, resident-weighted {weighted_access:.1f}%, about {n(round(people_without_access, -3))} residents without access in served municipalities")
# Word counts (the course limit is 800 words of written text; check with the teaching team what counts).
def words(fragment):
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment))
    text = re.sub(r"\s+", " ", text).strip()
    return len(re.findall(r"\S+", text))


shell = re.sub(r"<script.*?</script>|<style.*?</style>|<svg.*?</svg>", "", page, flags=re.S)
def section_words(heading):
    m = re.search(r'<h2[^>]*id="' + heading + r'"[^>]*>.*?</h2>(.*?)</section>', shell, flags=re.S)
    body = re.sub(r'<p class="source">.*?</p>', "", m.group(1), flags=re.S)
    return words(body)


counts = {name: section_words(name) for name in ("aims", "data", "challenges", "conclusions")}
opening_words = sum(words(x) for x in re.findall(r'<p class="opening">(.*?)</p>', shell, flags=re.S)) + words(re.search(r'<p class="pathnote">(.*?)</p>', shell, flags=re.S).group(1))
chart_h2 = [h for h in re.findall(r"<h2([^>]*)>(.*?)</h2>", shell, flags=re.S) if not any(x in h[0] for x in ('id="aims"', 'id="data"', 'id="challenges"', 'id="conclusions"', 'id="notes-h"'))]
headings = sum(words(h[1]) for h in chart_h2)
captions = words(" ".join(re.findall(r"<figcaption>(.*?)</figcaption>", shell, flags=re.S)))
hints = words(" ".join(re.findall(r'<p class="hint">(.*?)</p>', shell, flags=re.S)))
notes_words = words(re.search(r'<ol class="footnotes">(.*?)</ol>', shell, flags=re.S).group(1))
cards = words(" ".join(re.findall(r'<article class="place">(.*?)</article>', shell, flags=re.S)))
prose_total = sum(counts.values()) + opening_words + headings + captions + hints
print("Words:", counts, f"| opening, law paragraph and steps note {opening_words} | chart headings {headings} | captions {captions} | how-to lines {hints}")
print(f"caption style: {style} | TOTAL prose {prose_total} (limit 800) | footnotes {notes_words} | two place cards {cards} | with footnotes and cards {prose_total + notes_words + cards}")
print(f"{placeholders} placeholder(s) marked class=\"todo\" still need your own text before you publish.")

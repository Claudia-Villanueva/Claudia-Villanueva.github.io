"""Municipal export for the CNGMD 2025 solid-waste module (reference year 2024).

Reads INEGI's original ZIP and writes:
  mexico-municipal-waste-2024.csv   one row per municipality or borough (2,478 rows)
  mexico-transfer-stations-2024.csv one row per state with transfer-station counts

Standard library only. Put the ZIP beside this file, or let the script download it.
"""
import csv
import io
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

SOURCE_URL = (
    "https://www.inegi.org.mx/contenidos/programas/cngmd/2025/datosabiertos/"
    "conjunto_de_datos_rec_rsu_cngmd2025_csv.zip"
)
LOCAL_ZIP = Path(SOURCE_URL.rsplit("/", 1)[1])

SERVICE = {"1": "yes", "2": "no", "0": "unspecified"}
SEPARATE = {"1": "yes", "2": "no", "0": "unspecified"}
PRACTICES = {
    "quema": "residents_burn",
    "enterrar": "residents_bury",
    "bas_tira": "residents_open_dump",
    "bar_grie": "residents_ravine",
    "bas_rio": "residents_river",
}

# INEGI's published national results for 2024, used as checks.
PUBLISHED = {
    "municipalities": 2478,
    "with_service": 2322,
    "without_service": 143,
    "service_unspecified": 13,
    "with_separate": 222,
    "collected_kg": 114318734,
    "separate_kg": 17564768,
}


def read_table(archive, name):
    text = archive.read(name).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def daily_kg(row, tonnes, kilograms):
    """Return kg per day, or None when neither unit is filled."""
    values = [row[tonnes].strip(), row[kilograms].strip()]
    if all(values):
        raise ValueError(f"Both units filled for {row['cvegeo']}")
    if not any(values):
        return None
    return Decimal(values[0]) * 1000 if values[0] else Decimal(values[1])


def number_or_blank(text):
    text = text.strip()
    try:
        return float(text)
    except ValueError:
        return ""


def build(archive_bytes):
    with ZipFile(io.BytesIO(archive_bytes)) as archive:
        rows = read_table(archive, "conjunto_de_datos/servicio_cngmd2025.csv")
        stations = read_table(archive, "conjunto_de_datos/est_tran_cngmd2025.csv")
        state_names = {r["cve_ent"]: r["descrip"] for r in read_table(archive, "catalogos/cve_ent_cngmd2025.csv")}
        mun_names = {r["cvegeo"]: r["nom_mun"] for r in read_table(archive, "catalogos/cve_mun_cngmd2025.csv")}
        routes = {r["cobertur"]: r["descrip"] for r in read_table(archive, "catalogos/cobertur_cngmd2025.csv")}

    if len({r["cvegeo"] for r in rows}) != PUBLISHED["municipalities"]:
        raise ValueError("Unexpected number of municipalities.")

    municipal = []
    for row in rows:
        collected = daily_kg(row, "basu_ton", "basu_kgs") if row["serv_rec"] == "1" else None
        separate = daily_kg(row, "clas_ton", "clas_kgs") if row["bas_sep"] == "1" else None
        if row["serv_rec"] == "1" and collected is None:
            raise ValueError(f"Active service without quantity: {row['cvegeo']}")
        if row["bas_sep"] == "1" and separate is None:
            raise ValueError(f"Separate collection without quantity: {row['cvegeo']}")
        share = ""
        if separate is not None and collected:
            share = round(float(100 * separate / collected), 2)
        record = {
            "cvegeo": row["cvegeo"],
            "state_code": row["cve_ent"],
            "state": state_names[row["cve_ent"]],
            "municipality": mun_names.get(row["cvegeo"], ""),
            "service_status": SERVICE[row["serv_rec"]],
            "population_access_pct": number_or_blank(row["porc_pbl"]),
            "collected_kg_per_day": "" if collected is None else int(collected),
            "separate_reported": SEPARATE[row["bas_sep"]],
            "separate_routes": routes.get(row["cobertur"], "") if row["bas_sep"] == "1" else "",
            "separate_kg_per_day": "" if separate is None else int(separate),
            "separate_share_of_own_collection_pct": share,
        }
        for column, label in PRACTICES.items():
            record[label] = row[column].strip() == "1"
        municipal.append(record)

    totals = {
        "municipalities": len(municipal),
        "with_service": sum(r["service_status"] == "yes" for r in municipal),
        "without_service": sum(r["service_status"] == "no" for r in municipal),
        "service_unspecified": sum(r["service_status"] == "unspecified" for r in municipal),
        "with_separate": sum(r["separate_reported"] == "yes" for r in municipal),
        "collected_kg": sum(r["collected_kg_per_day"] or 0 for r in municipal),
        "separate_kg": sum(r["separate_kg_per_day"] or 0 for r in municipal),
    }
    for field, published in PUBLISHED.items():
        if totals[field] != published:
            raise ValueError(f"{field}: got {totals[field]}, INEGI published {published}")

    by_state = {}
    for st in stations:
        entry = by_state.setdefault(st["cve_ent"], {"stations": 0, "with_sorting": 0})
        entry["stations"] += 1
        entry["with_sorting"] += st["sel_sepa"].strip() == "1"
    station_rows = [
        {"state_code": code, "state": state_names[code], **counts}
        for code, counts in sorted(by_state.items())
    ]
    return municipal, station_rows, totals


def write_csv(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    if LOCAL_ZIP.is_file():
        data = LOCAL_ZIP.read_bytes()
    else:
        with urlopen(SOURCE_URL, timeout=60) as response:
            data = response.read()
    municipal, station_rows, totals = build(data)
    write_csv("mexico-municipal-waste-2024.csv", municipal)
    write_csv("mexico-transfer-stations-2024.csv", station_rows)
    print("All checks against INEGI's published totals passed:", totals)
    print("Transfer stations:", sum(r["stations"] for r in station_rows),
          "| reporting sorting:", sum(r["with_sorting"] for r in station_rows))

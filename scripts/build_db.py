"""Build the DuckDB fleet database from the raw files and the synthetic log.

Usage:  python scripts/build_db.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from maintenance_copilot.config import settings
from maintenance_copilot.db import SENSOR_COLS, SENSOR_REFERENCE, SETTING_COLS, connect

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
LOG_CSV = ROOT / "data" / "maintenance_log.csv"
COLUMNS = ["engine_id", "cycle", *SETTING_COLS, *SENSOR_COLS]


def main() -> int:
    if not (RAW / "test_FD001.txt").exists():
        print("ERROR   data/raw/test_FD001.txt missing. Run: python scripts/download_data.py")
        return 1
    if not LOG_CSV.exists():
        print("ERROR   data/maintenance_log.csv missing. Run: python scripts/build_log.py")
        return 1

    readings = pd.read_csv(RAW / "test_FD001.txt", sep=r"\s+", header=None, names=COLUMNS)
    rul = pd.read_csv(RAW / "RUL_FD001.txt", sep=r"\s+", header=None, names=["true_rul"])
    rul["engine_id"] = range(1, len(rul) + 1)
    engines = readings.groupby("engine_id")["cycle"].max().rename("total_cycles").reset_index().merge(rul, on="engine_id")
    sensors = pd.DataFrame(SENSOR_REFERENCE, columns=["sensor_id", "symbol", "description", "unit"])
    sensors.insert(1, "column_name", [f"sensor_{i}" for i in sensors["sensor_id"]])
    log = pd.read_csv(LOG_CSV, parse_dates=["entry_date"])

    settings.db_path.unlink(missing_ok=True)
    con = connect(read_only=False)
    for name, frame in [("readings", readings), ("engines", engines), ("sensors", sensors), ("maintenance_log", log)]:
        con.register(f"_{name}", frame)
        con.execute(f"create table {name} as select * from _{name}")
        con.unregister(f"_{name}")
    con.execute(
        """create table tickets (
               ticket_id varchar primary key, engine_id integer, created_at timestamp,
               priority varchar, problem varchar, actions varchar, path varchar)"""
    )
    for name in ["readings", "engines", "sensors", "maintenance_log", "tickets"]:
        print(f"{name:16} {con.execute(f'select count(*) from {name}').fetchone()[0]:>6} rows")
    con.close()
    print(f"wrote {settings.db_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

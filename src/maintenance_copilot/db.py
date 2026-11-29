"""The DuckDB fleet database and the schema text the text-to-SQL tool is given.

Four tables describe the fleet and one records drafted tickets:

* ``readings``       one row per engine per flight cycle, 21 sensors (real, NASA FD001)
* ``engines``        one row per engine with its cycle count and true remaining life
* ``sensors``        what each sensor column physically measures (reference table)
* ``maintenance_log``  SYNTHETIC work history, generated to be consistent with the sensors
* ``tickets``        tickets this copilot has drafted
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from .config import Settings, settings as default_settings

SENSOR_COLS = [f"sensor_{i}" for i in range(1, 22)]
SETTING_COLS = [f"setting_{i}" for i in range(1, 4)]

# The published C-MAPSS sensor list. Without this, a question like "is the exhaust
# gas temperature drifting?" cannot be connected to a column name.
SENSOR_REFERENCE: list[tuple[int, str, str, str]] = [
    (1, "T2", "Total temperature at fan inlet", "deg R"),
    (2, "T24", "Total temperature at LPC outlet", "deg R"),
    (3, "T30", "Total temperature at HPC outlet", "deg R"),
    (4, "T50", "Total temperature at LPT outlet (the exhaust gas temperature analogue)", "deg R"),
    (5, "P2", "Pressure at fan inlet", "psia"),
    (6, "P15", "Total pressure in bypass duct", "psia"),
    (7, "P30", "Total pressure at HPC outlet", "psia"),
    (8, "Nf", "Physical fan speed", "rpm"),
    (9, "Nc", "Physical core speed", "rpm"),
    (10, "epr", "Engine pressure ratio (P50/P2)", "ratio"),
    (11, "Ps30", "Static pressure at HPC outlet", "psia"),
    (12, "phi", "Ratio of fuel flow to Ps30", "pps/psi"),
    (13, "NRf", "Corrected fan speed", "rpm"),
    (14, "NRc", "Corrected core speed", "rpm"),
    (15, "BPR", "Bypass ratio", "ratio"),
    (16, "farB", "Burner fuel-air ratio", "ratio"),
    (17, "htBleed", "Bleed enthalpy", "index"),
    (18, "Nf_dmd", "Demanded fan speed", "rpm"),
    (19, "PCNfR_dmd", "Demanded corrected fan speed", "rpm"),
    (20, "W31", "HPT coolant bleed", "lbm/s"),
    (21, "W32", "LPT coolant bleed", "lbm/s"),
]

SCHEMA_DESCRIPTION = """\
DuckDB tables describing a fleet of 100 turbofan engines (NASA C-MAPSS FD001 test set).

readings(engine_id INTEGER, cycle INTEGER, setting_1..setting_3 DOUBLE, sensor_1..sensor_21 DOUBLE)
  One row per engine per flight cycle. cycle starts at 1 and counts up. The last
  row for an engine is its most recent reading.

engines(engine_id INTEGER, total_cycles INTEGER, true_rul INTEGER)
  total_cycles is how many cycles the engine has run so far. true_rul is how many
  cycles it actually had left after its last reading (ground truth from the dataset).

sensors(sensor_id INTEGER, column_name VARCHAR, symbol VARCHAR, description VARCHAR, unit VARCHAR)
  What each sensor column measures. sensor_4 (symbol T50) is the exhaust gas
  temperature analogue. Join on column_name to name a sensor in an answer.

maintenance_log(entry_id INTEGER, engine_id INTEGER, cycle INTEGER, entry_date DATE,
                action VARCHAR, finding VARCHAR, technician VARCHAR, source VARCHAR)
  SYNTHETIC work history. Every row's source column says so.

tickets(ticket_id VARCHAR, engine_id INTEGER, created_at TIMESTAMP, priority VARCHAR,
        problem VARCHAR, actions VARCHAR, path VARCHAR)
  Tickets drafted by this copilot. Never sent anywhere.

Notes:
- Use SELECT only. One statement.
- To get an engine's latest reading, order by cycle desc limit 1.
- To see a trend, compare early cycles with recent cycles for the same engine.
"""


def connect(path: Path | None = None, read_only: bool = True, settings: Settings | None = None):
    """Open the fleet database. Read-only by default: the SQL tool never writes."""
    s = settings or default_settings
    target = Path(path or s.db_path)
    if read_only and not target.exists():
        raise FileNotFoundError(f"{target} does not exist. Run: python scripts/build_db.py")
    target.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(target), read_only=read_only)

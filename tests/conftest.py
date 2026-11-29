from __future__ import annotations

import json
import socket

import duckdb
import pytest

from maintenance_copilot.config import load_settings

# A prediction payload shaped exactly like the one the RUL API returns, used by
# the fixture-transport tests. The numbers are illustrative, not measured.
SAMPLE_PAYLOAD = {
    "sample": {
        "engine_id": "FD001-test-31",
        "readings": [
            {"cycle": c, "op_setting_1": 0.0, "op_setting_2": 0.0, "op_setting_3": 100.0,
             **{f"s{i}": float(i) for i in range(1, 22)}}
            for c in range(1, 31)
        ],
    },
    "predict": {
        "engine_id": "FD001-test-31",
        "predicted_rul": 15.2,
        "risk_level": "high",
        "cycles_used": 30,
        "model": "GradientBoostingRegressor",
    },
    "explain": {
        "factors": [
            {"feature": "s11_last", "description": "Static pressure at HPC outlet",
             "impact_cycles": -12.4, "current_value": 48.1, "healthy_value": 47.2, "trend_per_cycle": 0.01},
            {"feature": "s4_last", "description": "LPT outlet temperature",
             "impact_cycles": -9.1, "current_value": 1410.0, "healthy_value": 1398.0, "trend_per_cycle": 0.3},
        ]
    },
    "endpoints": ["/sample/31", "/predict", "/explain?use_llm=false"],
}


@pytest.fixture
def unused_port() -> int:
    """A port nothing is listening on, for testing connection failures."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def mini_db():
    """A tiny in-memory fleet database with the real schema."""
    con = duckdb.connect(":memory:")
    con.execute("create table engines (engine_id integer, total_cycles integer, true_rul integer)")
    con.execute("insert into engines values (31, 200, 8), (42, 150, 120)")
    con.execute("create table readings (engine_id integer, cycle integer, sensor_4 double, sensor_11 double)")
    con.execute("insert into readings values (31, 1, 1398.0, 47.2), (31, 200, 1410.0, 48.1), (42, 1, 1399.0, 47.3)")
    con.execute("create table sensors (sensor_id integer, column_name varchar, symbol varchar, description varchar, unit varchar)")
    con.execute("insert into sensors values (4, 'sensor_4', 'T50', 'Total temperature at LPT outlet', 'deg R')")
    con.execute(
        "create table maintenance_log (entry_id integer, engine_id integer, cycle integer, entry_date date, "
        "action varchar, finding varchar, technician varchar, source varchar)"
    )
    con.execute(
        "insert into maintenance_log values "
        "(1, 31, 120, '2025-05-01', 'Borescope inspection of hot section', 'No defect found.', 'R. Vogel', 'SYNTHETIC log')"
    )
    con.execute(
        "create table tickets (ticket_id varchar primary key, engine_id integer, created_at timestamp, "
        "priority varchar, problem varchar, actions varchar, path varchar)"
    )
    yield con
    con.close()


@pytest.fixture
def fixture_settings(tmp_path, unused_port):
    """Settings whose RUL API points nowhere and whose fixtures dir has engine 31."""
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "engine_31.json").write_text(json.dumps(SAMPLE_PAYLOAD), encoding="utf-8")
    return load_settings(
        {
            "MC_RUL_API_URL": f"http://127.0.0.1:{unused_port}",
            "MC_FIXTURES_DIR": str(fixtures),
            "MC_TICKETS_DIR": str(tmp_path / "tickets"),
        }
    )

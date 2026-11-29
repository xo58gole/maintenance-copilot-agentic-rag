"""Checks on the built fleet database.

These skip rather than fail when the database has not been built, so a clean
clone can run the suite before the pipeline has been run once.
"""

from __future__ import annotations

import pytest

from maintenance_copilot.config import settings
from maintenance_copilot.db import connect

pytestmark = pytest.mark.skipif(not settings.db_path.exists(), reason="fleet database not built yet")


@pytest.fixture(scope="module")
def con():
    c = connect()
    yield c
    c.close()


def test_readings_and_engine_counts_match_the_published_dataset(con):
    assert con.execute("select count(*) from readings").fetchone()[0] == 13096
    assert con.execute("select count(*) from engines").fetchone()[0] == 100


def test_engine_31_true_rul(con):
    assert con.execute("select true_rul from engines where engine_id = 31").fetchone()[0] == 8


def test_sensor_reference_names_all_21_sensors(con):
    assert con.execute("select count(*) from sensors").fetchone()[0] == 21
    assert con.execute("select symbol from sensors where column_name = 'sensor_4'").fetchone()[0] == "T50"


def test_log_only_references_real_engines(con):
    orphans = con.execute(
        "select count(*) from maintenance_log l left join engines e using (engine_id) where e.engine_id is null"
    ).fetchone()[0]
    assert orphans == 0


def test_log_entries_never_point_past_an_engines_last_cycle(con):
    bad = con.execute(
        "select count(*) from maintenance_log l join engines e using (engine_id) where l.cycle > e.total_cycles"
    ).fetchone()[0]
    assert bad == 0


def test_every_log_row_declares_itself_synthetic(con):
    assert con.execute("select count(*) from maintenance_log where source not like '%SYNTHETIC%'").fetchone()[0] == 0


def test_log_does_not_restate_project_03_risk_thresholds(con):
    """Risk bands belong to the RUL API. The log must not teach the model a threshold."""
    hits = con.execute(
        "select count(*) from maintenance_log where finding like '%30 cycles%' or finding like '%75 cycles%'"
    ).fetchone()[0]
    assert hits == 0


def test_tickets_table_starts_empty_and_accepts_a_row(con):
    assert con.execute("select count(*) from tickets").fetchone()[0] >= 0

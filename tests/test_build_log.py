from __future__ import annotations

import pandas as pd
import pytest

from scripts.build_log import SOURCE, build_log

# A small synthetic fleet, so these tests do not need the downloaded files.
FLEET = pd.DataFrame(
    {
        "engine_id": [1, 2, 3, 4],
        "total_cycles": [200, 180, 190, 210],
        "true_rul": [5, 20, 100, 140],
    }
)


def test_generation_is_deterministic():
    assert build_log(seed=7, engines=FLEET).equals(build_log(seed=7, engines=FLEET))


def test_different_seeds_give_different_logs():
    assert not build_log(seed=7, engines=FLEET).equals(build_log(seed=8, engines=FLEET))


def test_every_row_is_marked_synthetic():
    assert (build_log(engines=FLEET)["source"] == SOURCE).all()


def test_entry_ids_are_unique_and_contiguous():
    log = build_log(engines=FLEET)
    assert log["entry_id"].tolist() == list(range(1, len(log) + 1))


def test_cycles_stay_inside_each_engines_history():
    log = build_log(engines=FLEET).merge(FLEET, on="engine_id")
    assert (log["cycle"] <= log["total_cycles"]).all()
    assert (log["cycle"] >= 1).all()


def test_engines_closer_to_failure_carry_more_entries():
    counts = build_log(engines=FLEET).groupby("engine_id").size()
    assert counts[1] > counts[4]


def test_adverse_findings_are_more_common_on_degraded_engines():
    log = build_log(engines=FLEET)
    adverse = log["finding"].str.contains("trending|reduced|Trace|erosion|rising|Slight|limited", case=False)
    by_engine = adverse.groupby(log["engine_id"]).mean()
    assert by_engine[1] >= by_engine[4]


def test_no_risk_threshold_leaks_into_the_findings():
    text = " ".join(build_log(engines=FLEET)["finding"])
    assert "30 cycles" not in text and "75 cycles" not in text


@pytest.mark.parametrize("seed", [1, 7, 42])
def test_log_is_never_empty(seed):
    assert len(build_log(seed=seed, engines=FLEET)) >= len(FLEET)

from __future__ import annotations

from pathlib import Path

import pytest

from maintenance_copilot.tools.ticket import make_tool


def test_ticket_is_written_to_disk_and_logged(mini_db, fixture_settings):
    t = make_tool(mini_db, fixture_settings)
    r = t.run(engine_id=31, problem="EGT margin loss on T50", actions=["borescope hot section"], priority="high")
    assert r.ok
    body = Path(r.detail["path"]).read_text(encoding="utf-8")
    assert "DRAFT ONLY" in body and "borescope hot section" in body
    assert mini_db.execute("select count(*) from tickets").fetchone()[0] == 1


def test_the_draft_says_it_was_not_sent(mini_db, fixture_settings):
    r = make_tool(mini_db, fixture_settings).run(engine_id=31, problem="x", actions=["y"])
    assert r.detail["sent"] is False
    assert "not been sent" in r.summary


def test_priority_is_validated(mini_db, fixture_settings):
    with pytest.raises(ValueError):
        make_tool(mini_db, fixture_settings).run(engine_id=31, problem="x", actions=["y"], priority="catastrophic")


def test_a_ticket_needs_a_problem_and_an_action(mini_db, fixture_settings):
    t = make_tool(mini_db, fixture_settings)
    assert t.run(engine_id=31, problem="  ", actions=["y"]).ok is False
    assert t.run(engine_id=31, problem="x", actions=[]).ok is False


def test_actions_given_as_a_single_string_still_work(mini_db, fixture_settings):
    """Small models often pass a newline-joined string instead of an array."""
    r = make_tool(mini_db, fixture_settings).run(
        engine_id=31, problem="x", actions="borescope\noil filter check"
    )
    assert r.detail["actions"] == ["borescope", "oil filter check"]


def test_two_tickets_get_different_ids(mini_db, fixture_settings):
    t = make_tool(mini_db, fixture_settings)
    first = t.run(engine_id=31, problem="a", actions=["x"]).detail["ticket_id"]
    second = t.run(engine_id=42, problem="b", actions=["y"]).detail["ticket_id"]
    assert first != second

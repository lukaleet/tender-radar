"""The workflow helper that waits for the day's update (scripts/workspace_jobs.py, DR-86)."""

import datetime as dt

from scripts import workspace_jobs as j

NOW = dt.datetime(2026, 12, 9, 18, 30, tzinfo=dt.UTC)


def ms(hour, minute, day=9):
    return int(dt.datetime(2026, 12, day, hour, minute, tzinfo=dt.UTC).timestamp() * 1000)


def run(start, end=None, state="TERMINATED"):
    return {"start_time": start, "end_time": end or 0, "state": {"life_cycle_state": state}}


DAILY = run(ms(14, 25), ms(14, 28))


def test_ready_when_the_update_and_both_jobs_it_triggered_have_ended():
    assert j.daily_ready(DAILY, [run(ms(14, 30), ms(14, 35)), run(ms(14, 30), ms(14, 50))], NOW)


def test_not_ready_while_a_triggered_job_runs_or_the_update_is_yesterdays():
    assert not j.daily_ready(
        DAILY, [run(ms(14, 30), ms(14, 35)), run(ms(14, 30), None, "RUNNING")], NOW
    )
    assert not j.daily_ready(run(ms(16, 45, 8), ms(16, 48, 8)), [None, None], NOW)
    assert not j.daily_ready(run(ms(18, 20), None, "RUNNING"), [None, None], NOW)
    assert not j.daily_ready(None, [None, None], NOW)


def test_a_triggered_job_that_never_started_is_waited_for_45_minutes():
    yesterdays = run(ms(16, 50, 8), ms(16, 55, 8))
    assert j.daily_ready(DAILY, [yesterdays, yesterdays], NOW)  # ended 14:28, now 18:30
    soon = dt.datetime(2026, 12, 9, 14, 40, tzinfo=dt.UTC)
    assert not j.daily_ready(DAILY, [yesterdays, yesterdays], soon)

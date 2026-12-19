"""Tests for the AppleHealthAdapter, using a synthetic export.xml."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from adapters.wearables.apple_health import AppleHealthAdapter

DAY = datetime(2026, 1, 10, tzinfo=timezone.utc)
SLEEP = "HKCategoryTypeIdentifierSleepAnalysis"
VALUE = "HKCategoryValueSleepAnalysis"
STEPS = "HKQuantityTypeIdentifierStepCount"


def _record(rtype, source, value, start="00:00", end="00:00"):
    return (
        f'<Record type="{rtype}" sourceName="{source}" value="{value}" '
        f'startDate="2026-01-10 {start}:00 +0100" endDate="2026-01-10 {end}:00 +0100"/>'
    )


async def _read(tmp_path, records, **config):
    export = tmp_path / "export.xml"
    export.write_text(f"<HealthData>{''.join(records)}</HealthData>")
    adapter = AppleHealthAdapter({"export_path": str(export), **config})
    await adapter.authenticate()
    return await adapter.fetch_context(DAY)


async def test_sleep_duration_includes_all_stages(tmp_path):
    reading = await _read(tmp_path, [
        _record(SLEEP, "Band", VALUE + "AsleepCore", "00:00", "04:00"),
        _record(SLEEP, "Band", VALUE + "AsleepDeep", "04:00", "05:00"),
        _record(SLEEP, "Band", VALUE + "AsleepREM", "05:00", "06:30"),
        _record(SLEEP, "Band", VALUE + "Awake", "06:30", "07:00"),
        _record(SLEEP, "Band", VALUE + "InBed", "00:00", "07:00"),
    ])
    assert reading.sleep_duration_h == pytest.approx(6.5)
    assert reading.deep_sleep_h == pytest.approx(1.0)
    assert reading.rem_sleep_h == pytest.approx(1.5)


async def test_unspecified_sleep_is_counted(tmp_path):
    reading = await _read(tmp_path, [
        _record(SLEEP, "Band", VALUE + "AsleepUnspecified", "00:00", "07:00"),
    ])
    assert reading.sleep_duration_h == pytest.approx(7.0)


async def test_overlapping_sources_are_not_added_up(tmp_path):
    reading = await _read(tmp_path, [
        _record(STEPS, "iPhone", 3000),
        _record(STEPS, "Band", 4000),
        _record(STEPS, "Band", 1000),
        _record(SLEEP, "iPhone", VALUE + "AsleepUnspecified", "00:00", "06:00"),
        _record(SLEEP, "Band", VALUE + "AsleepCore", "00:00", "07:00"),
    ])
    assert reading.steps == 5000
    assert reading.sleep_duration_h == pytest.approx(7.0)


async def test_outdated_cache_is_reparsed(tmp_path):
    cache = tmp_path / "cache.json"
    export = tmp_path / "export.xml"
    export.write_text(f"<HealthData>{_record(STEPS, 'Band', 100)}</HealthData>")
    cache.write_text(json.dumps({"2026-01-10": {"steps_sum": 999}}))
    adapter = AppleHealthAdapter({"export_path": str(export), "cache_path": str(cache)})
    await adapter.authenticate()
    assert (await adapter.fetch_context(DAY)).steps == 100

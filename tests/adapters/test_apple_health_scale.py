"""Tests for the AppleHealthScaleAdapter, using a synthetic export.xml."""

from __future__ import annotations

import asyncio

import pytest

from adapters.registry import get_scale_adapter
from adapters.scales.apple_health import AppleHealthScaleAdapter

PREFIX = "HKQuantityTypeIdentifier"


def _record(kind, value, day, source="Hume Health", unit="kg"):
    return (
        f'<Record type="{PREFIX}{kind}" sourceName="{source}" unit="{unit}" '
        f'value="{value}" startDate="2026-01-{day} 07:00:00 +0100"/>'
    )


def _write(path, *records):
    path.write_text(f"<HealthData>{''.join(records)}</HealthData>")


def _adapter(path, **config):
    return AppleHealthScaleAdapter({"export_path": str(path), "poll_seconds": 0.01, **config})


async def test_reads_latest_weighin_with_body_composition(tmp_path):
    export = tmp_path / "export.xml"
    _write(
        export,
        _record("BodyMass", 82.0, "09"),
        _record("BodyMass", 81.5, "10"),
        _record("BodyFatPercentage", 0.182, "10", unit="%"),
        _record("LeanBodyMass", 66.7, "10"),
    )
    reading = await _adapter(export).read()
    assert reading.weight_kg == pytest.approx(81.5)
    assert reading.body_fat_pct == pytest.approx(18.2)
    assert reading.extras["lean_body_mass_kg"] == pytest.approx(66.7)
    assert reading.recorded_at.isoformat() == "2026-01-10T06:00:00+00:00"


async def test_weight_only_in_pounds(tmp_path):
    export = tmp_path / "export.xml"
    _write(export, _record("BodyMass", 180, "10", unit="lb"))
    reading = await _adapter(export).read()
    assert reading.weight_kg == pytest.approx(81.65)
    assert reading.body_fat_pct is None
    assert reading.extras == {}


async def test_source_filter(tmp_path):
    export = tmp_path / "export.xml"
    _write(export, _record("BodyMass", 80, "09"), _record("BodyMass", 90, "10", source="Other"))
    assert (await _adapter(export, source_name="hume").read()).weight_kg == 80


async def test_same_weighin_is_returned_only_once(tmp_path):
    export = tmp_path / "export.xml"
    _write(export, _record("BodyMass", 80, "09"))
    adapter = _adapter(export)
    await adapter.read()
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(adapter.read(), 0.05)
    _write(export, _record("BodyMass", 80, "09"), _record("BodyMass", 79, "10"))
    assert (await asyncio.wait_for(adapter.read(), 1)).weight_kg == 79


async def test_no_weight_records_raises(tmp_path):
    export = tmp_path / "export.xml"
    _write(export)
    with pytest.raises(RuntimeError, match="No weight records"):
        await _adapter(export).read()


async def test_missing_export(tmp_path):
    adapter = get_scale_adapter({"adapter": "apple_health", "export_path": str(tmp_path / "x")})
    assert adapter.is_available() is False
    with pytest.raises(FileNotFoundError):
        await adapter.connect()

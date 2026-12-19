"""
adapters/scales/apple_health.py
===============================
Scale adapter that reads weigh-ins from an Apple Health export (export.xml).

For scales without a public API that sync to Apple Health. Reads weight, and
body fat and lean body mass when the scale's app writes them.

read() returns the latest weigh-in once. Further calls wait until the export
file contains a newer one.

Configuration:
    hardware:
      scale:
        adapter: apple_health
        export_path: "data/apple_health_export/export.xml"
        source_name: "Hume"     # optional: only use sources containing this text
        poll_seconds: 60        # optional: how often to check for a new export
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from adapters.base import ScaleAdapter, ScaleReading
from adapters.wearables.apple_health import _parse_hk_date

logger = logging.getLogger(__name__)

_WEIGHT = "HKQuantityTypeIdentifierBodyMass"
_FAT = "HKQuantityTypeIdentifierBodyFatPercentage"
_LEAN = "HKQuantityTypeIdentifierLeanBodyMass"

_TO_KG = {"kg": 1.0, "g": 0.001, "lb": 0.45359237, "st": 6.35029318}


class AppleHealthScaleAdapter(ScaleAdapter):
    ADAPTER_NAME = "apple_health"

    def __init__(self, config: dict):
        super().__init__(config)
        path = config.get("export_path")
        self._export_path: Optional[Path] = Path(path) if path else None
        self._source_name: str = config.get("source_name", "").lower()
        self._poll_seconds: float = config.get("poll_seconds", 60)
        self._last: Optional[datetime] = None

    async def connect(self) -> None:
        if not self.is_available():
            raise FileNotFoundError(
                f"Apple Health export not found: {self._export_path}\n"
                "Export from iPhone: Health app → profile → Export All Health Data"
            )

    async def read(self) -> ScaleReading:
        parsed_mtime = None
        while True:
            mtime = self._export_path.stat().st_mtime
            if mtime != parsed_mtime:
                reading = await asyncio.to_thread(self._latest_reading)
                parsed_mtime = mtime
                if reading is None and self._last is None:
                    raise RuntimeError(
                        f"No weight records in {self._export_path}"
                        + (f" for source '{self._source_name}'" if self._source_name else "")
                    )
                if reading and (self._last is None or reading.recorded_at > self._last):
                    self._last = reading.recorded_at
                    return reading
            await asyncio.sleep(self._poll_seconds)

    async def disconnect(self) -> None:
        pass  # nothing to close

    def is_available(self) -> bool:
        return bool(self._export_path and self._export_path.exists())

    def _latest_reading(self) -> Optional[ScaleReading]:
        import xml.etree.ElementTree as ET

        # (timestamp, source) → record type → value
        weighins: dict[tuple[datetime, str], dict[str, float]] = {}

        for _, elem in ET.iterparse(str(self._export_path)):
            rtype = elem.get("type")
            source = elem.get("sourceName", "")
            if rtype in (_WEIGHT, _FAT, _LEAN) and self._source_name in source.lower():
                try:
                    when = _parse_hk_date(elem.get("startDate", "")).astimezone(timezone.utc)
                    value = float(elem.get("value", ""))
                    if rtype == _FAT:
                        value = round(value * 100, 2)  # exported as a fraction
                    else:
                        value = round(value * _TO_KG[elem.get("unit", "kg")], 2)
                    weighins.setdefault((when, source), {})[rtype] = value
                except (ValueError, KeyError) as exc:
                    logger.warning("Skipping unreadable Apple Health record: %r", exc)
            elem.clear()

        complete = [key for key, values in weighins.items() if _WEIGHT in values]
        if not complete:
            return None

        key = max(complete)
        values = weighins[key]
        lean = values.get(_LEAN)
        return ScaleReading(
            recorded_at=key[0],
            weight_kg=values[_WEIGHT],
            body_fat_pct=values.get(_FAT),
            extras={"lean_body_mass_kg": lean} if lean is not None else {},
            adapter_name=self.ADAPTER_NAME,
        )

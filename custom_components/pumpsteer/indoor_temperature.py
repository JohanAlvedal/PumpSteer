"""Weighted indoor temperature aggregation for PumpSteer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Any

from .utils import get_temperature, safe_float

INDOOR_KEYS = (
    "indoor_temp_entity",
    "indoor_temp_entity_2",
    "indoor_temp_entity_3",
)
INDOOR_WEIGHT_KEYS = (
    "indoor_temp_weight_1",
    "indoor_temp_weight_2",
    "indoor_temp_weight_3",
)


@dataclass(frozen=True)
class WeightedIndoorReading:
    """Snapshot of the qualified indoor sensors and their effective weights."""

    temperature: float | None
    rows: tuple[tuple[str, float, float], ...]
    configured_weights: tuple[tuple[str, float], ...]

    @property
    def source_identity(self) -> tuple[tuple[str, float], ...]:
        """Active sensor identities and weights contributing to this reading."""
        return tuple((entity, weight) for entity, weight, _ in self.rows)

    @property
    def entity_attributes(self) -> dict[str, Any]:
        """Template-friendly weight metadata without exposing individual readings."""
        active_weights = (
            {entity: float(weight) for entity, weight, _ in self.rows}
            if self.temperature is not None
            else {}
        )
        total = sum(active_weights.values())
        use_total = total > 0 and isfinite(total)
        configured_sensors = [entity for entity, _ in self.configured_weights]
        active_sensors = [
            entity for entity in configured_sensors if entity in active_weights
        ]
        configured_weights = {
            entity: weight for entity, weight in self.configured_weights
        }
        effective_weights = {
            entity: (
                round(active_weights[entity] / total, 4)
                if use_total and entity in active_weights
                else 0.0
            )
            for entity, _ in self.configured_weights
        }
        sensors = [
            {
                "entity_id": entity,
                "configured_weight": weight,
                "effective_weight": effective_weights[entity],
                "active": entity in active_weights,
            }
            for entity, weight in self.configured_weights
        ]
        return {
            "configured_sensors": configured_sensors,
            "active_sensors": active_sensors,
            "configured_weights": configured_weights,
            "effective_weights": effective_weights,
            "sensors": sensors,
        }


def _to_celsius(hass: Any, entity_id: str, temp: float) -> float | None:
    """Convert a temperature reading to Celsius, or reject incompatible units."""
    state = hass.states.get(entity_id)
    unit = (getattr(state, "attributes", {}) or {}).get("unit_of_measurement")
    if unit in (None, "°C"):
        return temp
    if unit == "°F":
        return (temp - 32.0) * 5.0 / 9.0
    if unit == "K":
        return temp - 273.15
    return None


def read_indoor_temperature(
    hass: Any,
    cfg: dict[str, Any],
    cutoff: datetime | None,
) -> WeightedIndoorReading:
    """Read configured indoor sensors and compute a weighted average.

    Preserves exact single-sensor passthrough when no extra indoor sensors
    are configured.
    """
    rows: list[tuple[str, float, float]] = []
    configured_weights: list[tuple[str, float]] = []
    seen: set[str] = set()
    multiple = any(cfg.get(key) for key in INDOOR_KEYS[1:])

    for entity_key, weight_key in zip(INDOOR_KEYS, INDOOR_WEIGHT_KEYS, strict=True):
        entity = cfg.get(entity_key)
        if not entity or not isinstance(entity, str) or entity in seen:
            continue
        seen.add(entity)
        weight = safe_float(cfg.get(weight_key, 1)) if multiple else 1.0
        configured_weights.append(
            (entity, float(weight) if weight is not None and weight > 0 else 0.0)
        )
        temp = get_temperature(hass, entity, cutoff)
        if temp is not None and multiple:
            temp = _to_celsius(hass, entity, temp)
        if temp is not None and weight is not None and weight > 0:
            rows.append((entity, float(weight), temp))

    temperature: float | None = None
    if rows and not multiple:
        temperature = rows[0][2]
    elif rows:
        weighted = sum(weight * temp for _, weight, temp in rows)
        total = sum(weight for _, weight, _ in rows)
        if isfinite(weighted) and isfinite(total) and total > 0:
            temperature = weighted / total

    return WeightedIndoorReading(
        temperature=temperature,
        rows=tuple(rows),
        configured_weights=tuple(configured_weights),
    )

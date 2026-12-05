"""Optional backup outdoor temperature selection with failback hysteresis."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .utils import get_temperature

OUTDOOR_PRIMARY_KEY = "real_outdoor_entity"
OUTDOOR_BACKUP_KEY = "outdoor_temp_entity_2"
OUTDOOR_KEYS = (OUTDOOR_PRIMARY_KEY, OUTDOOR_BACKUP_KEY)
FAILBACK_RECOVERY_CYCLES = 2


@dataclass(frozen=True)
class OutdoorReading:
    """Selected outdoor temperature reading and backup state."""

    temperature: float | None
    active_entity: str | None
    using_backup: bool
    primary_entity: str | None
    backup_entity: str | None
    primary_recovery_count: int

    @property
    def entity_attributes(self) -> dict[str, Any] | None:
        """Return metadata only when a backup sensor is configured."""
        if not self.backup_entity:
            return None
        return {
            "primary_sensor": self.primary_entity,
            "backup_sensor": self.backup_entity,
            "active_sensor": self.active_entity,
            "using_backup": self.using_backup,
        }


def read_backup_temperature(
    hass: Any,
    entity_id: str | None,
    cutoff: datetime | None,
) -> float | None:
    """Read a backup outdoor sensor if its unit is Celsius or unset."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    unit = (getattr(state, "attributes", {}) or {}).get("unit_of_measurement")
    if unit not in (None, "°C"):
        return None
    return get_temperature(hass, entity_id, cutoff)


def read_outdoor_temperature(
    hass: Any,
    cfg: dict[str, Any],
    cutoff: datetime | None,
    *,
    previous_active: str | None = None,
    previous_primary: str | None = None,
    recovery_count: int = 0,
) -> OutdoorReading:
    """Read outdoor temperature with immediate failover and 2-cycle failback."""
    raw_primary = cfg.get(OUTDOOR_PRIMARY_KEY)
    primary = raw_primary if isinstance(raw_primary, str) and raw_primary else None
    raw_backup = cfg.get(OUTDOOR_BACKUP_KEY)
    backup = (
        raw_backup
        if isinstance(raw_backup, str) and raw_backup and raw_backup != primary
        else None
    )

    primary_temp = get_temperature(hass, primary, cutoff) if primary else None
    if not backup:
        return OutdoorReading(
            temperature=primary_temp,
            active_entity=primary if primary_temp is not None else None,
            using_backup=False,
            primary_entity=primary,
            backup_entity=None,
            primary_recovery_count=0,
        )

    backup_temp = read_backup_temperature(hass, backup, cutoff)
    if previous_active == backup and backup_temp is not None:
        if primary_temp is not None:
            effective_recovery = recovery_count if previous_primary == primary else 0
            next_recovery = effective_recovery + 1
            if next_recovery >= FAILBACK_RECOVERY_CYCLES:
                return OutdoorReading(
                    temperature=primary_temp,
                    active_entity=primary,
                    using_backup=False,
                    primary_entity=primary,
                    backup_entity=backup,
                    primary_recovery_count=0,
                )
            return OutdoorReading(
                temperature=backup_temp,
                active_entity=backup,
                using_backup=True,
                primary_entity=primary,
                backup_entity=backup,
                primary_recovery_count=next_recovery,
            )
        return OutdoorReading(
            temperature=backup_temp,
            active_entity=backup,
            using_backup=True,
            primary_entity=primary,
            backup_entity=backup,
            primary_recovery_count=0,
        )

    if primary_temp is not None:
        return OutdoorReading(
            temperature=primary_temp,
            active_entity=primary,
            using_backup=False,
            primary_entity=primary,
            backup_entity=backup,
            primary_recovery_count=0,
        )
    if backup_temp is not None:
        return OutdoorReading(
            temperature=backup_temp,
            active_entity=backup,
            using_backup=True,
            primary_entity=primary,
            backup_entity=backup,
            primary_recovery_count=0,
        )
    return OutdoorReading(
        temperature=None,
        active_entity=None,
        using_backup=False,
        primary_entity=primary,
        backup_entity=backup,
        primary_recovery_count=0,
    )

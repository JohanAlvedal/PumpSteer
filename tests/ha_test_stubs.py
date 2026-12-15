"""
HA test stubs — ersätter homeassistant-moduler i testmiljö utan HA installerat.

Changelog:
  - FIX: callback-decorator tillagd i homeassistant.core (blockerade collection)
  - FIX: parse_datetime använder fromisoformat
  - FIX: as_local konverterar naive datetime till UTC
  - FIX: RestoreEntity stub med async_get_last_state
  - FIX: vol.Optional tillagd
"""

import datetime as _dt
import sys
import types

# ── homeassistant (root) ──────────────────────────────────────────────────────
ha = types.ModuleType("homeassistant")
sys.modules.setdefault("homeassistant", ha)

# ── config_entries ────────────────────────────────────────────────────────────
config_entries = types.ModuleType("homeassistant.config_entries")


class ConfigEntry:
    pass


class OptionsFlow:
    async def async_step_init(self, user_input=None):
        return {}


class ConfigFlow:
    """Stub för ConfigFlow — används av PumpSteerConfigFlow i control.py."""

    def __init_subclass__(cls, domain=None, **kwargs):
        super().__init_subclass__(**kwargs)

    async def async_step_user(self, user_input=None):
        return {}

    def async_create_entry(self, title="", data=None):
        return {"title": title, "data": data or {}}

    def async_show_form(self, **kwargs):
        return {}

    @classmethod
    def async_get_options_flow(cls, config_entry):
        return None


config_entries.ConfigEntry = ConfigEntry
config_entries.OptionsFlow = OptionsFlow
config_entries.ConfigFlow = ConfigFlow
sys.modules["homeassistant.config_entries"] = config_entries

# ── core ──────────────────────────────────────────────────────────────────────
core = types.ModuleType("homeassistant.core")


class HomeAssistant:
    pass


# FIX: @callback decorator saknades — orsakade collection error
def callback(func):
    """Stub för @callback decorator från homeassistant.core."""
    return func


core.HomeAssistant = HomeAssistant
core.callback = callback
sys.modules["homeassistant.core"] = core

# ── helpers (root) ────────────────────────────────────────────────────────────
helpers = types.ModuleType("homeassistant.helpers")
sys.modules["homeassistant.helpers"] = helpers

# ── helpers.entity ────────────────────────────────────────────────────────────
entity_mod = types.ModuleType("homeassistant.helpers.entity")


class Entity:
    async def async_added_to_hass(self):
        pass

    def async_on_remove(self, callback):
        if not hasattr(self, "_remove_callbacks"):
            self._remove_callbacks = []
        self._remove_callbacks.append(callback)

    async def async_will_remove_from_hass(self):
        for callback in getattr(self, "_remove_callbacks", []):
            callback()

    async def async_remove(self):
        self.removed = True
        await self.async_will_remove_from_hass()


entity_mod.Entity = Entity
sys.modules["homeassistant.helpers.entity"] = entity_mod

# ── helpers.restore_state ─────────────────────────────────────────────────────
restore_state_mod = types.ModuleType("homeassistant.helpers.restore_state")


class RestoreEntity(Entity):
    """Stub för RestoreEntity. async_get_last_state returnerar None i testmiljö."""

    async def async_added_to_hass(self) -> None:
        pass

    async def async_will_remove_from_hass(self) -> None:
        pass

    async def async_get_last_state(self):
        return None


restore_state_mod.RestoreEntity = RestoreEntity
sys.modules["homeassistant.helpers.restore_state"] = restore_state_mod

# ── helpers.event ─────────────────────────────────────────────────────────────
event_mod = types.ModuleType("homeassistant.helpers.event")


def async_track_state_change_event(hass, entity_ids, action):
    return lambda: None


def async_track_time_interval(hass, action, interval):
    return lambda: None


event_mod.async_track_state_change_event = async_track_state_change_event
event_mod.async_track_time_interval = async_track_time_interval
sys.modules["homeassistant.helpers.event"] = event_mod

# ── helpers.entity_registry ───────────────────────────────────────────────────
entity_registry_mod = types.ModuleType("homeassistant.helpers.entity_registry")


class EntityRegistry:
    def async_get_entity_id(self, domain, platform, unique_id):
        return None


def async_get(hass):
    return EntityRegistry()


entity_registry_mod.async_get = async_get
entity_registry_mod.EntityRegistry = EntityRegistry
sys.modules["homeassistant.helpers.entity_registry"] = entity_registry_mod

# ── const ─────────────────────────────────────────────────────────────────────
const = types.ModuleType("homeassistant.const")
const.STATE_UNAVAILABLE = "unavailable"
const.STATE_UNKNOWN = "unknown"
const.STATE_ON = "on"
sys.modules["homeassistant.const"] = const

# ── helpers.typing ────────────────────────────────────────────────────────────
typing_mod = types.ModuleType("homeassistant.helpers.typing")
typing_mod.StateType = object
sys.modules["homeassistant.helpers.typing"] = typing_mod

# ── helpers.device_registry ───────────────────────────────────────────────────
device_registry = types.ModuleType("homeassistant.helpers.device_registry")


class DeviceInfo(dict):
    pass


device_registry.DeviceInfo = DeviceInfo
sys.modules["homeassistant.helpers.device_registry"] = device_registry

# ── helpers.entity_platform ───────────────────────────────────────────────────
entity_platform = types.ModuleType("homeassistant.helpers.entity_platform")


class AddEntitiesCallback:
    pass


entity_platform.AddEntitiesCallback = AddEntitiesCallback
sys.modules["homeassistant.helpers.entity_platform"] = entity_platform

# ── helpers.selector ──────────────────────────────────────────────────────────
selector_mod = types.ModuleType("homeassistant.helpers.selector")


def selector(config):
    return config


selector_mod.selector = selector
sys.modules["homeassistant.helpers.selector"] = selector_mod

# ── helpers.template ──────────────────────────────────────────────────────────
template_mod = types.ModuleType("homeassistant.helpers.template")


def as_datetime(value):
    return value


template_mod.as_datetime = as_datetime
sys.modules["homeassistant.helpers.template"] = template_mod

# ── util.dt ───────────────────────────────────────────────────────────────────
util = types.ModuleType("homeassistant.util")
dt = types.ModuleType("homeassistant.util.dt")


def now():
    """Returnerar aktuell tid med UTC-timezone."""
    return _dt.datetime.now(tz=_dt.timezone.utc)


def parse_datetime(value: str):
    """FIX: Parsar ISO-format datetime-strängar korrekt."""
    if not value or not isinstance(value, str):
        return None
    try:
        return _dt.datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def as_local(dt_obj):
    """FIX: Konverterar naive datetime till UTC i testmiljö."""
    if dt_obj is None:
        return None
    if dt_obj.tzinfo is None:
        return dt_obj.replace(tzinfo=_dt.timezone.utc)
    return dt_obj


dt.now = now
dt.utcnow = now
dt.parse_datetime = parse_datetime
dt.as_local = as_local
util.dt = dt
sys.modules["homeassistant.util"] = util
sys.modules["homeassistant.util.dt"] = dt

storage_mod = types.ModuleType("homeassistant.helpers.storage")


class Store:
    def __init__(self, hass, version, key):
        self.hass = hass
        self.key = key

    async def async_load(self):
        return getattr(self.hass, "storage", {}).get(self.key)

    async def async_save(self, data):
        self.hass.storage[self.key] = data


storage_mod.Store = Store
sys.modules["homeassistant.helpers.storage"] = storage_mod

coordinator_mod = types.ModuleType("homeassistant.helpers.update_coordinator")


class DataUpdateCoordinator:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, hass, **kwargs):
        self.hass = hass
        self.data = None
        self.last_update_success = False
        self._listeners = []

    async def async_refresh(self):
        self.data = await self._async_update_data()
        self.last_update_success = True
        for listener in tuple(self._listeners):
            listener()

    async def async_config_entry_first_refresh(self):
        await self.async_refresh()

    async def async_shutdown(self):
        pass

    def async_add_listener(self, listener):
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def async_set_updated_data(self, data):
        self.data = data
        self.last_update_success = True
        for listener in tuple(self._listeners):
            listener()


class CoordinatorEntity(Entity):
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, coordinator):
        self.coordinator = coordinator


coordinator_mod.DataUpdateCoordinator = DataUpdateCoordinator
coordinator_mod.CoordinatorEntity = CoordinatorEntity
sys.modules["homeassistant.helpers.update_coordinator"] = coordinator_mod

# ── voluptuous ────────────────────────────────────────────────────────────────
vol = types.ModuleType("voluptuous")


def Schema(val):
    return val


def Required(name, default=None):
    return name


def Optional(name, default=None):  # FIX: saknades tidigare
    return name


vol.Schema = Schema
vol.Required = Required
vol.Optional = Optional
sys.modules["voluptuous"] = vol

# ── numpy ─────────────────────────────────────────────────────────────────────
# ── numpy ─────────────────────────────────────────────────────────────────────
np_mod = types.ModuleType("numpy")


def array(x):
    return x


def percentile(arr, percentiles):
    arr = sorted(arr)
    results = []
    for p in percentiles:
        k = int(len(arr) * p / 100)
        if k >= len(arr):
            k = len(arr) - 1
        results.append(arr[k])
    return results


def select(condlist, choicelist, default=None):
    n = len(condlist[0]) if condlist else 0
    out = []
    for i in range(n):
        choice = default
        for cond, val in zip(condlist, choicelist):
            if cond[i]:
                choice = val
                break
        out.append(choice)
    return out


def isscalar(value):
    return not isinstance(value, (list, tuple, dict, set))


np_mod.array = array
np_mod.percentile = percentile
np_mod.select = select
np_mod.isscalar = isscalar
np_mod.bool_ = bool
sys.modules["numpy"] = np_mod

# ── homeassistant.components.recorder ────────────────────────────────────────
# ── homeassistant.components.* ───────────────────────────────────────────────
components_mod = types.ModuleType("homeassistant.components")
components_mod.__path__ = []  # Mark as package

sensor_mod = types.ModuleType("homeassistant.components.sensor")


class SensorEntity(Entity):
    """Minimal SensorEntity stub for tests."""

    @property
    def native_value(self):
        return getattr(self, "_attr_native_value", None)


sensor_mod.SensorEntity = SensorEntity
binary_sensor_mod = types.ModuleType("homeassistant.components.binary_sensor")


class BinarySensorEntity(Entity):
    pass


binary_sensor_mod.BinarySensorEntity = BinarySensorEntity

recorder_mod = types.ModuleType("homeassistant.components.recorder")
history_mod = types.ModuleType("homeassistant.components.recorder.history")


def get_significant_states(*args, **kwargs):
    return {}


history_mod.get_significant_states = get_significant_states
recorder_mod.history = history_mod
sys.modules["homeassistant.components"] = components_mod
sys.modules["homeassistant.components.sensor"] = sensor_mod
sys.modules["homeassistant.components.binary_sensor"] = binary_sensor_mod
sys.modules["homeassistant.components.recorder"] = recorder_mod
sys.modules["homeassistant.components.recorder.history"] = history_mod


# ── helpers.dispatcher ─────────────────────────────────────────────────────────
dispatcher_mod = types.ModuleType("homeassistant.helpers.dispatcher")


def async_dispatcher_connect(hass, signal, target):
    if not hasattr(hass, "_dispatcher"):
        hass._dispatcher = {}
    targets = hass._dispatcher.setdefault(signal, [])
    targets.append(target)
    return lambda: targets.remove(target)


def async_dispatcher_send(hass, signal, *args):
    for target in list(getattr(hass, "_dispatcher", {}).get(signal, [])):
        target(*args)


dispatcher_mod.async_dispatcher_connect = async_dispatcher_connect
dispatcher_mod.async_dispatcher_send = async_dispatcher_send
sys.modules["homeassistant.helpers.dispatcher"] = dispatcher_mod

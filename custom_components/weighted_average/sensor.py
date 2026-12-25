"""Weighted average sensor."""

import math
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.components.sensor.const import (
    DEVICE_CLASS_STATE_CLASSES,
    UNIT_CONVERTERS,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_UNIT_OF_MEASUREMENT,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import get_device_class, get_unit_of_measurement
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .calc import Reading, Result, weighted_average
from .const import (
    CONF_ATTRIBUTE,
    CONF_EMPTY_VALUE,
    CONF_ENABLED_ENTITY,
    CONF_ENABLED_INVERT,
    CONF_ENTITY,
    CONF_ROUND_DIGITS,
    CONF_SOURCES,
    CONF_WEIGHT,
    CONF_WEIGHT_ENTITY,
    DEFAULT_WEIGHT,
    ENTITY_FIELDS,
)

_NO_STATE = (STATE_UNAVAILABLE, STATE_UNKNOWN)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the weighted average sensor."""
    async_add_entities([WeightedAverageSensor(entry)])


def _to_float(value: Any) -> float | None:
    """Return a finite float, or None."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


class WeightedAverageSensor(SensorEntity):
    """The weighted average of a set of entities."""

    _attr_icon = "mdi:scale-balance"
    _attr_should_poll = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    # Live detail that would only bloat the database
    _unrecorded_attributes = frozenset({ATTR_ENTITY_ID, CONF_SOURCES})

    def __init__(self, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        options = entry.options
        self._attr_unique_id = entry.entry_id
        self._attr_name = entry.title
        self._sources: list[dict[str, Any]] = options[CONF_SOURCES]
        self._round_digits = int(options[CONF_ROUND_DIGITS])
        self._empty_value: float | None = options.get(CONF_EMPTY_VALUE)
        self._fixed_unit: str | None = options.get(CONF_UNIT_OF_MEASUREMENT)
        self._attr_native_unit_of_measurement = self._fixed_unit

    async def async_added_to_hass(self) -> None:
        """Follow every entity the average depends on."""
        tracked = {
            source[field]
            for source in self._sources
            for field in ENTITY_FIELDS
            if source.get(field)
        }
        self.async_on_remove(
            async_track_state_change_event(self.hass, tracked, self._async_changed)
        )
        self._update()

    @callback
    def _async_changed(self, event: Event[EventStateChangedData]) -> None:
        """Recalculate when a source, weight or include entity changes."""
        self._update()
        self.async_write_ha_state()

    @callback
    def _update(self) -> None:
        """Recalculate the average."""
        self._update_unit_and_device_class()
        readings = [self._read(source) for source in self._sources]
        result = weighted_average(readings)

        value = self._empty_value if result.average is None else result.average
        self._attr_available = value is not None
        # Adding 0.0 turns -0.0 into 0.0
        self._attr_native_value = (
            None if value is None else round(value, self._round_digits) + 0.0
        )
        self._attr_extra_state_attributes = self._attributes(readings, result)

    def _attributes(self, readings: list[Reading], result: Result) -> dict[str, Any]:
        """Return the working behind the average."""
        total = result.total_weight
        return {
            "weighted_sum": round(result.weighted_sum, 4) + 0.0,
            "total_weight": round(total, 4),
            "sources_counted": sum(r.counted and r.weight > 0 for r in readings),
            "sources_total": len(readings),
            ATTR_ENTITY_ID: [r.entity_id for r in readings],
            CONF_SOURCES: [
                {
                    "entity_id": r.entity_id,
                    "value": r.value,
                    "weight": r.weight,
                    "share": (
                        round(100 * r.weight / total, 1) if r.counted and total else 0.0
                    ),
                    "excluded": r.excluded,
                }
                for r in readings
            ],
        }

    def _read(self, source: dict[str, Any]) -> Reading:
        """Read one source."""
        entity_id: str = source[CONF_ENTITY]
        value, value_problem = self._read_value(source)
        weight, weight_problem = self._read_weight(source)
        problem = self._check_enabled(source) or value_problem or weight_problem
        return Reading(entity_id, value, weight, problem)

    def _check_enabled(self, source: dict[str, Any]) -> str | None:
        """Return why the include entity leaves the source out, if it does."""
        if not (entity_id := source.get(CONF_ENABLED_ENTITY)):
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in _NO_STATE:
            return "include_entity_unavailable"
        is_on = state.state == STATE_ON
        return "disabled" if is_on == source.get(CONF_ENABLED_INVERT, False) else None

    def _read_weight(self, source: dict[str, Any]) -> tuple[float | None, str | None]:
        """Return the weight, and a problem if it cannot be used."""
        if entity_id := source.get(CONF_WEIGHT_ENTITY):
            state = self.hass.states.get(entity_id)
            weight = _to_float(state.state) if state else None
        else:
            weight = float(source.get(CONF_WEIGHT, DEFAULT_WEIGHT))
        if weight is None:
            return None, "weight_unavailable"
        if weight < 0:
            return weight, "negative_weight"
        return weight, None

    def _read_value(self, source: dict[str, Any]) -> tuple[float | None, str | None]:
        """Return the value in the sensor's unit, and a problem if there is one."""
        state = self.hass.states.get(source[CONF_ENTITY])
        if state is None or state.state in _NO_STATE:
            return None, "unavailable"
        attribute = source.get(CONF_ATTRIBUTE)
        value = _to_float(state.attributes.get(attribute) if attribute else state.state)
        if value is None:
            return None, "not_numeric"

        # An attribute carries no unit of its own, so it is taken as given
        unit = None if attribute else state.attributes.get("unit_of_measurement")
        target = self._attr_native_unit_of_measurement
        if unit is None or target is None or unit == target:
            return value, None
        for converter in UNIT_CONVERTERS.values():
            if unit in converter.VALID_UNITS and target in converter.VALID_UNITS:
                return converter.convert(value, unit, target), None
        return value, "unit_mismatch"

    def _update_unit_and_device_class(self) -> None:
        """Take the first source's unit, and a device class all sources share.

        The registry is consulted for sources that are not loaded yet, so the
        unit does not depend on the order things start in.
        """
        units: list[str | None] = []
        device_classes: set[str | None] = set()
        for source in self._sources:
            if source.get(CONF_ATTRIBUTE):
                continue
            try:
                units.append(get_unit_of_measurement(self.hass, source[CONF_ENTITY]))
                device_classes.add(get_device_class(self.hass, source[CONF_ENTITY]))
            except HomeAssistantError:
                # Not loaded and not in the registry: nothing to learn from it
                continue

        if self._fixed_unit is None:
            if unit := next((unit for unit in units if unit), None):
                self._attr_native_unit_of_measurement = unit

        if units:
            self._attr_device_class = self._shared_device_class(device_classes)

    def _shared_device_class(
        self, device_classes: set[str | None]
    ) -> SensorDeviceClass | None:
        """Return the common device class if it suits an averaged sensor."""
        if len(device_classes) != 1:
            return None
        try:
            device_class = SensorDeviceClass(device_classes.pop())
        except ValueError:
            return None
        # Energy, for example, cannot be a measurement
        if SensorStateClass.MEASUREMENT not in DEVICE_CLASS_STATE_CLASSES.get(
            device_class, set()
        ):
            return None
        converter = UNIT_CONVERTERS.get(device_class)
        unit = self._attr_native_unit_of_measurement
        if converter and unit not in converter.VALID_UNITS:
            return None
        return device_class

"""Weighted average and error score sensors."""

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
    split_entity_id,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import get_device_class, get_unit_of_measurement
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .calc import Reading, error_score, error_size, weighted_average
from .const import (
    CONF_ATTRIBUTE,
    CONF_DIRECTION,
    CONF_EMPTY_VALUE,
    CONF_ENABLED_ENTITY,
    CONF_ENABLED_INVERT,
    CONF_ENTITY,
    CONF_FALLBACK_ENTITY,
    CONF_KIND,
    CONF_METHODS,
    CONF_ROUND_DIGITS,
    CONF_SOURCES,
    CONF_TARGET_ATTRIBUTE,
    CONF_TARGET_ENTITY,
    CONF_WEIGHT,
    CONF_WEIGHT_ENTITY,
    DEFAULT_WEIGHT,
    ENTITY_FIELDS,
    KIND_ERROR,
    METHODS,
    SQUARED_METHODS,
    THERMOSTAT_DOMAINS,
    THERMOSTAT_TEMPERATURES,
)

_NO_STATE = (STATE_UNAVAILABLE, STATE_UNKNOWN)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of a config entry."""
    if entry.options.get(CONF_KIND) != KIND_ERROR:
        async_add_entities([WeightedAverageSensor(entry)])
        return

    sensors = [
        ErrorScoreSensor(entry, method) for method in entry.options[CONF_METHODS]
    ]
    # Remove the sensors of methods that are no longer selected
    registry = er.async_get(hass)
    wanted = {sensor.unique_id for sensor in sensors}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id not in wanted:
            registry.async_remove(entity.entity_id)
    async_add_entities(sensors)


def _to_float(value: Any) -> float | None:
    """Return a finite float, or None."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _is_thermostat(entity_id: str) -> bool:
    """Return whether an entity keeps its temperatures in attributes."""
    return split_entity_id(entity_id)[0] in THERMOSTAT_DOMAINS


def _actual_attribute(entity_id: str, attribute: str | None) -> str | None:
    """Return the attribute that holds the actual value, or None for the state."""
    if attribute is None and _is_thermostat(entity_id):
        return "current_temperature"
    return attribute


def _target_attribute(entity_id: str, attribute: str | None) -> str | None:
    """Return the attribute that holds the target, or None for the state."""
    if attribute is None and _is_thermostat(entity_id):
        return "temperature"
    return attribute


class WeightedSensor(SensorEntity):
    """A value worked out from a set of weighted entities."""

    _attr_should_poll = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    # Live detail that would only bloat the database
    _unrecorded_attributes = frozenset({ATTR_ENTITY_ID, CONF_SOURCES})
    # Whether values are differences, so 0 °C is 0 °F rather than 32 °F
    _values_are_differences = False
    _attr_device_class: SensorDeviceClass | None = None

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
        """Recalculate the value."""
        self._update_unit_and_device_class()
        readings = [self._read(source) for source in self._sources]
        result = self._calculate(readings)
        value = self._empty_value if result is None else result
        # With no value the state is unknown rather than unavailable, because
        # an unavailable entity would hide why each source was left out.
        # Adding 0.0 turns -0.0 into 0.0
        self._attr_native_value = (
            None if value is None else round(value, self._round_digits) + 0.0
        )
        self._attr_extra_state_attributes = {
            **self._totals(readings),
            "sources_counted": sum(r.counted and r.weight > 0 for r in readings),
            "sources_total": len(readings),
            ATTR_ENTITY_ID: [r.entity_id for r in readings],
            CONF_SOURCES: self._describe(readings),
        }

    def _calculate(self, readings: list[Reading]) -> float | None:
        """Return the value, or None if nothing counts."""
        raise NotImplementedError

    def _totals(self, readings: list[Reading]) -> dict[str, Any]:
        """Return the attributes particular to this kind of sensor."""
        raise NotImplementedError

    def _portion(self, reading: Reading) -> float:
        """Return how much a counted source adds, for its share of the total."""
        raise NotImplementedError

    def _describe(self, readings: list[Reading]) -> list[dict[str, Any]]:
        """Return the working for each source."""
        portions = [self._portion(r) if r.counted else 0.0 for r in readings]
        total = sum(portions)
        return [
            {
                "entity_id": r.entity_id,
                "value": r.value,
                "weight": r.weight,
                "share": round(100 * portion / total, 1) if total else 0.0,
                "excluded": r.excluded,
                **(
                    {"actual": r.actual, "target": r.target}
                    if source.get(CONF_TARGET_ENTITY)
                    else {}
                ),
                **(
                    {"read_from": r.read_from}
                    if source.get(CONF_FALLBACK_ENTITY)
                    else {}
                ),
            }
            for source, r, portion in zip(
                self._sources, readings, portions, strict=True
            )
        ]

    def _read(self, source: dict[str, Any]) -> Reading:
        """Read one source."""
        entity_id: str = source[CONF_ENTITY]
        has_target = CONF_TARGET_ENTITY in source
        actual, problem, read_from = self._read_actual(source, has_target)
        weight, weight_problem = self._read_weight(source)

        value, target = actual, None
        if has_target:
            target, target_problem = self._read_target(source)
            problem = problem or target_problem
            value = None if problem else round(target - actual, 6) + 0.0

        return Reading(
            entity_id,
            value,
            weight,
            self._check_enabled(source) or problem or weight_problem,
            actual,
            target,
            read_from,
        )

    def _read_actual(
        self, source: dict[str, Any], has_target: bool
    ) -> tuple[float | None, str | None, str | None]:
        """Return the actual value, any problem, and the entity it came from."""
        # A value that is itself a difference converts without an offset, but
        # one that a target will be compared with is an ordinary value
        difference = self._values_are_differences and not has_target
        entity_id = source[CONF_ENTITY]
        attribute = _actual_attribute(entity_id, source.get(CONF_ATTRIBUTE))
        value, problem = self._read_number(entity_id, attribute, difference)
        if problem and (fallback := source.get(CONF_FALLBACK_ENTITY)):
            other, other_problem = self._read_number(
                fallback, _actual_attribute(fallback, None), difference
            )
            if other_problem is None:
                return other, None, fallback
        return value, problem, None if problem else entity_id

    def _read_target(self, source: dict[str, Any]) -> tuple[float | None, str | None]:
        """Return the target, and a problem if it cannot be used."""
        entity_id = source[CONF_TARGET_ENTITY]
        attribute = _target_attribute(entity_id, source.get(CONF_TARGET_ATTRIBUTE))
        value, problem = self._read_number(entity_id, attribute, False)
        return value, f"target_{problem}" if problem else None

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

    def _read_number(
        self, entity_id: str, attribute: str | None, difference: bool
    ) -> tuple[float | None, str | None]:
        """Return a number in the sensor's unit, and a problem if there is one."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state in _NO_STATE:
            return None, "unavailable"
        value = _to_float(state.attributes.get(attribute) if attribute else state.state)
        if value is None:
            return None, "not_numeric"

        if attribute:
            unit = self._attribute_unit(entity_id, attribute)
        else:
            unit = state.attributes.get("unit_of_measurement")
        target = self._attr_native_unit_of_measurement
        if unit is None or target is None or unit == target:
            return value, None
        for device_class, converter in UNIT_CONVERTERS.items():
            if difference and device_class == SensorDeviceClass.TEMPERATURE:
                continue
            if unit in converter.VALID_UNITS and target in converter.VALID_UNITS:
                return converter.convert(value, unit, target), None
        return value, "unit_mismatch"

    def _attribute_unit(self, entity_id: str, attribute: str) -> str | None:
        """Return the unit of an attribute, where it is known.

        Thermostats report in the unit Home Assistant is set to. Any other
        attribute has no unit of its own, so its value is taken as given.
        """
        if _is_thermostat(entity_id) and attribute in THERMOSTAT_TEMPERATURES:
            return self.hass.config.units.temperature_unit
        return None

    def _update_unit_and_device_class(self) -> None:
        """Take the first source's unit, and a device class all sources share.

        The registry is consulted for sources that are not loaded yet, so the
        unit does not depend on the order things start in.
        """
        units: list[str | None] = []
        device_classes: set[str | None] = set()
        for source in self._sources:
            entity_id = source[CONF_ENTITY]
            if attribute := _actual_attribute(entity_id, source.get(CONF_ATTRIBUTE)):
                if (unit := self._attribute_unit(entity_id, attribute)) is None:
                    continue
                device_class: str | None = SensorDeviceClass.TEMPERATURE
            else:
                try:
                    unit = get_unit_of_measurement(self.hass, entity_id)
                    device_class = get_device_class(self.hass, entity_id)
                except HomeAssistantError:
                    # Not loaded and not in the registry: nothing to learn from it
                    continue
            if device_class == SensorDeviceClass.TEMPERATURE and (
                self._values_are_differences or CONF_TARGET_ENTITY in source
            ):
                device_class = SensorDeviceClass.TEMPERATURE_DELTA
            units.append(unit)
            device_classes.add(device_class)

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


class WeightedAverageSensor(WeightedSensor):
    """The weighted average of a set of entities."""

    _attr_icon = "mdi:scale-balance"

    def _calculate(self, readings: list[Reading]) -> float | None:
        """Return the weighted average."""
        return weighted_average(readings).average

    def _totals(self, readings: list[Reading]) -> dict[str, Any]:
        """Return the two sums the average is made from."""
        result = weighted_average(readings)
        return {
            "weighted_sum": round(result.weighted_sum, 4) + 0.0,
            "total_weight": round(result.total_weight, 4),
        }

    def _portion(self, reading: Reading) -> float:
        """Return the weight of a source."""
        return reading.weight


class ErrorScoreSensor(WeightedSensor):
    """A score for a set of errors, by one method."""

    _attr_icon = "mdi:target"
    _values_are_differences = True

    def __init__(self, entry: ConfigEntry, method: str) -> None:
        """Initialize the sensor."""
        super().__init__(entry)
        self._method = method
        self._direction: str = entry.options[CONF_DIRECTION]
        self._attr_unique_id = f"{entry.entry_id}_{method}"
        self._attr_name = f"{entry.title} {METHODS[method]}"

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the unit, squared if the score is."""
        unit = self._attr_native_unit_of_measurement
        return f"{unit}²" if unit and self._method in SQUARED_METHODS else unit

    @property
    def device_class(self) -> SensorDeviceClass | None:
        """Return the device class, which no squared unit has."""
        return None if self._method in SQUARED_METHODS else self._attr_device_class

    def _calculate(self, readings: list[Reading]) -> float | None:
        """Return the score."""
        return error_score(readings, self._method, self._direction)

    def _totals(self, readings: list[Reading]) -> dict[str, Any]:
        """Return the settings and total weight behind the score."""
        return {
            "method": self._method,
            "direction": self._direction,
            "total_weight": round(weighted_average(readings).total_weight, 4),
        }

    def _portion(self, reading: Reading) -> float:
        """Return what a source adds to the score."""
        size = error_size(reading.value, self._direction)
        if self._method in ("mean_absolute", "sum_absolute"):
            return size * reading.weight
        if self._method == "max_absolute":
            return size if reading.weight > 0 else 0.0
        return size * size * reading.weight

"""Tests for sources that work out an error from a target."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.weighted_average.const import DOMAIN
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

C = {"unit_of_measurement": "°C", "device_class": "temperature"}
F = {"unit_of_measurement": "°F", "device_class": "temperature"}


async def make(hass, sources, kind="average", **options):
    options = {"name": "T", "kind": kind, "round_digits": 2, "sources": sources,
               **options}
    if kind == "error":
        options |= {"methods": ["max_absolute"], "direction": "both"}
    entry = MockConfigEntry(domain=DOMAIN, title="T", options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def put(hass, entity_id, state, attrs=None):
    hass.states.async_set(entity_id, state, attrs or {})
    await hass.async_block_till_done()


def source(hass, entity_id="sensor.t"):
    return hass.states.get(entity_id).attributes["sources"][0]


async def test_thermostat_target_and_room_sensor(hass):
    await put(hass, "sensor.room", 19.6, C)
    await put(hass, "climate.trv", "heat",
              {"temperature": 20, "current_temperature": 21})
    await make(hass, [{"entity": "sensor.room", "target_entity": "climate.trv"}])
    state = hass.states.get("sensor.t")
    assert state.state == "0.4"
    assert state.attributes["unit_of_measurement"] == "°C"
    assert state.attributes["device_class"] == "temperature_delta"
    assert source(hass)["actual"] == 19.6
    assert source(hass)["target"] == 20
    # Only an attribute of the target changes
    await put(hass, "climate.trv", "heat",
              {"temperature": 18, "current_temperature": 21})
    assert hass.states.get("sensor.t").state == "-1.6"


async def test_thermostat_alone(hass):
    await put(hass, "climate.trv", "heat",
              {"temperature": 20, "current_temperature": 21})
    await make(hass, [{"entity": "climate.trv", "target_entity": "climate.trv"}])
    state = hass.states.get("sensor.t")
    assert state.state == "-1.0"
    assert state.attributes["unit_of_measurement"] == "°C"


async def test_explicit_attributes(hass):
    await put(hass, "climate.trv", "heat_cool",
              {"target_temp_low": 18, "temperature": None, "floor": 17})
    await make(hass, [{"entity": "climate.trv", "attribute": "floor",
                       "target_entity": "climate.trv",
                       "target_attribute": "target_temp_low"}])
    assert hass.states.get("sensor.t").state == "1.0"


async def test_fallback(hass):
    await put(hass, "sensor.room", 19, C)
    await put(hass, "climate.trv", "heat",
              {"temperature": 20, "current_temperature": 21})
    await make(hass, [{"entity": "sensor.room", "fallback_entity": "climate.trv",
                       "target_entity": "climate.trv"}])
    assert source(hass)["read_from"] == "sensor.room"
    await put(hass, "sensor.room", "unavailable")
    assert hass.states.get("sensor.t").state == "-1.0"
    assert source(hass)["read_from"] == "climate.trv"
    await put(hass, "sensor.room", 19, C)
    assert hass.states.get("sensor.t").state == "1.0"
    await put(hass, "sensor.room", "unavailable")
    await put(hass, "climate.trv", "unavailable")
    assert hass.states.get("sensor.t").state == "unknown"
    assert source(hass)["excluded"] == "unavailable"


@pytest.mark.parametrize(
    ("state", "attrs", "reason"),
    [("unavailable", {}, "target_unavailable"),
     ("off", {"temperature": None}, "target_not_numeric")],
)
async def test_bad_target_never_reads_as_zero(hass, state, attrs, reason):
    await put(hass, "sensor.room", 19, C)
    await put(hass, "climate.trv", state, attrs)
    await make(hass, [{"entity": "sensor.room", "target_entity": "climate.trv"}])
    assert hass.states.get("sensor.t").state == "unknown"
    assert source(hass)["excluded"] == reason
    assert source(hass)["value"] is None


@pytest.mark.parametrize("kind", ["average", "error"])
async def test_target_and_actual_in_different_units(hass, kind):
    """68 °F is 20 °C, so the error is 1 °C whichever kind of helper it is."""
    await put(hass, "sensor.room", 19, C)
    await put(hass, "input_number.goal", 68, F)
    await make(hass, [{"entity": "sensor.room", "target_entity": "input_number.goal"}],
               kind)
    entity_id = "sensor.t" if kind == "average" else "sensor.t_largest"
    assert float(hass.states.get(entity_id).state) == 1


async def test_thermostat_follows_the_unit_system(hass):
    hass.config.units = US_CUSTOMARY_SYSTEM
    await put(hass, "sensor.room", 19, C)
    await put(hass, "climate.trv", "heat", {"temperature": 68})
    await make(hass, [{"entity": "sensor.room", "target_entity": "climate.trv"}],
               unit_of_measurement="°C")
    assert source(hass)["value"] == 1


async def test_non_temperature_target(hass):
    await put(hass, "sensor.humidity", 60, {"unit_of_measurement": "%"})
    await put(hass, "input_number.goal", 50)
    await make(hass, [{"entity": "sensor.humidity",
                       "target_entity": "input_number.goal"}], "error")
    state = hass.states.get("sensor.t_largest")
    assert float(state.state) == 10
    assert state.attributes["unit_of_measurement"] == "%"

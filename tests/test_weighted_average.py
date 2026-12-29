"""Tests for the Weighted Average integration."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.weighted_average.const import DOMAIN
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

SENSOR = "sensor.avg"
TEMP = {"unit_of_measurement": "°C", "device_class": "temperature"}


async def make(hass, sources, **options):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Avg",
        options={"name": "Avg", "round_digits": 2, "sources": sources, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def put(hass, entity_id, state, attrs=None):
    hass.states.async_set(entity_id, state, attrs or {})
    await hass.async_block_till_done()


def excluded(hass, index=0):
    return hass.states.get(SENSOR).attributes["sources"][index]["excluded"]


async def test_zoned_heating(hass):
    """A seven-zone heating setup: sum -311.5, weight 215."""
    rooms = {
        "room_a": (-5.4, 5), "dining": (-0.3, 100), "room_b": (-5.5, 5),
        "hallway": (-1.7, 0), "room_c": (-5.4, 5), "lounge": (-2.0, 100),
        "study": (-5.8, 0),
    }
    for room, (error, weight) in rooms.items():
        hass.states.async_set(f"sensor.{room}_terr_raw", error, TEMP)
        hass.states.async_set(f"input_number.{room}_terr_weight", weight)
        hass.states.async_set(f"input_boolean.{room}_heat_enabled", "on")
    await make(
        hass,
        [
            {
                "entity": f"sensor.{r}_terr_raw",
                "weight_entity": f"input_number.{r}_terr_weight",
                "enabled_entity": f"input_boolean.{r}_heat_enabled",
            }
            for r in rooms
        ],
        empty_value=0,
    )
    state = hass.states.get(SENSOR)
    assert state.state == "-1.45"
    assert state.attributes["weighted_sum"] == -311.5
    assert state.attributes["total_weight"] == 215
    assert state.attributes["sources_counted"] == 5
    assert state.attributes["unit_of_measurement"] == "°C"
    assert state.attributes["device_class"] == "temperature"

    # A window opens: the room leaves both sums
    await put(hass, "input_boolean.lounge_heat_enabled", "off")
    assert float(hass.states.get(SENSOR).state) == round(-111.5 / 115, 2)

    # Every room off: no demand rather than a division by zero
    for room in rooms:
        await put(hass, f"input_boolean.{room}_heat_enabled", "off")
    assert float(hass.states.get(SENSOR).state) == 0


async def test_fixed_and_default_weights(hass):
    await put(hass, "sensor.a", 10)
    await put(hass, "sensor.b", 20)
    await make(hass, [{"entity": "sensor.a", "weight": 3}, {"entity": "sensor.b"}])
    assert hass.states.get(SENSOR).state == "12.5"


@pytest.mark.parametrize(
    ("bad", "reason"),
    [("unavailable", "unavailable"), ("unknown", "unavailable"),
     ("hot", "not_numeric"), ("nan", "not_numeric"), ("inf", "not_numeric")],
)
async def test_bad_value_is_left_out_and_recovers(hass, bad, reason):
    await put(hass, "sensor.a", 10)
    await put(hass, "sensor.b", 20)
    await make(hass, [{"entity": "sensor.a"}, {"entity": "sensor.b"}])
    await put(hass, "sensor.a", bad)
    assert hass.states.get(SENSOR).state == "20.0"
    assert excluded(hass) == reason
    await put(hass, "sensor.a", 10)
    assert hass.states.get(SENSOR).state == "15.0"


async def test_weight_problems(hass):
    await put(hass, "sensor.a", 10)
    await put(hass, "sensor.b", 20)
    await make(
        hass,
        [{"entity": "sensor.a", "weight_entity": "number.w"}, {"entity": "sensor.b"}],
    )
    assert excluded(hass) == "weight_unavailable"
    await put(hass, "number.w", -5)
    assert excluded(hass) == "negative_weight"
    assert hass.states.get(SENSOR).state == "20.0"
    await put(hass, "number.w", 1)
    assert hass.states.get(SENSOR).state == "15.0"


async def test_nothing_counts_is_unknown_and_says_why(hass):
    await put(hass, "sensor.a", 10)
    await make(hass, [{"entity": "sensor.a", "weight": 0}])
    state = hass.states.get(SENSOR)
    assert state.state == "unknown"
    assert state.attributes["sources"][0]["weight"] == 0


async def test_inverted_include(hass):
    await put(hass, "sensor.a", 10)
    await put(hass, "sensor.b", 20)
    await put(hass, "binary_sensor.window", "off")
    await make(
        hass,
        [
            {"entity": "sensor.a", "enabled_entity": "binary_sensor.window",
             "enabled_invert": True},
            {"entity": "sensor.b"},
        ],
    )
    assert hass.states.get(SENSOR).state == "15.0"
    await put(hass, "binary_sensor.window", "on")
    assert excluded(hass) == "disabled"
    await put(hass, "binary_sensor.window", "unavailable")
    assert excluded(hass) == "include_entity_unavailable"
    assert hass.states.get(SENSOR).state == "20.0"


async def test_units_are_converted_or_rejected(hass):
    await put(hass, "sensor.a", 10, TEMP)
    await put(hass, "sensor.b", 68, {**TEMP, "unit_of_measurement": "°F"})
    await put(hass, "sensor.c", 5, {"unit_of_measurement": "kWh"})
    await make(hass, [{"entity": f"sensor.{x}"} for x in "abc"])
    assert hass.states.get(SENSOR).state == "15.0"
    assert excluded(hass, 2) == "unit_mismatch"


async def test_energy_does_not_get_an_invalid_device_class(hass, caplog):
    await put(hass, "sensor.a", 10,
              {"unit_of_measurement": "kWh", "device_class": "energy"})
    await make(hass, [{"entity": "sensor.a"}])
    state = hass.states.get(SENSOR)
    assert state.attributes["unit_of_measurement"] == "kWh"
    assert "device_class" not in state.attributes
    assert "is using" not in caplog.text


async def test_attribute_source(hass):
    await put(hass, "climate.a", "heat", {"current_temperature": 21.5})
    await make(hass, [{"entity": "climate.a", "attribute": "current_temperature"}],
               unit_of_measurement="°C")
    state = hass.states.get(SENSOR)
    assert state.state == "21.5"
    assert state.attributes["unit_of_measurement"] == "°C"


async def test_source_appearing_after_startup(hass):
    await make(hass, [{"entity": "sensor.late"}])
    assert hass.states.get(SENSOR).state == "unknown"
    await put(hass, "sensor.late", 7, TEMP)
    state = hass.states.get(SENSOR)
    assert state.state == "7.0"
    assert state.attributes["unit_of_measurement"] == "°C"


async def test_rename_is_followed(hass):
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", "x", "1", suggested_object_id="a")
    await put(hass, "sensor.a", 10)
    entry = await make(hass, [{"entity": "sensor.a", "weight": 2}])
    registry.async_update_entity("sensor.a", new_entity_id="sensor.z")
    await put(hass, "sensor.z", 30)
    assert entry.options["sources"] == [{"entity": "sensor.z", "weight": 2}]
    assert hass.states.get(SENSOR).state == "30.0"


async def test_config_and_options_flow(hass):
    await put(hass, "sensor.a", 10)
    await put(hass, "sensor.b", 20)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "average"}
    )
    assert result["type"] is FlowResultType.FORM
    flow = hass.config_entries.flow.async_configure
    result = await flow(result["flow_id"],
                        {"name": "Avg", "sources": [], "round_digits": 2})
    assert result["errors"] == {"base": "no_sources"}
    result = await flow(
        result["flow_id"],
        {"name": "Avg", "round_digits": 1,
         "sources": [{"entity": "sensor.a", "attribute": "", "weight": 1}]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert result["options"]["sources"] == [{"entity": "sensor.a", "weight": 1}]
    assert hass.states.get(SENSOR).state == "10.0"

    entry = result["result"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    configure = hass.config_entries.options.async_configure
    result = await configure(result["flow_id"],
                             {"round_digits": 1, "sources": [{"entity": SENSOR}]})
    assert result["errors"] == {"base": "self_reference"}
    result = await configure(
        result["flow_id"],
        {"round_digits": 1, "sources": [{"entity": "sensor.a"}, {"entity": "sensor.b"}]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get(SENSOR).state == "15.0"
    assert await hass.config_entries.async_unload(entry.entry_id)

"""Tests for error score helpers."""

import math

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.weighted_average.const import DOMAIN, METHODS
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

TEMP = {"unit_of_measurement": "°C", "device_class": "temperature"}

# Error and weight of a seven-zone heating setup, positive meaning too cold
ZONES = [(-4.4, 5), (0.3, 100), (-0.7, 0), (-3.8, 5), (-1.2, 100), (-4.2, 0), (-4.5, 5)]


async def make(hass, methods, direction="both", zones=ZONES, attrs=TEMP, **options):
    sources = []
    for i, (error, weight) in enumerate(zones):
        hass.states.async_set(f"sensor.e{i}", error, attrs)
        sources.append({"entity": f"sensor.e{i}", "weight": weight})
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Err",
        options={"name": "Err", "kind": "error", "round_digits": 3,
                 "sources": sources, "methods": methods, "direction": direction,
                 **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def value(hass, method):
    name = METHODS[method].lower().replace(" ", "_")
    return hass.states.get(f"sensor.err_{name}")


async def test_every_method(hass, caplog):
    await make(hass, list(METHODS))
    squares, sizes, weight = 423.25, 213.5, 215
    expected = {
        "rms": math.sqrt(squares / weight),
        "mean_absolute": sizes / weight,
        "mean_squared": squares / weight,
        "sum_absolute": sizes,
        "sum_squared": squares,
        "max_absolute": 4.5,
    }
    for method, result in expected.items():
        assert float(value(hass, method).state) == pytest.approx(result, abs=0.001)
    assert value(hass, "rms").attributes["unit_of_measurement"] == "°C"
    assert value(hass, "rms").attributes["device_class"] == "temperature_delta"
    assert value(hass, "sum_squared").attributes["unit_of_measurement"] == "°C²"
    assert "device_class" not in value(hass, "sum_squared").attributes
    assert "Traceback" not in caplog.text
    assert "is using" not in caplog.text


@pytest.mark.parametrize(
    ("direction", "rms", "largest"),
    [("positive", math.sqrt(9 / 215), 0.3), ("negative", math.sqrt(414.25 / 215), 4.5)],
)
async def test_direction(hass, direction, rms, largest):
    await make(hass, ["rms", "max_absolute"], direction)
    assert float(value(hass, "rms").state) == pytest.approx(rms, abs=0.001)
    assert float(value(hass, "max_absolute").state) == largest


async def test_share_is_of_the_score(hass):
    await make(hass, ["sum_squared"], zones=[(1, 1), (-3, 1)])
    sources = value(hass, "sum_squared").attributes["sources"]
    assert [s["share"] for s in sources] == [10.0, 90.0]


async def test_differences_convert_without_an_offset(hass):
    entry = await make(hass, ["max_absolute"], zones=[(0, 1), (0, 1)])
    hass.states.async_set("sensor.e1", 9, {**TEMP, "unit_of_measurement": "°F"})
    await hass.async_block_till_done()
    assert float(value(hass, "max_absolute").state) == 5
    assert entry.state is config_entries.ConfigEntryState.LOADED


async def test_nothing_counts(hass):
    await make(hass, ["rms", "sum_squared"], zones=[(2, 0)])
    assert value(hass, "rms").state == "unavailable"
    assert value(hass, "sum_squared").state == "unavailable"


async def test_nothing_counts_value(hass):
    await make(hass, ["rms"], zones=[(2, 0)], empty_value=0)
    assert float(value(hass, "rms").state) == 0


async def test_flow_and_changing_methods(hass):
    hass.states.async_set("sensor.a", 3, TEMP)
    configure = hass.config_entries.flow.async_configure
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await configure(result["flow_id"], {"next_step_id": "error"})
    form = {"name": "Err", "round_digits": 2, "direction": "both",
            "sources": [{"entity": "sensor.a"}]}
    result = await configure(result["flow_id"], {**form, "methods": []})
    assert result["errors"] == {"base": "no_methods"}
    result = await configure(
        result["flow_id"], {**form, "methods": ["rms", "sum_squared"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert value(hass, "sum_squared").state == "9.0"

    entry = result["result"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "error"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"round_digits": 2, "direction": "both", "sources": form["sources"],
         "methods": ["rms", "mean_absolute"]},
    )
    await hass.async_block_till_done()
    assert entry.options["kind"] == "error"
    ids = {e.entity_id for e in er.async_entries_for_config_entry(
        er.async_get(hass), entry.entry_id)}
    assert ids == {"sensor.err_rms", "sensor.err_mean_absolute"}
    assert value(hass, "sum_squared") is None

"""Config flow for the Weighted Average integration."""

from collections.abc import Mapping
from typing import Any, cast

import voluptuous as vol

from homeassistant.const import CONF_NAME, CONF_UNIT_OF_MEASUREMENT
from homeassistant.helpers import entity_registry as er, selector
from homeassistant.helpers.schema_config_entry_flow import (
    SchemaCommonFlowHandler,
    SchemaConfigFlowHandler,
    SchemaFlowError,
    SchemaFlowFormStep,
    SchemaOptionsFlowHandler,
)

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
    DEFAULT_ROUND_DIGITS,
    DOMAIN,
    ENTITY_FIELDS,
)

_NUMERIC_DOMAINS = ["sensor", "number", "input_number", "counter"]
_ON_OFF_DOMAINS = ["binary_sensor", "input_boolean", "switch", "schedule"]


def _number(**config: Any) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(mode=selector.NumberSelectorMode.BOX, **config)
    )


_SOURCES_SELECTOR = selector.ObjectSelector(
    selector.ObjectSelectorConfig(
        multiple=True,
        label_field=CONF_ENTITY,
        description_field=CONF_WEIGHT_ENTITY,
        translation_key=CONF_SOURCES,
        fields={
            # Any domain, because a value can be read from an attribute
            CONF_ENTITY: {"required": True, "selector": selector.EntitySelector()},
            CONF_ATTRIBUTE: {"selector": selector.TextSelector()},
            CONF_WEIGHT_ENTITY: {
                "selector": selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=_NUMERIC_DOMAINS)
                )
            },
            CONF_WEIGHT: {"selector": _number(min=0, step="any")},
            CONF_ENABLED_ENTITY: {
                "selector": selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=_ON_OFF_DOMAINS)
                )
            },
            CONF_ENABLED_INVERT: {"selector": selector.BooleanSelector()},
        },
    )
)

OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SOURCES): _SOURCES_SELECTOR,
        vol.Required(CONF_ROUND_DIGITS, default=DEFAULT_ROUND_DIGITS): _number(
            min=0, max=6
        ),
        vol.Optional(CONF_EMPTY_VALUE): _number(step="any"),
        vol.Optional(CONF_UNIT_OF_MEASUREMENT): selector.TextSelector(),
    }
)

CONFIG_SCHEMA = vol.Schema(
    {vol.Required(CONF_NAME): selector.TextSelector()}
).extend(OPTIONS_SCHEMA.schema)


async def _validate(
    handler: SchemaCommonFlowHandler, user_input: dict[str, Any]
) -> dict[str, Any]:
    """Check what the selectors cannot, and drop fields left blank."""
    sources = [
        {key: value for key, value in source.items() if value not in (None, "")}
        for source in user_input[CONF_SOURCES]
    ]
    if not sources:
        raise SchemaFlowError("no_sources")
    if any(CONF_ENTITY not in source for source in sources):
        raise SchemaFlowError("missing_entity")

    parent = handler.parent_handler
    if isinstance(parent, SchemaOptionsFlowHandler):
        own_ids = {
            entity.entity_id
            for entity in er.async_entries_for_config_entry(
                er.async_get(parent.hass), parent.config_entry.entry_id
            )
        }
        if any(
            source.get(field) in own_ids
            for source in sources
            for field in ENTITY_FIELDS
        ):
            raise SchemaFlowError("self_reference")

    return {**user_input, CONF_SOURCES: sources}


class WeightedAverageConfigFlow(SchemaConfigFlowHandler, domain=DOMAIN):
    """Handle a config or options flow for Weighted Average."""

    config_flow = {"user": SchemaFlowFormStep(CONFIG_SCHEMA, _validate)}
    options_flow = {"init": SchemaFlowFormStep(OPTIONS_SCHEMA, _validate)}
    options_flow_reloads = True

    def async_config_entry_title(self, options: Mapping[str, Any]) -> str:
        """Return config entry title."""
        return cast(str, options[CONF_NAME])

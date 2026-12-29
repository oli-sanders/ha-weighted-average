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
    SchemaFlowMenuStep,
    SchemaOptionsFlowHandler,
)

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
    DEFAULT_ROUND_DIGITS,
    DIRECTION_BOTH,
    DIRECTIONS,
    DOMAIN,
    ENTITY_FIELDS,
    KIND_AVERAGE,
    KIND_ERROR,
    METHODS,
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
            CONF_FALLBACK_ENTITY: {"selector": selector.EntitySelector()},
            CONF_TARGET_ENTITY: {"selector": selector.EntitySelector()},
            CONF_TARGET_ATTRIBUTE: {"selector": selector.TextSelector()},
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

_COMMON_OPTIONS = {
    vol.Required(CONF_ROUND_DIGITS, default=DEFAULT_ROUND_DIGITS): _number(
        min=0, max=6
    ),
    vol.Optional(CONF_EMPTY_VALUE): _number(step="any"),
    vol.Optional(CONF_UNIT_OF_MEASUREMENT): selector.TextSelector(),
}

_AVERAGE_OPTIONS = {vol.Required(CONF_SOURCES): _SOURCES_SELECTOR, **_COMMON_OPTIONS}

_ERROR_OPTIONS = {
    vol.Required(CONF_SOURCES): _SOURCES_SELECTOR,
    vol.Required(CONF_METHODS, default=["rms"]): selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=list(METHODS),
            multiple=True,
            mode=selector.SelectSelectorMode.LIST,
            translation_key=CONF_METHODS,
        )
    ),
    vol.Required(CONF_DIRECTION, default=DIRECTION_BOTH): selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=DIRECTIONS,
            mode=selector.SelectSelectorMode.LIST,
            translation_key=CONF_DIRECTION,
        )
    ),
    **_COMMON_OPTIONS,
}

_NAME = {vol.Required(CONF_NAME): selector.TextSelector()}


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
    if CONF_METHODS in user_input and not user_input[CONF_METHODS]:
        raise SchemaFlowError("no_methods")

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


async def _validate_new_average(
    handler: SchemaCommonFlowHandler, user_input: dict[str, Any]
) -> dict[str, Any]:
    return {**await _validate(handler, user_input), CONF_KIND: KIND_AVERAGE}


async def _validate_new_error(
    handler: SchemaCommonFlowHandler, user_input: dict[str, Any]
) -> dict[str, Any]:
    return {**await _validate(handler, user_input), CONF_KIND: KIND_ERROR}


async def _options_step(options: dict[str, Any]) -> str:
    """Return the options form that suits the kind of helper."""
    return options.get(CONF_KIND, KIND_AVERAGE)


class WeightedAverageConfigFlow(SchemaConfigFlowHandler, domain=DOMAIN):
    """Handle a config or options flow for Weighted Average."""

    config_flow = {
        "user": SchemaFlowMenuStep([KIND_AVERAGE, KIND_ERROR]),
        KIND_AVERAGE: SchemaFlowFormStep(
            vol.Schema({**_NAME, **_AVERAGE_OPTIONS}), _validate_new_average
        ),
        KIND_ERROR: SchemaFlowFormStep(
            vol.Schema({**_NAME, **_ERROR_OPTIONS}), _validate_new_error
        ),
    }
    options_flow = {
        "init": SchemaFlowFormStep(next_step=_options_step),
        KIND_AVERAGE: SchemaFlowFormStep(vol.Schema(_AVERAGE_OPTIONS), _validate),
        KIND_ERROR: SchemaFlowFormStep(vol.Schema(_ERROR_OPTIONS), _validate),
    }
    options_flow_reloads = True

    def async_config_entry_title(self, options: Mapping[str, Any]) -> str:
        """Return config entry title."""
        return cast(str, options[CONF_NAME])

"""Constants for the Weighted Average integration."""

DOMAIN = "weighted_average"

CONF_SOURCES = "sources"
CONF_ROUND_DIGITS = "round_digits"
CONF_EMPTY_VALUE = "empty_value"

# Fields of one source
CONF_ENTITY = "entity"
CONF_ATTRIBUTE = "attribute"
CONF_WEIGHT = "weight"
CONF_WEIGHT_ENTITY = "weight_entity"
CONF_ENABLED_ENTITY = "enabled_entity"
CONF_ENABLED_INVERT = "enabled_invert"

# Source fields that hold an entity ID
ENTITY_FIELDS = (CONF_ENTITY, CONF_WEIGHT_ENTITY, CONF_ENABLED_ENTITY)

DEFAULT_WEIGHT = 1.0
DEFAULT_ROUND_DIGITS = 2

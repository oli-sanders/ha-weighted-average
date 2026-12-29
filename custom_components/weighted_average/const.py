"""Constants for the Weighted Average integration."""

DOMAIN = "weighted_average"

# Which kind of helper an entry is. Entries made before 1.1.0 have none,
# and are averages.
CONF_KIND = "kind"
KIND_AVERAGE = "average"
KIND_ERROR = "error"

CONF_SOURCES = "sources"
CONF_METHODS = "methods"
CONF_DIRECTION = "direction"
CONF_ROUND_DIGITS = "round_digits"
CONF_EMPTY_VALUE = "empty_value"

# Fields of one source
CONF_ENTITY = "entity"
CONF_ATTRIBUTE = "attribute"
CONF_FALLBACK_ENTITY = "fallback_entity"
CONF_TARGET_ENTITY = "target_entity"
CONF_TARGET_ATTRIBUTE = "target_attribute"
CONF_WEIGHT = "weight"
CONF_WEIGHT_ENTITY = "weight_entity"
CONF_ENABLED_ENTITY = "enabled_entity"
CONF_ENABLED_INVERT = "enabled_invert"

# Source fields that hold an entity ID
ENTITY_FIELDS = (
    CONF_ENTITY,
    CONF_FALLBACK_ENTITY,
    CONF_TARGET_ENTITY,
    CONF_WEIGHT_ENTITY,
    CONF_ENABLED_ENTITY,
)

# Entities whose state is a mode, so their temperatures are in attributes
THERMOSTAT_DOMAINS = ("climate", "water_heater")
THERMOSTAT_TEMPERATURES = (
    "current_temperature",
    "temperature",
    "target_temp_high",
    "target_temp_low",
)

DEFAULT_WEIGHT = 1.0
DEFAULT_ROUND_DIGITS = 2

# Error score methods, in the order they are offered, with entity name suffixes
METHODS = {
    "rms": "RMS",
    "mean_absolute": "mean absolute",
    "mean_squared": "mean squared",
    "sum_absolute": "sum absolute",
    "sum_squared": "sum squared",
    "max_absolute": "largest",
}
SQUARED_METHODS = ("mean_squared", "sum_squared")

DIRECTION_BOTH = "both"
DIRECTION_POSITIVE = "positive"
DIRECTION_NEGATIVE = "negative"
DIRECTIONS = [DIRECTION_BOTH, DIRECTION_POSITIVE, DIRECTION_NEGATIVE]

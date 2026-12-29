# Weighted Average for Home Assistant

A helper that averages any set of entities, giving each one its own weight:

    average = sum(value × weight) / sum(weight)

A source that is excluded or unavailable leaves both sums, so it never drags the result towards zero.

## Install

Requires Home Assistant 2026.10 or later.

1. Copy `custom_components/weighted_average` into your `config/custom_components` folder.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Helpers → Create helper → Weighted Average**.

## Source options

| Field | What it does |
|---|---|
| Entity | The entity to average. |
| Attribute | Reads this attribute instead of the state, such as `current_temperature` on a thermostat. |
| Weight entity | Takes the weight from an entity, so automations can change it. Overrides the fixed weight. |
| Fixed weight | Used when there is no weight entity. Defaults to 1. |
| Include only when on | Leaves the source out while this entity is off **or unavailable**. |
| Invert | Includes the source only while that entity is off, for example a window contact. |

## Sensor options

| Field | What it does |
|---|---|
| Decimal places | Rounding of the result. |
| Value when nothing counts | Used when every source is excluded, unavailable or has zero weight. Left empty, the sensor becomes unavailable. |
| Unit of measurement | Left empty, the unit of the first source that has one. Other units of the same kind are converted, and incompatible ones are excluded. |

## Attributes

- `weighted_sum`, `total_weight`, `sources_counted`, `sources_total`
- `sources`: value, weight, percentage share and exclusion reason for each source (not recorded in history)

Exclusion reasons: `disabled`, `include_entity_unavailable`, `unavailable`, `not_numeric`, `unit_mismatch`, `weight_unavailable`, `negative_weight`.

## Tests

    pip install pytest-homeassistant-custom-component
    pytest

## Licence

[MIT](LICENSE)

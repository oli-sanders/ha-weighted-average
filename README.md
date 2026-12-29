# Weighted Average for Home Assistant

Two helpers that combine any set of entities, giving each one its own weight:

- **Weighted average**: `sum(value × weight) / sum(weight)`
- **Error scores**: how far a set of entities is from perfect, as RMS, sum of squares and others

A source that is excluded or unavailable is left out completely, so it never drags the result towards zero.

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

## Error scores

Each source should be an error, such as target minus actual, where 0 is perfect. Every score you select gets its own sensor.

| Score | Formula | Use |
|---|---|---|
| RMS | `sqrt(sum(weight × error²) / sum(weight))` | Typical error, with big ones counting for more. Same unit as the errors. |
| Mean absolute | `sum(weight × abs(error)) / sum(weight)` | Typical error, with all sizes counting equally. |
| Mean squared | `sum(weight × error²) / sum(weight)` | RMS before the square root. |
| Sum absolute | `sum(weight × abs(error))` | Total error. Grows with the weights. |
| Sum squared | `sum(weight × error²)` | Total squared error. Grows with the weights. |
| Largest | `max(abs(error))` | The worst source. Ignores weights, except that 0 leaves a source out. |

**Errors to count** can be limited to those above or below zero. Errors in the other direction count as 0 and keep their weight.

The sign is lost, so use a weighted average, not a score, to decide which way to correct something.

## Attributes

- `total_weight`, `sources_counted`, `sources_total`
- `weighted_sum` (weighted average), `method` and `direction` (error scores)
- `sources`: value, weight, percentage share of the result, and exclusion reason for each source (not recorded in history)

Exclusion reasons: `disabled`, `include_entity_unavailable`, `unavailable`, `not_numeric`, `unit_mismatch`, `weight_unavailable`, `negative_weight`.

## Tests

    pip install pytest-homeassistant-custom-component
    pytest

## Licence

[MIT](LICENSE)

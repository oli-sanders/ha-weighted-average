"""The Weighted Average integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_entity_registry_updated_event

from .const import CONF_SOURCES, ENTITY_FIELDS

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a weighted average from a config entry."""

    @callback
    def async_registry_updated(
        event: Event[er.EventEntityRegistryUpdatedData],
    ) -> None:
        """Follow a source, weight or include entity that was renamed."""
        data = event.data
        if data["action"] != "update" or "entity_id" not in data["changes"]:
            return
        old_id, new_id = data["old_entity_id"], data["entity_id"]
        sources = [
            {
                key: new_id if key in ENTITY_FIELDS and value == old_id else value
                for key, value in source.items()
            }
            for source in entry.options[CONF_SOURCES]
        ]
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_SOURCES: sources}
        )
        hass.config_entries.async_schedule_reload(entry.entry_id)

    entity_ids = {
        source[field]
        for source in entry.options[CONF_SOURCES]
        for field in ENTITY_FIELDS
        if source.get(field)
    }
    entry.async_on_unload(
        async_track_entity_registry_updated_event(
            hass, entity_ids, async_registry_updated
        )
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

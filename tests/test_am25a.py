"""Regression tests for the A-OK AM25A roller blind motor."""

from unittest.mock import AsyncMock, Mock

from bleak.backends.device import BLEDevice
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tuya_ble.const import DOMAIN
from custom_components.tuya_ble.cover import TuyaBLECover
from custom_components.tuya_ble.cover import get_mapping_by_device as get_cover_mapping
from custom_components.tuya_ble.devices import (
    TuyaBLECoordinator,
    get_device_info,
    get_device_readable_name,
    get_device_product_info,
)
from custom_components.tuya_ble.select import TuyaBLESelect
from custom_components.tuya_ble.select import (
    get_mapping_by_device as get_select_mapping,
)
from custom_components.tuya_ble.tuya_ble import (
    TuyaBLEDataPointType,
    TuyaBLEDevice,
    TuyaBLEDeviceCredentials,
)


@pytest.fixture
async def motor(request: pytest.FixtureRequest) -> TuyaBLEDevice:
    """Create a blind motor with simulated credentials and transport."""
    manager = Mock()
    manager.get_device_credentials = AsyncMock(
        return_value=TuyaBLEDeviceCredentials(
            uuid="1234567890abcdef",
            local_key="0123456789abcdef",
            device_id="test-device",
            category="cl",
            product_id=getattr(request, "param", "dmpnppa5"),
            device_name="Blind",
            product_model="AM25",
            product_name="BLE Motor",
            functions=[],
            status_range=[],
        )
    )
    device = TuyaBLEDevice(manager, BLEDevice("11:22:33:44:55:66", "Blind", {}))
    assert await device._update_device_info()
    device._send_datapoints = AsyncMock()
    return device


@pytest.mark.parametrize("motor", ["dmpnppa5", "v3fzfd2y", "mnet9kgf"], indirect=True)
async def test_cover_creates_enum_command_before_first_report(
    hass: HomeAssistant, motor: TuyaBLEDevice
) -> None:
    """Send enum movement commands and convert position in both directions."""
    (mapping,) = get_cover_mapping(motor)
    cover = TuyaBLECover(
        hass,
        TuyaBLECoordinator(hass, motor),
        motor,
        get_device_product_info(motor),
        mapping,
    )
    cover.async_write_ha_state = Mock()
    cover._validate_data_update_from_device_and_reconnect_if_needed = AsyncMock()

    for command, value in (
        (cover.async_open_cover, 0),
        (cover.async_close_cover, 2),
        (cover.async_stop_cover, 1),
    ):
        await command()
        await hass.async_block_till_done()
        motor._send_datapoints.assert_called_with([1])
        assert motor.datapoints[1].type == TuyaBLEDataPointType.DT_ENUM
        assert motor.datapoints[1].value == value

    motor.datapoints._update_from_device(3, 0, 0, TuyaBLEDataPointType.DT_VALUE, 27)
    cover._handle_coordinator_update()
    assert cover.current_cover_position == 73
    await cover.async_set_cover_position(position=65)
    await hass.async_block_till_done()
    motor._send_datapoints.assert_called_with([2])
    assert motor.datapoints[2].type == TuyaBLEDataPointType.DT_VALUE
    assert motor.datapoints[2].value == 35


@pytest.mark.parametrize(
    ("dp_id", "initial", "selected"),
    [(5, "forward", "back"), (103, "continuous", "micro_adjust")],
)
async def test_motor_config_enum(
    hass: HomeAssistant,
    motor: TuyaBLEDevice,
    dp_id: int,
    initial: str,
    selected: str,
) -> None:
    """Decode the initial setting and send the alternate enum value."""
    mapping = next(
        mapping for mapping in get_select_mapping(motor) if mapping.dp_id == dp_id
    )
    entity = TuyaBLESelect(
        hass,
        TuyaBLECoordinator(hass, motor),
        motor,
        get_device_product_info(motor),
        mapping,
    )
    motor.datapoints._update_from_device(dp_id, 0, 0, TuyaBLEDataPointType.DT_ENUM, 0)
    assert entity.current_option == initial
    entity.select_option(selected)
    await hass.async_block_till_done()
    motor._send_datapoints.assert_called_once_with([dp_id])
    assert motor.datapoints[dp_id].type == TuyaBLEDataPointType.DT_ENUM
    assert motor.datapoints[dp_id].value == 1
    assert entity.current_option == selected


async def test_sync_device_versions(hass: HomeAssistant, motor: TuyaBLEDevice) -> None:
    """Refresh registry metadata after a handshake and preserve known versions."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    identifiers = {(DOMAIN, motor.address)}
    device_info = get_device_info(motor)
    assert device_info["model"] == "AM25A (dmpnppa5)"
    assert device_info["manufacturer"] == "A-OK"
    assert "sw_version" not in device_info
    assert "hw_version" not in device_info
    registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers=identifiers,
        sw_version="8.0 (protocol 3.1)",
        hw_version="1.0",
    )
    coordinator = TuyaBLECoordinator(hass, motor)
    coordinator.async_update_device_info()
    assert (
        registry.async_get_device(identifiers=identifiers).sw_version
        == "8.0 (protocol 3.1)"
    )

    motor._device_version = "9.5"
    motor._protocol_version_str = "3.1"
    motor._hardware_version = "0.0"
    coordinator._async_handle_connect()
    entry = registry.async_get_device(identifiers=identifiers)
    assert entry.sw_version == "9.5 (protocol 3.1)"
    assert entry.hw_version == "0.0"
    coordinator.async_update_device_info()
    assert registry.async_get_device(identifiers=identifiers) is entry


@pytest.mark.parametrize("motor", ["mnet9kgf", "v3fzfd2y"], indirect=True)
async def test_blind_names(hass: HomeAssistant, motor: TuyaBLEDevice) -> None:
    """Keep the configured location on the device and its primary cover."""
    credentials = motor._device_info
    credentials.device_name = "Breakfast right"
    discovery = Mock(address=motor.address)
    manager = Mock(get_device_credentials=AsyncMock(return_value=credentials))
    assert await get_device_readable_name(discovery, manager) == "Breakfast right"
    info = get_device_info(motor)
    assert info["name"] == "Breakfast right"
    assert motor.product_id in info["model"]
    (mapping,) = get_cover_mapping(motor)
    cover = TuyaBLECover(
        hass,
        TuyaBLECoordinator(hass, motor),
        motor,
        get_device_product_info(motor),
        mapping,
    )
    cover.platform = Mock(component_translations={}, platform_translations={})
    assert cover.name is None
    assert cover.unique_id == "test-device-ble_blind_controller"

    credentials.device_name = None
    fallback = f"{get_device_product_info(motor).name} 445566"
    assert get_device_info(motor)["name"] == fallback
    assert await get_device_readable_name(discovery, manager) == fallback


@pytest.mark.parametrize("motor", ["mnet9kgf", "v3fzfd2y"], indirect=True)
async def test_blind_connection_state(hass: HomeAssistant, motor: TuyaBLEDevice):
    """Report live sessions, including idle release, reconnect and a dropped link."""
    from custom_components.tuya_ble.binary_sensor import async_setup_entry

    motor._keep_connection = False
    entry = MockConfigEntry(domain=DOMAIN)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = Mock(device=motor)
    entities = []
    await async_setup_entry(hass, entry, entities.extend)
    (sensor,) = entities
    sensor.hass = hass
    sensor.async_write_ha_state = Mock()
    await sensor.async_added_to_hass()
    assert sensor.available and not sensor.is_on
    assert not sensor.should_poll
    assert sensor.unique_id == "test-device-connection_state"

    def connect():
        motor._client = Mock(
            is_connected=True, stop_notify=AsyncMock(), disconnect=AsyncMock()
        )
        motor._expected_disconnect = False
        motor._is_paired = True
        motor._last_connected_at = 1.0
        motor._fire_connected_callbacks()
        assert sensor.is_on

    connect()
    client = motor._client
    await motor._execute_disconnect()
    assert motor.reachable and sensor.available and not sensor.is_on
    motor._disconnected(client)
    assert sensor.async_write_ha_state.call_count == 2

    connect()
    motor._disconnected(motor._client)
    assert motor.reachable and sensor.available and not sensor.is_on
    assert sensor.async_write_ha_state.call_count == 4
    await hass.async_block_till_done()
    sensor._call_on_remove_callbacks()
    assert not motor._connected_callbacks and not motor._disconnected_callbacks


@pytest.mark.parametrize("motor", ["mnet9kgf", "v3fzfd2y"], indirect=True)
async def test_blind_last_connected(hass: HomeAssistant, motor: TuyaBLEDevice):
    """Only successful connections advance the timestamp, including before setup."""
    from datetime import datetime, timezone
    from custom_components.tuya_ble.sensor import TuyaBLELastConnectedSensor

    previous = datetime(2025, 1, 1, tzinfo=timezone.utc)
    sensor = TuyaBLELastConnectedSensor(motor)
    sensor.hass = hass
    sensor.async_write_ha_state = Mock()
    sensor.async_get_last_sensor_data = AsyncMock(
        return_value=Mock(native_value=previous)
    )
    await sensor.async_added_to_hass()
    assert sensor.native_value == previous
    assert not sensor.should_poll
    assert not motor.reachable

    motor._fire_connected_callbacks()
    connected = sensor.native_value
    assert connected == motor.last_connected_utc
    assert connected > previous
    motor._parse_datapoints_v3(0, 0, bytes.fromhex("03 02 04 0000001b"), 0)
    motor._fire_disconnected_callbacks()
    assert sensor.available and sensor.native_value == connected
    sensor.async_write_ha_state.assert_called_once()
    sensor._call_on_remove_callbacks()
    assert not motor._connected_callbacks

    motor._fire_connected_callbacks()
    reloaded = TuyaBLELastConnectedSensor(motor)
    reloaded.hass = hass
    reloaded.async_get_last_sensor_data = AsyncMock(
        return_value=Mock(native_value=previous)
    )
    await reloaded.async_added_to_hass()
    assert reloaded.native_value == motor.last_connected_utc
    assert reloaded.native_value > connected
    reloaded._call_on_remove_callbacks()

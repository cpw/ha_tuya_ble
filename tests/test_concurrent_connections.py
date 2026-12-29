"""Connection attempts to separate devices can progress independently."""

import asyncio
from unittest.mock import MagicMock, patch

from bleak.backends.device import BLEDevice

from custom_components.tuya_ble.tuya_ble import tuya_ble


async def test_concurrent_connections():
    """A slow connection must not block a second device or duplicate itself."""
    devices = [
        tuya_ble.TuyaBLEDevice(
            MagicMock(), BLEDevice(f"00:11:22:33:44:{i:02d}", "Blind", {})
        )
        for i in range(2)
    ]
    started = asyncio.Event()
    both = asyncio.Event()
    attempts = []

    async def connect(client_class, device, *args, **kwargs):
        attempts.append(device.address)
        started.set()
        if devices[1].address in attempts:
            both.set()
        await asyncio.Event().wait()

    with patch.object(tuya_ble, "establish_connection", side_effect=connect):
        tasks = [asyncio.create_task(devices[0]._ensure_connected())]
        try:
            await asyncio.wait_for(started.wait(), 2)
            tasks.extend(asyncio.create_task(d._ensure_connected()) for d in devices)
            await asyncio.wait_for(both.wait(), 2)
            assert attempts == [d.address for d in devices]
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

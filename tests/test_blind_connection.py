"""Check connection defaults used by setup and the options form."""

import pytest

from custom_components.tuya_ble.config_flow import _settings_schema
from custom_components.tuya_ble.const import connection_settings


@pytest.mark.parametrize(
    ("product_id", "expected"),
    [("v3fzfd2y", (False, 90)), ("mnet9kgf", (False, 90)), ("dmpnppa5", (True, 30))],
)
def test_blind_connection_settings(product_id, expected):
    """Show the effective settings and honor independent overrides."""
    options = {"category": "cl", "product_id": product_id}
    assert connection_settings(options) == expected
    assert _settings_schema(options)({}) == {
        "keep_connection": expected[0],
        "idle_disconnect_delay": expected[1],
    }
    options["idle_disconnect_delay"] = 120
    assert connection_settings(options) == (expected[0], 120)
    options["keep_connection"] = not expected[0]
    assert connection_settings(options) == (not expected[0], 120)
    assert _settings_schema(options)({}) == {
        "keep_connection": not expected[0],
        "idle_disconnect_delay": 120,
    }

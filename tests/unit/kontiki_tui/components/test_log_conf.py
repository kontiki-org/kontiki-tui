from kontiki_tui.components.log import (
    configured_max_lines,
    configured_search_debounce_ms,
)
from kontiki_tui.config import BASE_CONF


def test_configured_search_debounce_ms_defaults():
    assert configured_search_debounce_ms(None) == 300
    assert configured_search_debounce_ms({}) == BASE_CONF["logs"]["search-debounce-ms"]
    assert configured_search_debounce_ms({"logs": {}}) == 300


def test_configured_search_debounce_ms_accepts_zero():
    assert configured_search_debounce_ms({"logs": {"search-debounce-ms": 0}}) == 0


def test_configured_search_debounce_ms_rejects_invalid():
    assert configured_search_debounce_ms({"logs": {"search-debounce-ms": -1}}) == 300
    assert configured_search_debounce_ms({"logs": {"search-debounce-ms": True}}) == 300
    assert configured_search_debounce_ms({"logs": {"search-debounce-ms": "300"}}) == 300


def test_configured_max_lines_defaults():
    assert configured_max_lines(None) == BASE_CONF["logs"]["max-lines"]
    assert configured_max_lines({"logs": {"max-lines": 500}}) == 500

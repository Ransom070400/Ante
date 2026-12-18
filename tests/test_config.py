"""Tests for configuration helpers."""

import pytest

from ante import config


@pytest.mark.parametrize(
    "raw_value, expected",
    [
        ("45", 45.0),
        ("", config.DEFAULT_APP_TIMEOUT_MINUTES),  # unset/blank falls back to the default
        ("soon", config.DEFAULT_APP_TIMEOUT_MINUTES),  # unparseable falls back to the default
        ("0", None),  # non-positive disables the watchdog
        ("-1", None),
    ],
)
def test_resolve_app_timeout_minutes(monkeypatch, raw_value, expected) -> None:
    """The env timeout parses to minutes, falls back to the default, or disables on non-positive."""
    monkeypatch.setenv(config.APP_TIMEOUT_MINUTES_ENV, raw_value)

    assert config.resolve_app_timeout_minutes() == expected


@pytest.mark.parametrize("raw_value, expected", [(None, True), ("true", True), ("off", False)])
def test_greet_people_is_on_unless_disabled(monkeypatch, raw_value, expected) -> None:
    """Only people who agreed to be enrolled can be recognised, so greeting them is the default."""
    if raw_value is None:
        monkeypatch.delenv(config.GREET_PEOPLE_ENV, raising=False)
    else:
        monkeypatch.setenv(config.GREET_PEOPLE_ENV, raw_value)

    assert config.greet_people_enabled() is expected

"""Locations for bundled, read-only resources and per-user writable files."""
from pathlib import Path

from platformdirs import user_config_path, user_data_path

APP_NAME = "GearworksIndustrialAge"
RESOURCE_ROOT = Path(__file__).resolve().parent


def resource_path(relative_path):
    return RESOURCE_ROOT / relative_path


def settings_path():
    return user_config_path(APP_NAME, appauthor=False) / "settings.json"


def saves_path():
    return user_data_path(APP_NAME, appauthor=False) / "saves"

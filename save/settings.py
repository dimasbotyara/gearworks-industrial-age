"""
save/settings.py — Менеджер настроек и ника. Хранит в отдельном файле от сохранений мира.
"""
import json
import logging
import os
from config import DEFAULT_KEYBINDS, DEFAULT_SETTINGS
from paths import settings_path
from pathlib import Path
import pygame

SETTINGS_FILE = settings_path()
logger = logging.getLogger("gearworks.settings")


def _merge_keybinds(saved) -> dict:
    """Слить сохранённые привязки с дефолтными (старые файлы без keybinds)."""
    merged = dict(DEFAULT_KEYBINDS)
    if isinstance(saved, dict):
        for action, scancode in saved.items():
            if action in merged and isinstance(scancode, int):
                merged[action] = scancode
    return merged


def detect_screen_resolution():
    """Определить нативное разрешение монитора."""
    try:
        # Временно инициализируем pygame если не инициализирован
        was_init = pygame.get_init()
        if not was_init:
            pygame.init()

        info = pygame.display.Info()
        w, h = info.current_w, info.current_h

        if not was_init:
            pygame.quit()

        return w, h
    except Exception:
        return 1920, 1080  # Fallback

class SettingsManager:
    """Загрузка и сохранение настроек игры и ника."""

    def __init__(self, filepath=SETTINGS_FILE):
        self.filepath = filepath

    def load(self) -> dict:
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError("settings root must be a JSON object")

                # Автоопределение разрешения если не задано
                if 'screen_width' not in data or 'screen_height' not in data:
                    w, h = detect_screen_resolution()
                    data['screen_width'] = w
                    data['screen_height'] = h
                    data['fullscreen'] = True  # По умолчанию на весь экран

                for key, value in DEFAULT_SETTINGS.items():
                    if key not in data:
                        data[key] = value
                data['keybinds'] = _merge_keybinds(data.get('keybinds'))
                logger.info("Loaded settings from '%s'.", self.filepath)
                return data
            except (ValueError, IOError) as e:
                logger.warning(
                    "Could not load settings from '%s' (%s); using defaults.",
                    self.filepath, e,
                )
                data = dict(DEFAULT_SETTINGS)
                w, h = detect_screen_resolution()
                data['screen_width'] = w
                data['screen_height'] = h
                data['fullscreen'] = True
                data['keybinds'] = dict(DEFAULT_KEYBINDS)
                return data

        # Первый запуск — определяем разрешение
        logger.info("No settings file found at '%s'; creating default settings.", self.filepath)
        data = dict(DEFAULT_SETTINGS)
        w, h = detect_screen_resolution()
        data['screen_width'] = w
        data['screen_height'] = h
        data['fullscreen'] = True
        data['keybinds'] = dict(DEFAULT_KEYBINDS)
        self.save(data)  # Сохраняем сразу
        return data

    def save(self, settings: dict):
        """Сохранить настройки в файл."""
        try:
            Path(self.filepath).parent.mkdir(parents=True, exist_ok=True)
            with open(self.filepath, 'w', encoding='utf-8') as f:
                json.dump(settings, f, indent=2, ensure_ascii=False)
        except IOError as e:
            logger.error("Could not save settings to '%s': %s", self.filepath, e)

    def reset(self):
        """Сбросить настройки на дефолтные."""
        data = dict(DEFAULT_SETTINGS)
        data['keybinds'] = dict(DEFAULT_KEYBINDS)
        self.save(data)
        return data
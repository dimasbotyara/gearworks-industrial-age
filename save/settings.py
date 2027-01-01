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
            if action in merged and isinstance(scancode, int) \
                    and not isinstance(scancode, bool):
                merged[action] = scancode
    return merged


def _positive_int(value, fallback):
    """Положительное целое или ``fallback`` — для размеров экрана и FPS."""
    if isinstance(value, bool):
        return fallback
    if isinstance(value, int):
        return value if value > 0 else fallback
    if isinstance(value, float) and value.is_integer() and value > 0:
        return int(value)
    if isinstance(value, str):
        try:
            number = int(value.strip(), 10)
        except ValueError:
            return fallback
        return number if number > 0 else fallback
    return fallback


def _sanitize_loaded_settings(data: dict) -> dict:
    """Привести числовые настройки к допустимым значениям.

    Файл настроек правится руками и может содержать ``"wide"`` вместо
    ширины экрана или строку вместо FPS: раньше такие значения доходили
    до ``set_mode``/``calculate_ui_scale``/экрана настроек и роняли старт.
    """
    detected = None

    def _detected():
        nonlocal detected
        if detected is None:
            detected = detect_screen_resolution()
        return detected

    width = _positive_int(data.get('screen_width'), None)
    height = _positive_int(data.get('screen_height'), None)
    if width is None or height is None:
        native_w, native_h = _detected()
        if width is None:
            width = _positive_int(native_w, 1920)
        if height is None:
            height = _positive_int(native_h, 1080)
        # Как и раньше: без явных размеров стартуем в полноэкранном режиме.
        data['fullscreen'] = True
    data['screen_width'] = width
    data['screen_height'] = height
    data['target_fps'] = min(
        1000, _positive_int(data.get('target_fps'), 60))
    return data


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

                for key, value in DEFAULT_SETTINGS.items():
                    if key not in data:
                        data[key] = value
                # Автоопределение/ремонт разрешения, FPS и прочих чисел:
                # битые значения из файла не должны доходить до старта.
                _sanitize_loaded_settings(data)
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
                data['screen_width'] = _positive_int(w, 1920)
                data['screen_height'] = _positive_int(h, 1080)
                data['fullscreen'] = True
                data['keybinds'] = dict(DEFAULT_KEYBINDS)
                return data

        # Первый запуск — определяем разрешение
        logger.info("No settings file found at '%s'; creating default settings.", self.filepath)
        data = dict(DEFAULT_SETTINGS)
        w, h = detect_screen_resolution()
        data['screen_width'] = _positive_int(w, 1920)
        data['screen_height'] = _positive_int(h, 1080)
        data['fullscreen'] = True
        data['keybinds'] = dict(DEFAULT_KEYBINDS)
        self.save(data)  # Сохраняем сразу
        return data

    def save(self, settings: dict):
        """Сохранить настройки в файл.

        Пишем во временный файл и подменяем целиком (как сейвы мира):
        сбой/выключение посреди записи не должен оставлять битый JSON,
        из-за которого при старте теряются ник и привязки клавиш.
        """
        temp_path = f"{self.filepath}.tmp"
        try:
            Path(self.filepath).parent.mkdir(parents=True, exist_ok=True)
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(settings, f, indent=2, ensure_ascii=False)
            os.replace(temp_path, self.filepath)
        except (IOError, OSError, TypeError, ValueError) as e:
            logger.error("Could not save settings to '%s': %s", self.filepath, e)
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except OSError:
                pass

    def reset(self):
        """Сбросить настройки на дефолтные."""
        data = dict(DEFAULT_SETTINGS)
        data['keybinds'] = dict(DEFAULT_KEYBINDS)
        self.save(data)
        return data
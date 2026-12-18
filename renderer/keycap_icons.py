"""
renderer/keycap_icons.py — Отрисовка клавиш из ассетов Kenney Input Prompts.

Используется в настройках (вкладка «Управление») для показа текущих
привязок клавиш. В репозитории оставлен только набор
«Keyboard & Mouse», остальные контроллеры удалены.
"""
from functools import lru_cache

import pygame

from paths import resource_path

KEYCAP_DIR = "assets/icons/kenney_input-prompts_1.5/Keyboard & Mouse/Default"

# Скан-код -> имя файла Kenney (без расширения).
# Цифры и буквы совпадают с физической раскладкой QWERTY, что логично:
# привязки хранятся по скан-кодам (позиция клавиши), а не по символу.
_SCANCODE_FILES = {}


def _init_scancode_files():
    if _SCANCODE_FILES:
        return
    m = _SCANCODE_FILES
    for letter in "abcdefghijklmnopqrstuvwxyz":
        m[getattr(pygame, f"KSCAN_{letter.upper()}")] = f"keyboard_{letter}"
    for digit in "0123456789":
        m[getattr(pygame, f"KSCAN_{digit}")] = f"keyboard_{digit}"
    m.update({
        pygame.KSCAN_SPACE: "keyboard_space",
        pygame.KSCAN_ESCAPE: "keyboard_escape",
        pygame.KSCAN_RETURN: "keyboard_return",
        pygame.KSCAN_KP_ENTER: "keyboard_numpad_enter",
        pygame.KSCAN_TAB: "keyboard_tab",
        pygame.KSCAN_BACKSPACE: "keyboard_backspace",
        pygame.KSCAN_CAPSLOCK: "keyboard_capslock",
        pygame.KSCAN_LSHIFT: "keyboard_shift",
        pygame.KSCAN_RSHIFT: "keyboard_shift",
        pygame.KSCAN_LCTRL: "keyboard_ctrl",
        pygame.KSCAN_RCTRL: "keyboard_ctrl",
        pygame.KSCAN_LALT: "keyboard_alt",
        pygame.KSCAN_RALT: "keyboard_alt",
        pygame.KSCAN_LGUI: "keyboard_win",
        pygame.KSCAN_RGUI: "keyboard_win",
        pygame.KSCAN_GRAVE: "keyboard_tilde",
        pygame.KSCAN_MINUS: "keyboard_minus",
        pygame.KSCAN_EQUALS: "keyboard_plus",
        pygame.KSCAN_LEFTBRACKET: "keyboard_bracket_open",
        pygame.KSCAN_RIGHTBRACKET: "keyboard_bracket_close",
        pygame.KSCAN_SEMICOLON: "keyboard_semicolon",
        pygame.KSCAN_APOSTROPHE: "keyboard_quote",
        pygame.KSCAN_COMMA: "keyboard_comma",
        pygame.KSCAN_PERIOD: "keyboard_period",
        pygame.KSCAN_SLASH: "keyboard_slash_forward",
        pygame.KSCAN_BACKSLASH: "keyboard_slash_back",
        pygame.KSCAN_INSERT: "keyboard_insert",
        pygame.KSCAN_DELETE: "keyboard_delete",
        pygame.KSCAN_HOME: "keyboard_home",
        pygame.KSCAN_END: "keyboard_end",
        pygame.KSCAN_PAGEUP: "keyboard_page_up",
        pygame.KSCAN_PAGEDOWN: "keyboard_page_down",
        pygame.KSCAN_UP: "keyboard_arrow_up",
        pygame.KSCAN_DOWN: "keyboard_arrow_down",
        pygame.KSCAN_LEFT: "keyboard_arrow_left",
        pygame.KSCAN_RIGHT: "keyboard_arrow_right",
        pygame.KSCAN_PRINTSCREEN: "keyboard_printscreen",
        pygame.KSCAN_PAUSE: "keyboard_pause",
        pygame.KSCAN_NUMLOCKCLEAR: "keyboard_numlock",
        pygame.KSCAN_SCROLLLOCK: "keyboard_scroll_lock",
    })
    for i in range(1, 13):
        m[getattr(pygame, f"KSCAN_F{i}")] = f"keyboard_f{i}"


def scancode_icon_name(scancode) -> str | None:
    """Имя файла Kenney для скан-кода (None — рисуем текстом)."""
    _init_scancode_files()
    return _SCANCODE_FILES.get(scancode)


@lru_cache(maxsize=256)
def get_keycap(scancode: int, height: int = 24) -> pygame.Surface | None:
    """Поверхность клавиши Kenney для скан-кода (или None)."""
    name = scancode_icon_name(scancode)
    if not name:
        return None
    path = resource_path(f"{KEYCAP_DIR}/{name}.png")
    try:
        image = pygame.image.load(str(path))
    except (pygame.error, FileNotFoundError):
        return None
    # Исходники 64x64; масштабируем по высоте с сохранением пропорций.
    w, h = image.get_size()
    if h != height:
        width = max(1, int(w * height / h))
        image = pygame.transform.smoothscale(image, (width, height))
    return image


def scancode_display_name(scancode: int) -> str:
    """Человекочитаемое имя клавиши (фолбэк, если картинки нет)."""
    if not scancode:
        return "—"
    # pygame.key.name принимает K_-константы, а не скан-коды, поэтому
    # имя выводим из имени файла кейкапа (keyboard_k -> «K»).
    file_name = scancode_icon_name(scancode)
    if file_name and file_name.startswith("keyboard_"):
        raw = file_name[len("keyboard_"):]
        arrows = {"arrow_up": "↑", "arrow_down": "↓",
                  "arrow_left": "←", "arrow_right": "→"}
        if raw in arrows:
            return arrows[raw]
        if raw == "tilde":
            return "~"
        if raw in ("return", "numpad_enter"):
            return "ENTER"
        if raw == "space":
            return "SPACE"
        if raw == "escape":
            return "ESC"
        return raw.upper()
    return f"0x{scancode:02X}"

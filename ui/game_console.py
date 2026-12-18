"""
ui/game_console.py — Внутриигровая консоль-оверлей (в стиле Quake).

Выпадающая панель поверх игры: лог, строка ввода, история команд,
автодополнение по Tab, прокрутка колесом/PageUp/PageDown.

Открывается/закрывается клавишей «~» (ё) или F10. Язык лога всегда
совпадает с языком игры (см. core.translations).
"""
import time

import pygame

from config import Colors
from core.command_registry import get_registry
from core.translations import t
from utils import draw_text, create_font, scale_ui


# Цвета строк по типу сообщения
LOG_COLORS = {
    "info": Colors.UI_TEXT,
    "success": (142, 192, 124),      # gruvbox green
    "warn": Colors.YELLOW_WARN,
    "error": Colors.RED_WARN,
    "echo": Colors.UI_HIGHLIGHT,
}


class GameConsole:
    """Оверлей консоли поверх игрового мира."""

    MAX_LOG = 400

    def __init__(self, game):
        self.game = game
        self.visible = False
        self.log_lines = []       # [(text, kind, timestamp)]
        self.history = []         # выполненные команды
        self.history_index = None
        self.scroll = 0           # 0 = прижато к низу (последние строки)
        self.registry = get_registry()
        self._caret_timer = 0.0
        self.refresh_fonts()

    # ============================================================
    # Шрифты
    # ============================================================
    def refresh_fonts(self):
        self.font = create_font(14)
        self.font_small = create_font(12)

    # ============================================================
    # Лог
    # ============================================================
    def log(self, text: str, kind: str = "info"):
        """Добавить строку (поддержка многострочного текста)."""
        now = time.time()
        for line in str(text).split("\n"):
            self.log_lines.append((line, kind, now))
        if len(self.log_lines) > self.MAX_LOG:
            del self.log_lines[:-self.MAX_LOG]

    def log_t(self, key: str, kind: str = "info", **fmt):
        """Добавить строку по ключу перевода (язык = язык игры)."""
        text = t(key)
        if fmt:
            try:
                text = text.format(**fmt)
            except (KeyError, IndexError):
                pass
        self.log(text, kind)

    # ============================================================
    # Открытие / закрытие
    # ============================================================
    def open(self):
        if self.visible:
            return
        self.visible = True
        self.scroll = 0
        self.history_index = None
        # Движение не должно «протекать» в игру при открытии консоли.
        for key in self.game.input.keys:
            self.game.input.keys[key] = False
        self.game.input.start_text_input("", None)
        self.game.input.text_buffer = ""
        if not self.log_lines:
            self.log_t("console_welcome", "echo")

    def close(self):
        if not self.visible:
            return
        self.visible = False
        if self.game.input.text_input_active:
            self.game.input.stop_text_input()
        else:
            self.game.input.text_buffer = ""

    def toggle(self):
        if self.visible:
            self.close()
        else:
            self.open()

    # ============================================================
    # Ввод (вызывается из Game.handle_events каждый кадр)
    # ============================================================
    def handle_input(self):
        inp = self.game.input

        if inp.is_action('console_toggle'):
            self.close()
            return

        if inp.is_action('text_submit'):
            line = inp.get_action('text_submit') or ""
            inp.text_buffer = ""
            inp.start_text_input("", None)
            self.log("> " + line, "echo")
            self.registry.execute(self, self.game, line)
            self.scroll = 0
            return

        if not inp.text_input_active:
            # ESC в текстовом режиме снял ввод — закрываем консоль.
            self.close()
            return

        if inp.is_action('text_tab'):
            self._autocomplete()
        if inp.is_action('text_up'):
            self._history_prev()
        if inp.is_action('text_down'):
            self._history_next()
        if inp.is_action('text_pageup'):
            self.scroll += 5
        if inp.is_action('text_pagedown'):
            self.scroll = max(0, self.scroll - 5)

        # Колесо мыши листает лог, а не камеру.
        # Колесо вверх — к старым сообщениям (как PageUp), вниз — к новым.
        wheel = getattr(inp, 'mouse_wheel', 0)
        if wheel:
            self.scroll = max(0, self.scroll + wheel * 3)

        max_scroll = max(0, len(self.log_lines) - self._visible_rows())
        self.scroll = min(self.scroll, max_scroll)

    # ============================================================
    # История и автодополнение
    # ============================================================
    def _history_prev(self):
        if not self.history:
            return
        if self.history_index is None:
            self.history_index = len(self.history) - 1
        elif self.history_index > 0:
            self.history_index -= 1
        self.game.input.text_buffer = self.history[self.history_index]

    def _history_next(self):
        if self.history_index is None:
            return
        self.history_index += 1
        if self.history_index >= len(self.history):
            self.history_index = None
            self.game.input.text_buffer = ""
        else:
            self.game.input.text_buffer = self.history[self.history_index]

    def _autocomplete(self):
        buffer = self.game.input.text_buffer
        parts = buffer.split(None, 1)
        if not parts:
            return
        prefix = parts[0].lower()
        candidates = self.registry.autocomplete_candidates(prefix)
        if not candidates:
            return
        if len(candidates) == 1:
            rest = parts[1] if len(parts) > 1 else ""
            self.game.input.text_buffer = candidates[0] + " " + rest
            return
        # Общий префикс + список кандидатов в лог.
        common = candidates[0]
        for name in candidates[1:]:
            while not name.startswith(common):
                common = common[:-1]
        if len(common) > len(prefix):
            rest = parts[1] if len(parts) > 1 else ""
            self.game.input.text_buffer = common + (" " + rest if rest else "")
        self.log(", ".join(candidates), "info")

    # ============================================================
    # Рендер
    # ============================================================
    def _visible_rows(self) -> int:
        sw, sh = self.game.screen.get_size()
        panel_h = self._panel_height(sh)
        return max(1, int((panel_h - scale_ui(64)) //
                          max(1, scale_ui(18))))

    def _panel_height(self, sh: int) -> int:
        return max(scale_ui(180), int(sh * 0.45))

    def render(self, surface: pygame.Surface):
        if not self.visible:
            return
        sw, sh = surface.get_size()
        panel_h = self._panel_height(sh)

        # Панель
        panel = pygame.Surface((sw, panel_h), pygame.SRCALPHA)
        panel.fill((12, 12, 14, 218))
        surface.blit(panel, (0, 0))
        pygame.draw.line(surface, Colors.UI_HIGHLIGHT,
                         (0, panel_h - 1), (sw, panel_h - 1), 2)

        rows = self._visible_rows()
        line_h = scale_ui(18)
        log_top = scale_ui(10)
        input_y = panel_h - scale_ui(38)

        # Лог (с прокруткой)
        end = len(self.log_lines) - self.scroll
        start = max(0, end - rows)
        y = log_top
        for text, kind, _ts in self.log_lines[start:end]:
            color = LOG_COLORS.get(kind, Colors.UI_TEXT)
            draw_text(surface, text, scale_ui(12), y, self.font, color)
            y += line_h

        # Строка ввода
        input_rect = pygame.Rect(0, input_y - scale_ui(6),
                                 sw, scale_ui(34))
        pygame.draw.rect(surface, (0, 0, 0, 120), input_rect)

        self._caret_timer += 1.0 / 60.0
        caret = "_" if int(self._caret_timer * 2) % 2 == 0 else " "
        buffer = self.game.input.text_buffer
        draw_text(surface, "> " + buffer + caret,
                  scale_ui(12), input_y, self.font, Colors.UI_HIGHLIGHT)

        # Подсказка
        hint = t("console_hint_toggle")
        draw_text(surface, hint, sw - scale_ui(12), input_y,
                  self.font_small, Colors.UI_TEXT_DIM, anchor="topright")

        # Индикатор читов в строке ввода
        if self.game.cheats_enabled:
            draw_text(surface, t("cheats_indicator"),
                      scale_ui(12), input_y + scale_ui(18),
                      self.font_small, Colors.YELLOW_WARN)

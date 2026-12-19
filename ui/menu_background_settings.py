"""
ui/menu_background_settings.py — выбор фонов главного меню.

Открывается из настроек (Графика → «Фоны меню») как оверлей поверх
экрана настроек: живое превью всех сцен, переключатель «рандом / один
фон», галочки сцен для рандома и интервал смены фона.
"""
import pygame

import config as config_module
from config import Colors
from core.translations import t
from renderer.lucide_icons import get_lucide_icon
from ui.menu_backgrounds import (
    BACKGROUND_COUNT,
    BACKGROUND_NAMES,
    draw_background,
    read_background_options,
    step_interval,
)
from utils import create_font, draw_text, scale_ui

# Сетка превью: из этих вариантов числа колонок выбирается самый крупный.
GRID_COLUMN_CHOICES = (4, 5, 6, 7, 8)
# Сколько превью обновляется за кадр (анимация без просадки FPS).
THUMBS_PER_FRAME = 2


def scene_label(index) -> str:
    """Название сцены для интерфейса (ключ перевода или номер)."""
    key = BACKGROUND_NAMES[index % BACKGROUND_COUNT] \
        if BACKGROUND_NAMES else ""
    return t(key) if key else f"#{index + 1}"


class MenuBackgroundScreen:
    """Оверлей выбора фонов; живёт внутри экрана настроек."""

    def __init__(self, game, owner=None):
        self.game = game
        self.owner = owner          # SettingsScreen — чтобы шли автосейвы
        self.active = False
        self._sw, self._sh = 1280, 720
        self._layout_key = None
        self._anim = 0.0
        self._thumbs = {}
        self._thumb_cursor = 0
        self._rects = {}
        self._panel = pygame.Rect(0, 0, 0, 0)
        self._tile_size = (0, 0)
        self._shade = None
        self._shade_size = (0, 0)
        self._dim = None            # затемнение невыбранных превью
        self._dim_size = (0, 0)
        self._strip = None          # плашка с подписью сцены
        self._strip_key = None
        self._label_cache = {}      # обрезанные подписи под ширину плитки
        self.refresh_fonts()

    # ================================================================
    # ШРИФТЫ, НАСТРОЙКИ ПО УМОЛЧАНИЮ
    # ================================================================
    def refresh_fonts(self):
        self.font_title = create_font(26, bold=True)
        self.font_big = create_font(19, bold=True)
        self.font_medium = create_font(15)
        self.font_small = create_font(13)
        self.font_tiny = create_font(11)

    @property
    def _settings(self):
        return self.game.settings

    def options(self):
        """Текущие настройки фонов в нормализованном виде."""
        return read_background_options(self._settings)

    def _set(self, key, value):
        """Записать настройку (через экран настроек — с автосейвом)."""
        owner = self.owner
        if owner is not None and hasattr(owner, "_set"):
            return owner._set(key, value)
        if self._settings.get(key) == value:
            return False
        self._settings[key] = value
        return True

    # ---- Действия интерфейса ----
    def set_mode(self, mode):
        if mode not in ("random", "single"):
            return
        self._set("menu_bg_mode", mode)

    def toggle_scene(self, index):
        """Включить/выключить сцену в рандоме (галочка)."""
        options = self.options()
        scenes = set(options.scenes)
        if index in scenes:
            scenes.discard(index)
        else:
            scenes.add(index)
        # Список всегда кладём целиком: None («все по умолчанию») больше нет.
        self._set("menu_bg_scenes", sorted(scenes))

    def select_scene(self, index):
        """Выбрать единственную сцену и переключиться в режим «один фон»."""
        self._set("menu_bg_scene", int(index) % BACKGROUND_COUNT)
        self._set("menu_bg_mode", "single")

    def select_all(self):
        self._set("menu_bg_scenes", list(range(BACKGROUND_COUNT)))

    def select_none(self):
        # Пустой список — не «по умолчанию», а именно «чёрный фон».
        self._set("menu_bg_scenes", [])

    def change_interval(self, direction):
        options = self.options()
        self._set("menu_bg_interval",
                  step_interval(options.interval, direction))

    # ================================================================
    # РАСКЛАДКА
    # ================================================================
    def _screen_size(self):
        surface = getattr(self.game, "screen", None)
        if surface is not None:
            try:
                return surface.get_size()
            except Exception:
                pass
        display = pygame.display.get_surface()
        if display is not None:
            return display.get_size()
        return 1280, 720

    def _ensure_layout(self):
        sw, sh = self._screen_size()
        key = (sw, sh, round(config_module.UI_SCALE, 3))
        if key == self._layout_key:
            return
        if self._layout_key is not None and self._layout_key[:2] != key[:2]:
            self._thumbs.clear()
        self._layout_key = key
        self._sw, self._sh = sw, sh
        self.refresh_fonts()
        self._layout()

    def _layout(self):
        sw, sh = self._sw, self._sh
        pad = scale_ui(22)

        panel_w = min(scale_ui(1180), sw - scale_ui(60))
        panel_h = min(scale_ui(640), sh - scale_ui(60))
        panel = pygame.Rect(0, 0, max(scale_ui(560), panel_w),
                            max(scale_ui(420), panel_h))
        panel.center = (sw // 2, sh // 2)
        self._panel = panel
        self._pad = pad

        x = panel.x + pad
        right = panel.right - pad

        # Заголовок и крестик закрытия
        self._title_pos = (x, panel.y + pad)
        close_size = scale_ui(32)
        self._rects["close"] = pygame.Rect(
            right - close_size, panel.y + pad - scale_ui(2),
            close_size, close_size)

        # Строка режимов и интервала
        row_y = panel.y + pad + scale_ui(76)
        pill_h = scale_ui(34)
        pill_w = scale_ui(132)
        modes = []
        mx = x
        for mode, label_key in (("random", "menu_bg_mode_random"),
                                ("single", "menu_bg_mode_single")):
            modes.append((mode, pygame.Rect(mx, row_y, pill_w, pill_h)))
            mx += pill_w + scale_ui(8)
        self._rects["modes"] = modes
        self._rects["modes_row"] = pygame.Rect(x, row_y, mx - x, pill_h)

        step_h = scale_ui(32)
        step_w = scale_ui(34)
        value_w = scale_ui(84)
        plus = pygame.Rect(right - step_w, row_y, step_w, step_h)
        value = pygame.Rect(plus.x - value_w - scale_ui(6), row_y,
                            value_w, step_h)
        minus = pygame.Rect(value.x - step_w - scale_ui(6), row_y,
                            step_w, step_h)
        self._rects["interval_minus"] = minus
        self._rects["interval_value"] = value
        self._rects["interval_plus"] = plus
        self._interval_label_right = minus.x - scale_ui(10)

        # Строка выбора сцен: «все», «нет»
        row2_y = row_y + pill_h + scale_ui(12)
        small_h = scale_ui(28)
        none_w = scale_ui(78)
        all_w = scale_ui(78)
        none_btn = pygame.Rect(right - none_w, row2_y, none_w, small_h)
        all_btn = pygame.Rect(none_btn.x - all_w - scale_ui(8), row2_y,
                              all_w, small_h)
        self._rects["all"] = all_btn
        self._rects["none"] = none_btn
        self._rects["selection_row_y"] = row2_y
        self._rects["selection_hint_right"] = all_btn.x - scale_ui(14)

        # Сетка превью
        grid_top = row2_y + small_h + scale_ui(18)
        footer_h = scale_ui(54)
        grid_bottom = panel.bottom - pad - footer_h
        grid_w = right - x
        grid_h = max(scale_ui(120), grid_bottom - grid_top)
        gap = scale_ui(10)
        columns, tile_w, tile_h = self._choose_grid(grid_w, grid_h, gap)
        self._tile_size = (tile_w, tile_h)

        tiles = []
        grid_used_w = tile_w * columns + gap * (columns - 1)
        rows = (BACKGROUND_COUNT + columns - 1) // columns
        grid_used_h = tile_h * rows + gap * (rows - 1)
        start_x = x + max(0, (grid_w - grid_used_w) // 2)
        start_y = grid_top + max(0, (grid_h - grid_used_h) // 2)
        for index in range(BACKGROUND_COUNT):
            row, col = divmod(index, columns)
            rect = pygame.Rect(start_x + col * (tile_w + gap),
                               start_y + row * (tile_h + gap),
                               tile_w, tile_h)
            tiles.append((index, rect))
        self._rects["tiles"] = tiles

        # Нижняя строка: подсказка слева, «Готово» справа
        done_w = scale_ui(150)
        done_h = scale_ui(38)
        done_y = panel.bottom - pad - done_h
        self._rects["done"] = pygame.Rect(right - done_w, done_y,
                                          done_w, done_h)
        self._footer_y = done_y + done_h // 2

    # ================================================================
    # ОБНОВЛЕНИЕ
    # ================================================================
    def update(self, dt):
        if not self.active:
            return
        self._anim += max(0.0, float(dt))
        self._ensure_layout()
        # Превью обновляем порциями: сетка из 22 сцен не должна стоить
        # больше, чем сам фон меню.
        tiles = self._rects.get("tiles") or ()
        if not tiles:
            return
        for _ in range(THUMBS_PER_FRAME):
            index = self._thumb_cursor % len(tiles)
            self._thumb_cursor += 1
            self._render_thumb(index)

    def _choose_grid(self, grid_w, grid_h, gap):
        """Подобрать число колонок и размер плитки под свободное место.

        Крупные превью важнее «правильной» сетки: на маленьких окнах
        выгоднее 8 колонок и три ряда, чем 6 колонок и четыре ряда.
        """
        best = None
        for columns in GRID_COLUMN_CHOICES:
            rows = (BACKGROUND_COUNT + columns - 1) // columns
            tile_h = (grid_h - gap * (rows - 1)) // rows
            tile_w = int(tile_h * 16 / 9)
            max_w = (grid_w - gap * (columns - 1)) // columns
            if tile_w > max_w:
                tile_w = max_w
                tile_h = int(tile_w * 9 / 16)
            area = tile_w * tile_h
            if best is None or area > best[0]:
                best = (area, columns, tile_w, tile_h)
        _area, columns, tile_w, tile_h = best
        tile_w = max(scale_ui(48), tile_w)
        tile_h = max(scale_ui(28), tile_h)
        return columns, tile_w, tile_h

    def _render_thumb(self, index):
        size = self._tile_size
        if size[0] <= 0 or size[1] <= 0:
            return
        surf = self._thumbs.get(index)
        if surf is None or surf.get_size() != size:
            surf = pygame.Surface(size)
            self._thumbs[index] = surf
        try:
            draw_background(surf, index, self._anim, size[0], size[1])
        except Exception:
            surf.fill(Colors.UI_BG_LIGHT)

    def open(self):
        self.active = True
        self._thumbs.clear()
        self._thumb_cursor = 0
        self._ensure_layout()

    def close(self):
        self.active = False

    # ================================================================
    # ВВОД
    # ================================================================
    def handle_input(self, inp):
        """Обработать ввод. Возвращает 'close', когда экран закрыли."""
        if not self.active:
            return None
        self._ensure_layout()
        mouse = inp.mouse_screen
        clicked = inp.mouse_left_pressed

        if inp.is_action("escape"):
            self.close()
            return "close"
        if not clicked:
            return None

        rects = self._rects
        if rects["close"].collidepoint(mouse) or \
                rects["done"].collidepoint(mouse):
            self.close()
            return "close"

        for mode, rect in rects["modes"]:
            if rect.collidepoint(mouse):
                self.set_mode(mode)
                return None

        if rects["interval_minus"].collidepoint(mouse):
            self.change_interval(-1)
            return None
        if rects["interval_plus"].collidepoint(mouse):
            self.change_interval(+1)
            return None
        if rects["all"].collidepoint(mouse):
            self.select_all()
            return None
        if rects["none"].collidepoint(mouse):
            self.select_none()
            return None

        for index, rect in rects["tiles"]:
            if rect.collidepoint(mouse):
                if self.options().mode == "single":
                    self.select_scene(index)
                else:
                    self.toggle_scene(index)
                return None

        # Клик мимо панели закрывает оверлей (как обычное модальное окно).
        if not self._panel.collidepoint(mouse):
            self.close()
            return "close"
        return None

    # ================================================================
    # РЕНДЕР
    # ================================================================
    def _shade_surface(self, size):
        if self._shade is None or self._shade_size != size:
            self._shade = pygame.Surface(size, pygame.SRCALPHA)
            self._shade.fill((0, 0, 0, 170))
            self._shade_size = size
        return self._shade

    def render(self, surface):
        if not self.active:
            return
        self._ensure_layout()
        surface.blit(self._shade_surface(surface.get_size()), (0, 0))

        panel = self._panel
        radius = scale_ui(14)
        shadow = pygame.Rect(panel.x + 3, panel.y + 5, panel.w, panel.h)
        pygame.draw.rect(surface, Colors.UI_SHADOW, shadow,
                         border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_PANEL, panel,
                         border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, panel,
                         width=max(1, scale_ui(2)), border_radius=radius)
        # Акцентная полоса сверху панели
        accent = pygame.Rect(panel.x + radius, panel.y,
                             panel.w - radius * 2, max(2, scale_ui(3)))
        pygame.draw.rect(surface, Colors.UI_ACCENT, accent, border_radius=1)

        self._draw_header(surface)
        self._draw_controls(surface)
        self._draw_grid(surface)
        self._draw_footer(surface)

    def _draw_header(self, surface):
        x, y = self._title_pos
        icon = get_lucide_icon("palette", scale_ui(20), Colors.UI_HIGHLIGHT)
        if icon is not None:
            surface.blit(icon, (x, y + scale_ui(4)))
        draw_text(surface, t("menu_bg_title"),
                  x + scale_ui(30), y, self.font_title,
                  Colors.UI_HIGHLIGHT)
        draw_text(surface, t("menu_bg_subtitle"), x + scale_ui(30),
                  y + scale_ui(30), self.font_small, Colors.UI_TEXT_DIM)
        self._draw_close(surface, self._rects["close"])

    def _draw_controls(self, surface):
        options = self.options()
        mouse = pygame.mouse.get_pos()
        random_mode = options.mode == "random"

        # Режимы
        for mode, rect in self._rects["modes"]:
            active = options.mode == mode
            hovered = rect.collidepoint(mouse)
            if active:
                bg, border = Colors.UI_HIGHLIGHT, Colors.UI_HIGHLIGHT
                text_color = Colors.UI_BG
            else:
                bg = Colors.UI_BUTTON_HOVER if hovered else Colors.UI_BUTTON
                border = Colors.UI_BORDER_DIM
                text_color = Colors.UI_TEXT
            pygame.draw.rect(surface, bg, rect,
                             border_radius=rect.h // 2)
            pygame.draw.rect(surface, border, rect, width=1,
                             border_radius=rect.h // 2)
            label = t("menu_bg_mode_random" if mode == "random"
                      else "menu_bg_mode_single")
            draw_text(surface, label, rect.centerx, rect.centery,
                      self.font_medium, text_color, anchor="center")

        # Интервал смены
        label_color = Colors.UI_TEXT if random_mode else Colors.UI_TEXT_DIM
        draw_text(surface, t("menu_bg_interval"),
                  self._interval_label_right, self._rects[
                      "interval_minus"].centery,
                  self.font_medium, label_color, anchor="midright")
        self._draw_button(surface, self._rects["interval_minus"], "−",
                          enabled=random_mode)
        self._draw_button(surface, self._rects["interval_plus"], "+",
                          enabled=random_mode)
        value_rect = self._rects["interval_value"]
        pygame.draw.rect(surface, Colors.UI_BG_SOFT, value_rect,
                         border_radius=scale_ui(6))
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, value_rect,
                         width=1, border_radius=scale_ui(6))
        value_text = f"{options.interval:.0f} {t('menu_bg_seconds')}"
        draw_text(surface, value_text, value_rect.centerx,
                  value_rect.centery, self.font_medium,
                  Colors.UI_HIGHLIGHT if random_mode else Colors.UI_TEXT_DIM,
                  anchor="center")

        # Выбор сцен
        self._draw_button(surface, self._rects["all"], t("menu_bg_all"),
                          icon="circle-check", enabled=random_mode)
        self._draw_button(surface, self._rects["none"], t("menu_bg_none"),
                          icon="minus", enabled=random_mode)
        count = len(options.scenes) if random_mode else 1
        counter = t("menu_bg_counter").format(n=count, total=BACKGROUND_COUNT)
        if not random_mode:
            counter = scene_label(options.scene)
        draw_text(surface, counter, self._rects["selection_hint_right"],
                  self._rects["selection_row_y"] + scale_ui(14),
                  self.font_small, Colors.UI_TEXT_DIM, anchor="midright")

    def _draw_grid(self, surface):
        options = self.options()
        mouse = pygame.mouse.get_pos()
        random_mode = options.mode == "random"
        selected = set(options.scenes) if random_mode else {options.scene}

        for index, rect in self._rects["tiles"]:
            hovered = rect.collidepoint(mouse)
            is_selected = index in selected
            self._render_thumb(index)
            thumb = self._thumbs.get(index)
            if thumb is not None:
                surface.blit(thumb, rect.topleft)
            if not is_selected:
                surface.blit(self._dim_surface(rect.size), rect.topleft)

            border = (Colors.UI_HIGHLIGHT if is_selected
                      else Colors.UI_BORDER_DIM)
            if hovered:
                border = Colors.UI_ACCENT if not is_selected else Colors.UI_TEXT
            pygame.draw.rect(surface, border, rect,
                             width=max(1, scale_ui(2)),
                             border_radius=scale_ui(6))

            # Подпись сцены на тёмной полосе снизу
            strip_h = self._draw_strip(surface, rect)
            label = self._fit_label(scene_label(index),
                                    rect.w - scale_ui(12))
            draw_text(surface, label,
                      rect.x + scale_ui(6), rect.bottom - strip_h // 2 - 1,
                      self.font_tiny,
                      Colors.UI_TEXT if is_selected else Colors.UI_TEXT_DIM,
                      anchor="midleft")

            # Индикатор выбора: галочка в рандоме, радио-точка в «одном фоне»
            badge = max(scale_ui(12), min(scale_ui(18), rect.h // 3))
            badge_rect = pygame.Rect(rect.x + scale_ui(5),
                                     rect.y + scale_ui(5),
                                     badge, badge)
            if random_mode:
                pygame.draw.rect(surface, Colors.UI_BG_SOFT, badge_rect,
                                 border_radius=scale_ui(4))
                pygame.draw.rect(surface,
                                 Colors.UI_HIGHLIGHT if is_selected
                                 else Colors.UI_BORDER_DIM,
                                 badge_rect, width=1,
                                 border_radius=scale_ui(4))
                if is_selected:
                    check = get_lucide_icon("circle-check",
                                            scale_ui(14),
                                            Colors.UI_GREEN)
                    if check is not None:
                        surface.blit(check, (badge_rect.x + scale_ui(2),
                                             badge_rect.y + scale_ui(2)))
            else:
                center = (badge_rect.centerx, badge_rect.centery)
                pygame.draw.circle(surface, Colors.UI_BG_SOFT, center,
                                   badge // 2)
                pygame.draw.circle(surface,
                                   Colors.UI_HIGHLIGHT if is_selected
                                   else Colors.UI_BORDER_DIM,
                                   center, badge // 2, 1)
                if is_selected:
                    pygame.draw.circle(surface, Colors.UI_HIGHLIGHT,
                                       center, max(2, badge // 5))

        # Подсказка под сеткой — в нижней строке (см. _draw_footer).

    def _draw_footer(self, surface):
        options = self.options()
        if options.mode == "single":
            hint = t("menu_bg_hint_single")
            color = Colors.UI_TEXT_DIM
        elif options.blank:
            hint = t("menu_bg_hint_blank")
            color = Colors.YELLOW_WARN
        else:
            hint = t("menu_bg_hint_random")
            color = Colors.UI_TEXT_DIM
        draw_text(surface, hint, self._panel.x + self._pad, self._footer_y,
                  self.font_small, color, anchor="midleft")
        self._draw_button(surface, self._rects["done"], t("menu_bg_done"),
                          icon="circle-check")

    def _dim_surface(self, size):
        """Единая полупрозрачная плашка для невыбранных сцен."""
        if self._dim is None or self._dim_size != size:
            self._dim = pygame.Surface(size, pygame.SRCALPHA)
            self._dim.fill((10, 9, 8, 165))
            self._dim_size = size
        return self._dim

    def _fit_label(self, text, max_w):
        """Подпись, обрезанная под ширину плитки (с многоточием)."""
        key = (text, max_w)
        cached = self._label_cache.get(key)
        if cached is not None:
            return cached
        if self.font_tiny.size(text)[0] <= max_w:
            result = text
        else:
            result = ''
            for cut in range(len(text) - 1, 0, -1):
                candidate = text[:cut].rstrip() + '…'
                if self.font_tiny.size(candidate)[0] <= max_w:
                    result = candidate
                    break
        if len(self._label_cache) > 256:
            self._label_cache.clear()
        self._label_cache[key] = result
        return result

    def _draw_strip(self, surface, rect):
        """Тёмная полоса под подпись сцены; возвращает её высоту."""
        strip_h = min(scale_ui(18), max(1, rect.h // 3))
        key = (rect.w - 2, strip_h)
        if self._strip is None or self._strip_key != key:
            self._strip = pygame.Surface(key, pygame.SRCALPHA)
            self._strip.fill((12, 11, 10, 190))
            self._strip_key = key
        surface.blit(self._strip, (rect.x + 1, rect.bottom - strip_h - 1))
        return strip_h

    def _draw_close(self, surface, rect):
        """Крестик закрытия (lucide-иконки «x» в наборе нет)."""
        mouse = pygame.mouse.get_pos()
        hovered = rect.collidepoint(mouse)
        bg = Colors.UI_BUTTON_HOVER if hovered else Colors.UI_BUTTON
        pygame.draw.rect(surface, bg, rect, border_radius=scale_ui(7))
        pygame.draw.rect(surface,
                         Colors.UI_HIGHLIGHT if hovered
                         else Colors.UI_BORDER_DIM,
                         rect, width=1, border_radius=scale_ui(7))
        color = Colors.UI_HIGHLIGHT if hovered else Colors.UI_TEXT_DIM
        inset = rect.w // 3
        pygame.draw.line(surface, color, (rect.x + inset, rect.y + inset),
                         (rect.right - inset, rect.bottom - inset),
                         max(1, scale_ui(2)))
        pygame.draw.line(surface, color, (rect.right - inset, rect.y + inset),
                         (rect.x + inset, rect.bottom - inset),
                         max(1, scale_ui(2)))

    def _draw_button(self, surface, rect, label, icon=None, enabled=True):
        """Кнопка оверлея: иконка + подпись (подпись может быть пустой)."""
        mouse = pygame.mouse.get_pos()
        hovered = enabled and rect.collidepoint(mouse)
        bg = Colors.UI_BUTTON_HOVER if hovered else Colors.UI_BUTTON
        border = Colors.UI_HIGHLIGHT if hovered else Colors.UI_BORDER_DIM
        if not enabled:
            bg = Colors.UI_BG_SOFT
            border = Colors.UI_BORDER_DIM
        pygame.draw.rect(surface, bg, rect, border_radius=scale_ui(7))
        pygame.draw.rect(surface, border, rect, width=1,
                         border_radius=scale_ui(7))

        color = Colors.UI_TEXT if enabled else Colors.UI_TEXT_DIM
        icon_size = scale_ui(15)
        image = get_lucide_icon(icon, icon_size, color) if icon else None
        if image is not None:
            if label:
                width = self.font_small.size(label)[0]
                total = icon_size + scale_ui(6) + width
                start = rect.centerx - total // 2
                surface.blit(image, (start,
                                     rect.centery - icon_size // 2))
                draw_text(surface, label, start + icon_size + scale_ui(6),
                          rect.centery, self.font_small, color,
                          anchor="midleft")
            else:
                surface.blit(image, (rect.centerx - icon_size // 2,
                                     rect.centery - icon_size // 2))
        elif label:
            draw_text(surface, label, rect.centerx, rect.centery,
                      self.font_small, color, anchor="center")

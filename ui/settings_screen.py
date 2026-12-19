"""
ui/settings_screen.py — Экран настроек с вкладками.

Используется и в главном меню, и в паузе (один и тот же компонент):
крупная панель почти на весь экран, вкладки сверху, слайдеры,
переключатели, выпадающие списки, переназначение клавиш (Kenney
keycaps) и модальные окна (смена ника, сброс настроек).

Значения применяются сразу при изменении, а сохранение выполняется
автоматически (см. Game.mark_settings_dirty) — в интерфейсе об этом
специально не напоминается.
"""
import pygame

from config import (
    Colors, DEFAULT_KEYBINDS, DEFAULT_SETTINGS, GAME_VERSION_LABEL,
    KEYBIND_ORDER, PARTICLE_PRESETS, QUALITY_PRESETS, ui_scale_multiplier,
)
from core import translations as _translations
from core.input_manager import RESERVED_SCANCODES
from core.translations import t, set_language
from renderer.keycap_icons import get_keycap, scancode_display_name
from renderer.lucide_icons import get_lucide_icon
from ui.menu_background_settings import MenuBackgroundScreen, scene_label
from ui.menu_backgrounds import BACKGROUND_COUNT, read_background_options
from utils import create_font, draw_text, scale_ui


# ============================================================
# СПЕЦИФИКАЦИЯ ВКЛАДОК
# ============================================================
# Сброс «только текущей вкладки» возвращает ровно эти ключи.
TAB_RESET_KEYS = {
    "general": (
        "language", "nickname", "ui_scale_pref",
        "fullscreen", "target_fps", "vsync",
    ),
    "graphics": (
        "low_quality_mode", "particle_density", "render_distance",
        "max_biters_rendered", "show_grid", "show_pollution",
        "show_power_areas", "show_minimap", "show_fps",
        "menu_bg_mode", "menu_bg_scene", "menu_bg_scenes", "menu_bg_interval",
    ),
    "audio": (
        "master_volume", "music_volume", "sfx_volume",
        "ambient_volume", "muted", "ui_sounds",
    ),
    "controls": ("keybinds", "zoom_speed"),
}

TABS = (
    ("general", "settings", "settings_tab_general"),
    ("graphics", "palette", "settings_tab_graphics"),
    ("audio", "volume-2", "settings_tab_audio"),
    ("controls", "keyboard", "settings_tab_controls"),
)

# Иконки вкладок/строк — набор lucide из assets/icons/lucide.
KEYBIND_ICONS = {
    "move_up": "arrow-up",
    "move_down": "arrow-down",
    "move_left": "arrow-left",
    "move_right": "arrow-right",
    "interact": "hand",
    "inventory": "backpack",
    "drop_item": "package-minus",
    "rotate": "rotate-cw",
    "pipette": "pipette",
    "shoot": "crosshair",
    "console_toggle": "terminal",
    "quicksave": "package-check",
    "quickload": "package-open",
    "debug": "circle-help",
    "fullscreen": "maximize",
}

KEYBIND_LABELS = {
    "move_up": "bind_move_up",
    "move_down": "bind_move_down",
    "move_left": "bind_move_left",
    "move_right": "bind_move_right",
    "interact": "bind_interact",
    "inventory": "bind_inventory",
    "drop_item": "bind_drop",
    "rotate": "bind_rotate",
    "pipette": "bind_pipette",
    "shoot": "bind_shoot",
    "console_toggle": "bind_console",
    "quicksave": "bind_quicksave",
    "quickload": "bind_quickload",
    "debug": "bind_debug",
    "fullscreen": "bind_fullscreen",
}


def _option_label(label) -> str:
    """Подпись значения выпадающего списка (ключ перевода или текст)."""
    return t(label) if isinstance(label, str) else str(label)


class SettingsScreen:
    """Самодостаточный экран настроек (меню и пауза)."""

    def __init__(self, game):
        self.game = game
        self.tab = "general"
        self._sw, self._sh = 720, 480
        self._layout_key = None
        self._rows = []
        self._tabs_rects = []
        self._panel = pygame.Rect(0, 0, 0, 0)
        self._content = pygame.Rect(0, 0, 0, 0)
        self._scroll = 0.0
        self._scroll_by_tab = {}
        self._content_height = 0
        self._drag_row = None          # id перетаскиваемого слайдера
        self._open_dropdown = None     # id открытого выпадающего списка
        self._dd_layout = None         # геометрия открытого списка
        self._modal = None             # 'nickname' | 'reset'
        self._capture_action = None    # действие, клавишу которого ловим
        self._status = ""              # короткое сообщение в нижней панели
        self._status_timer = 0.0
        self._inp = None
        # Экран выбора фонов главного меню (Настройки → Графика).
        self.menu_bg = MenuBackgroundScreen(game, owner=self)
        self.refresh_fonts()

    # ================================================================
    # ШРИФТЫ И РАСКЛАДКА
    # ================================================================
    def refresh_fonts(self):
        self.font_large = create_font(30, bold=True)
        self.font_medium = create_font(17)
        self.font_small = create_font(14)
        self.font_tiny = create_font(11)

    def update(self, dt: float):
        if self.menu_bg.active:
            self.menu_bg.update(dt)
        if self._status_timer > 0:
            self._status_timer = max(0.0, self._status_timer - dt)
            if self._status_timer == 0:
                self._status = ""

    def _set_status(self, text: str, duration: float = 2.5):
        self._status = text
        self._status_timer = duration

    # ================================================================
    # СТРОИМ СТРОКИ ТЕКУЩЕЙ ВКЛАДКИ
    # ================================================================
    def _build_rows(self):
        """Спецификация строк активной вкладки (геометрия — в layout)."""
        s = self.game.settings
        rows = []

        def header(icon, key):
            rows.append({"kind": "header", "id": f"hdr_{key}",
                         "icon": icon, "label": key})

        def slider(key, icon, lo, hi, label, fmt="percent"):
            rows.append({"kind": "slider", "id": f"sl_{key}", "key": key,
                         "icon": icon, "label": label, "lo": lo, "hi": hi,
                         "fmt": fmt})

        def toggle(key, icon, label=None):
            rows.append({"kind": "toggle", "id": f"tg_{key}", "key": key,
                         "icon": icon, "label": label or key})

        def dropdown(rid, icon, label, get, set_, options):
            rows.append({"kind": "dropdown", "id": rid, "icon": icon,
                         "label": label, "get": get, "set": set_,
                         "options": options})

        if self.tab == "general":
            header("user-round", "settings_section_profile")
            dropdown("dd_language", "globe", "settings_language",
                     lambda: s.get("language", "en"),
                     lambda v: self._set("language", v),
                     [("en", "lang_en"), ("ru", "lang_ru")])
            rows.append({"kind": "action", "id": "act_nickname",
                         "action": "nickname", "icon": "briefcase-business",
                         "label": "settings_nickname_label",
                         "get": lambda: s.get("nickname", "Engineer")})
            header("monitor", "settings_section_display")
            dropdown("dd_mode", "maximize", "settings_mode",
                     lambda: "fullscreen" if s.get("fullscreen") else "windowed",
                     self._set_screen_mode,
                     [("windowed", "settings_mode_windowed"),
                      ("fullscreen", "settings_mode_fullscreen")])
            dropdown("dd_scale", "move", "settings_ui_scale",
                     lambda: str(s.get("ui_scale_pref", "auto")),
                     lambda v: self._set("ui_scale_pref", v),
                     [("auto", "settings_scale_auto"), ("0.75", "75%"),
                      ("1.0", "100%"), ("1.25", "125%"), ("1.5", "150%")])
            dropdown("dd_fps", "gauge", "settings_fps_limit",
                     lambda: int(s.get("target_fps", 60)),
                     lambda v: self._set("target_fps", v),
                     [(30, "30"), (60, "60"), (120, "120"), (144, "144"),
                      (240, "240"), (0, "settings_fps_unlimited")])
            toggle("vsync", "rotate-cw", "settings_vsync")

        elif self.tab == "graphics":
            header("sparkles", "settings_section_menu")
            rows.append({"kind": "action", "id": "act_menu_bg",
                         "action": "menu_bg", "icon": "palette",
                         "label": "settings_menu_bg",
                         "get": self._menu_bg_summary})
            header("wrench", "settings_section_performance")
            dropdown("dd_quality", "tool-case", "settings_quality",
                     self._match_quality_preset,
                     self._apply_quality_preset,
                     [("low", "quality_low"), ("medium", "quality_medium"),
                      ("high", "quality_high"), ("ultra", "quality_ultra")])
            dropdown("dd_particles", "sparkles", "settings_particles",
                     self._match_particle_preset,
                     lambda v: self._set("particle_density", v),
                     list(PARTICLE_PRESETS))
            dropdown("dd_render", "route", "settings_render_distance",
                     lambda: int(s.get("render_distance", 3)),
                     lambda v: self._set("render_distance", v),
                     [(2, "rd_2"), (3, "rd_3"), (4, "rd_4"),
                      (5, "rd_5"), (6, "rd_6")])
            toggle("low_quality_mode", "zap", "settings_low_quality")
            header("grid-2x2", "settings_section_overlay")
            toggle("show_grid", "grid-2x2", "settings_show_grid")
            toggle("show_pollution", "cloud", "settings_show_pollution")
            toggle("show_power_areas", "bolt", "settings_show_power")
            toggle("show_minimap", "map", "settings_show_minimap")
            toggle("show_fps", "clock", "settings_show_fps")

        elif self.tab == "audio":
            header("sliders-horizontal", "settings_section_volume")
            slider("master_volume", "volume-2", 0.0, 1.0,
                   "settings_master_vol")
            slider("music_volume", "music", 0.0, 1.0, "settings_music_vol")
            slider("sfx_volume", "audio-waveform", 0.0, 1.0,
                   "settings_sfx_vol")
            slider("ambient_volume", "factory", 0.0, 1.0,
                   "settings_ambient_vol")
            header("wrench", "settings_section_sound")
            # Инверсия: зелёный переключатель = звук включён (muted=False).
            rows.append({"kind": "toggle", "id": "tg_muted", "key": "muted",
                         "icon": lambda v: "volume-x" if v else "volume-2",
                         "label": "settings_mute", "invert": True})
            toggle("ui_sounds", "mouse-pointer-2", "settings_ui_sounds")

        elif self.tab == "controls":
            header("zoom-in", "settings_section_camera")
            slider("zoom_speed", "zoom-in", 0.04, 0.24,
                   "settings_zoom_speed", fmt="float")
            header("keyboard", "settings_section_keys")
            for action in KEYBIND_ORDER:
                rows.append({"kind": "keybind", "id": f"kb_{action}",
                             "action": action,
                             "icon": KEYBIND_ICONS.get(action),
                             "label": KEYBIND_LABELS.get(action, action)})

        return rows

    def _menu_bg_summary(self):
        """Короткое описание текущих фонов для строки настроек."""
        options = read_background_options(self.game.settings)
        if options.mode == "single":
            return t("menu_bg_summary_single").format(
                name=scene_label(options.scene))
        if options.blank:
            return t("menu_bg_summary_blank")
        return t("menu_bg_summary_random").format(
            n=len(options.scenes), total=BACKGROUND_COUNT,
            interval=options.interval)

    # ---- Пресеты качества/частиц ----
    def _match_quality_preset(self):
        s = self.game.settings
        for name, bundle in QUALITY_PRESETS.items():
            match = True
            for key, value in bundle.items():
                current = s.get(key)
                if isinstance(value, float):
                    try:
                        if abs(float(current) - value) > 0.01:
                            match = False
                            break
                    except (TypeError, ValueError):
                        match = False
                        break
                elif current != value:
                    match = False
                    break
            if match:
                return name
        return "custom"

    def _apply_quality_preset(self, name):
        bundle = QUALITY_PRESETS.get(name)
        if not bundle:
            return
        for key, value in bundle.items():
            self._set(key, value)

    def _match_particle_preset(self):
        current = self.game.settings.get("particle_density", 1.0)
        for value, _label in PARTICLE_PRESETS:
            try:
                if abs(float(current) - value) <= 0.01:
                    return value
            except (TypeError, ValueError):
                break
        return "custom"

    # ================================================================
    # ПРИМЕНЕНИЕ ЗНАЧЕНИЙ
    # ================================================================
    def _set(self, key, value):
        """Записать настройку и применить её побочные эффекты."""
        settings = self.game.settings
        if settings.get(key) == value:
            return False  # без изменений — не трогаем применение и автосейв
        settings[key] = value
        self._apply_key(key)
        self._mark_dirty()
        return True

    def _apply_key(self, key):
        """Применить одну настройку к работающей игре."""
        game = self.game
        s = game.settings
        value = s.get(key)

        if key in ("master_volume", "music_volume", "sfx_volume",
                   "ambient_volume", "ui_sounds"):
            sound = getattr(game, "sound", None)
            if sound is not None:
                sound.update_volumes(s)
        elif key == "muted":
            muted = bool(value)
            if hasattr(game, "muted"):
                game.muted = muted
            sound = getattr(game, "sound", None)
            if sound is not None:
                sound.update_volumes(s)
        elif key == "language":
            set_language(value)
            menu = getattr(game, "_menu", None)
            if menu is not None:
                menu._update_texts()
        elif key in ("fullscreen", "vsync"):
            apply_mode = getattr(game, "_apply_display_mode", None)
            if callable(apply_mode):
                apply_mode()
        elif key == "ui_scale_pref":
            self._apply_ui_scale_pref(value)
        elif key == "particle_density":
            renderer = getattr(game, "_world_renderer", None)
            if renderer is not None:
                renderer.particles.density = float(value or 0.0)
        elif key == "low_quality_mode":
            grid = getattr(game, "grid", None)
            if grid is not None:
                grid.low_quality = bool(value)
                grid.invalidate_render_cache()
        elif key == "render_distance":
            grid = getattr(game, "grid", None)
            if grid is not None:
                grid.render_distance = int(value)
        elif key in ("show_grid", "show_pollution"):
            grid = getattr(game, "grid", None)
            if grid is not None:
                setattr(grid, key, bool(value))
                grid.invalidate_render_cache()
        elif key == "show_minimap":
            if hasattr(game, "show_minimap"):
                game.show_minimap = bool(value)
        elif key == "show_fps":
            if hasattr(game, "show_fps"):
                game.show_fps = bool(value)
        elif key == "zoom_speed":
            camera = getattr(game, "camera", None)
            if camera is not None:
                camera.zoom_speed = float(value)
        elif key == "max_biters_rendered":
            limit = int(value)
            biters = getattr(game, "biters", None)
            if biters is not None and hasattr(biters, "max_biters_rendered"):
                biters.max_biters_rendered = limit
            renderer = getattr(game, "_world_renderer", None)
            entity_renderer = getattr(renderer, "entity_renderer", None)
            if entity_renderer is not None:
                entity_renderer.max_biters_rendered = limit
        elif key == "keybinds":
            inp = getattr(game, "input", None)
            if inp is not None:
                # Источник истины — settings["keybinds"]: после сброса
                # здесь лежат дефолты, и InputManager перечитывает их.
                inp.reload_bindings()
        elif key == "nickname":
            menu = getattr(game, "_menu", None)
            if menu is not None:
                menu.nickname = str(value)

    def _apply_ui_scale_pref(self, pref):
        """Пересчитать UI_SCALE с учётом пользовательского множителя."""
        import config as config_module
        from utils import _font_cache

        config_module.UI_SCALE_MULT = ui_scale_multiplier(pref)
        sw, sh = self._screen_size()
        config_module.UI_SCALE = config_module.calculate_ui_scale(sw, sh)
        _font_cache.clear()
        game = self.game
        refresh = getattr(game, "_refresh_fonts", None)
        if callable(refresh):
            refresh()

    def _set_screen_mode(self, mode):
        fullscreen = mode == "fullscreen"
        if bool(self.game.settings.get("fullscreen")) == fullscreen:
            return
        self._set("fullscreen", fullscreen)

    # ---- Автосохранение ----
    def _mark_dirty(self):
        mark = getattr(self.game, "mark_settings_dirty", None)
        if callable(mark):
            mark()
            return
        manager = getattr(self.game, "settings_manager", None)
        if manager is not None:
            try:
                manager.save(self.game.settings)
            except Exception:
                pass

    def flush(self):
        """Немедленно сохранить настройки (выход с экрана)."""
        flush = getattr(self.game, "flush_settings_save", None)
        if callable(flush):
            flush()
            return
        manager = getattr(self.game, "settings_manager", None)
        if manager is not None:
            try:
                manager.save(self.game.settings)
            except Exception:
                pass

    # ================================================================
    # СБРОС
    # ================================================================
    def _reset(self, scope):
        """scope: 'all' | id вкладки."""
        keys = (tuple(DEFAULT_SETTINGS.keys()) if scope == "all"
                else TAB_RESET_KEYS.get(scope, ()))
        for key in keys:
            if key == "first_launch":
                continue  # выбор языка при первом запуске не откатываем
            if key == "keybinds":
                self.game.settings[key] = dict(DEFAULT_KEYBINDS)
            else:
                self.game.settings[key] = DEFAULT_SETTINGS[key]
            self._apply_key(key)
        self._mark_dirty()
        self._set_status(t("reset_done"))
        # Раскладка могла измениться (например, длина подписей).
        self._layout_key = None

    # ================================================================
    # РАСКЛАДКА
    # ================================================================
    def _screen_size(self):
        surf = getattr(self.game, "screen", None)
        if surf is not None:
            try:
                return surf.get_size()
            except Exception:
                pass
        display = pygame.display.get_surface()
        if display is not None:
            return display.get_size()
        return 1280, 720

    def _ensure_layout(self, surface=None):
        if surface is not None:
            sw, sh = surface.get_size()
        else:
            sw, sh = self._screen_size()
        import config as config_module
        # Язык в ключе: ширины вкладок/строк зависят от длины подписей.
        key = (sw, sh, round(config_module.UI_SCALE, 3), self.tab,
               _translations.CURRENT_LANG)
        if key == self._layout_key:
            return
        # При смене размера/вкладки закрываем временные состояния.
        if self._layout_key is not None and self._layout_key[:3] != key[:3]:
            self._open_dropdown = None
            self._dd_layout = None
        self._layout_key = key
        self._sw, self._sh = sw, sh
        self.refresh_fonts()
        self._layout()

    def _layout(self):
        sw, sh = self._sw, self._sh
        pad = scale_ui(16)

        # Заголовок экрана
        self._title_y = int(sh * 0.048)

        # Окно настроек — крупно, почти весь экран (запас под заголовок
        # и строку версии снизу).
        panel_w = min(scale_ui(1460), sw - scale_ui(36))
        panel_w = max(panel_w, min(scale_ui(680), sw - scale_ui(36)))
        panel_top = int(sh * 0.115)
        panel_bottom = sh - scale_ui(50)
        panel_h = max(scale_ui(320), panel_bottom - panel_top)
        self._panel = pygame.Rect((sw - panel_w) // 2, panel_top,
                                  panel_w, panel_h)

        # Полоса вкладок сверху, нижняя панель снизу.
        self._tab_bar_h = scale_ui(54)
        self._bottom_h = scale_ui(58)

        # Контент — прямо на панели, без внутренней «рамки в рамке».
        content_x = self._panel.x + pad
        content_y = self._panel.y + self._tab_bar_h + scale_ui(8)
        content_w = self._panel.w - pad * 2
        content_bottom = self._panel.bottom - self._bottom_h + scale_ui(2)
        content_h = content_bottom - content_y
        self._content = pygame.Rect(content_x, content_y,
                                    max(scale_ui(200), content_w),
                                    max(scale_ui(120), content_h))

        # Вкладки сверху: по центру панели, ширина — по подписи.
        self._tabs_rects = []
        tab_h = self._tab_bar_h - scale_ui(10)
        tab_y = self._panel.y + scale_ui(5)
        gap = scale_ui(6)
        icon_size = scale_ui(18)
        widths = []
        for _tab_id, _icon, label_key in TABS:
            text_w = self.font_small.size(t(label_key))[0]
            widths.append(scale_ui(34) + icon_size + scale_ui(10) + text_w)
        avail = self._panel.w - scale_ui(24)
        total_w = sum(widths) + gap * (len(TABS) - 1)
        if total_w > avail:
            # Не влезает (узкий экран / длинные подписи) — ужимаем,
            # но не меньше разумного минимума.
            factor = avail / max(1, total_w)
            widths = [max(scale_ui(84), int(w * factor)) for w in widths]
            total_w = sum(widths) + gap * (len(TABS) - 1)
        tab_x = self._panel.x + (self._panel.w - total_w) // 2
        for (tab_id, icon, label_key), tab_w in zip(TABS, widths):
            self._tabs_rects.append(
                (tab_id, pygame.Rect(tab_x, tab_y, tab_w, tab_h), icon,
                 label_key))
            tab_x += tab_w + gap
        self._tabs_line_y = self._panel.y + self._tab_bar_h

        # Строки выбранной вкладки
        self._rows = self._build_rows()
        row_h = scale_ui(44)
        row_gap = scale_ui(6)
        header_h = scale_ui(30)
        bind_cols = 2
        bind_gap = scale_ui(10)
        col_w = (self._content.w - bind_gap * (bind_cols - 1)) // bind_cols

        y = 0
        bind_index = 0
        bind_row_top = None
        for row in self._rows:
            kind = row["kind"]
            if kind == "header":
                row["rect"] = pygame.Rect(0, y, self._content.w, header_h)
                y += header_h + scale_ui(2)
                bind_index = 0
                bind_row_top = None
            elif kind == "keybind":
                col = bind_index % bind_cols
                if col == 0 or bind_row_top is None:
                    bind_row_top = y
                    y += row_h + row_gap
                row["rect"] = pygame.Rect(col * (col_w + bind_gap),
                                          bind_row_top,
                                          col_w, row_h - row_gap)
                bind_index += 1
            else:
                row["rect"] = pygame.Rect(0, y, self._content.w, row_h)
                y += row_h + row_gap
                bind_index = 0
                bind_row_top = None
        self._content_height = y

        # Прокрутка (сохраняется отдельно для каждой вкладки)
        max_scroll = max(0, self._content_height - self._content.h)
        self._scroll = self._scroll_by_tab.get(self.tab, 0.0)
        self._scroll = max(-max_scroll, min(0.0, self._scroll))
        self._scroll_by_tab[self.tab] = self._scroll
        self._max_scroll = max_scroll

        # Геометрия нижней панели
        btn_h = scale_ui(38)
        bottom_h = self._bottom_h
        btn_y = (self._panel.bottom - bottom_h + (bottom_h - btn_h) // 2)
        reset_w = scale_ui(216)
        back_w = scale_ui(176)
        self._btn_reset = pygame.Rect(self._panel.x + pad, btn_y,
                                      reset_w, btn_h)
        self._btn_back = pygame.Rect(self._panel.right - pad - back_w,
                                     btn_y, back_w, btn_h)

        # Обновляем геометрию открытого списка
        if self._open_dropdown is not None:
            self._compute_dropdown_layout()

    def _row_screen_rect(self, row):
        rect = row["rect"]
        return pygame.Rect(self._content.x + rect.x,
                           self._content.y + rect.y - int(self._scroll),
                           rect.w, rect.h)

    def _compute_dropdown_layout(self):
        row = self._row_by_id(self._open_dropdown)
        if row is None:
            self._open_dropdown = None
            self._dd_layout = None
            return
        screen_rect = self._row_screen_rect(row)
        dd_w = scale_ui(230)
        opt_h = scale_ui(38)
        n = len(row["options"])
        popup_h = opt_h * n + scale_ui(8)
        x = screen_rect.right - dd_w
        y = screen_rect.bottom + scale_ui(4)
        max_y = self._panel.bottom - getattr(self, "_bottom_h",
                                             scale_ui(58)) - scale_ui(4)
        if y + popup_h > max_y:
            y = screen_rect.y - popup_h - scale_ui(4)
        popup = pygame.Rect(x, y, dd_w, popup_h)
        items = []
        for i, (value, _label) in enumerate(row["options"]):
            items.append((value, pygame.Rect(popup.x + scale_ui(4),
                                             popup.y + scale_ui(4) + i * opt_h,
                                             popup.w - scale_ui(8),
                                             opt_h - scale_ui(2))))
        self._dd_layout = {"row_id": row["id"], "rect": popup, "items": items,
                           "opt_h": opt_h}

    def _row_by_id(self, row_id):
        for row in self._rows:
            if row["id"] == row_id:
                return row
        return None

    # ================================================================
    # МОДАЛЬНЫЕ ОКНА — ГЕОМЕТРИЯ
    # ================================================================
    def _modal_layout(self):
        """Rect'ы активного модального окна (одинаковы в handle и render)."""
        if self._modal is None:
            return None
        sw, sh = self._sw, self._sh
        if self._modal == "nickname":
            w = min(scale_ui(560), sw - scale_ui(48))
            h = scale_ui(236)
            box = pygame.Rect(0, 0, w, h)
            box.center = (sw // 2, sh // 2)
            pad = scale_ui(22)
            field_h = scale_ui(44)
            field = pygame.Rect(box.x + pad, box.y + scale_ui(78),
                                box.w - pad * 2, field_h)
            btn_w = (box.w - pad * 2 - scale_ui(12)) // 2
            btn_y = box.bottom - pad - scale_ui(40)
            ok = pygame.Rect(box.x + pad, btn_y, btn_w, scale_ui(40))
            cancel = pygame.Rect(ok.right + scale_ui(12), btn_y,
                                 btn_w, scale_ui(40))
            return {"box": box, "field": field, "ok": ok, "cancel": cancel}
        if self._modal == "reset":
            w = min(scale_ui(560), sw - scale_ui(48))
            h = scale_ui(284)
            box = pygame.Rect(0, 0, w, h)
            box.center = (sw // 2, sh // 2)
            pad = scale_ui(22)
            btn_w = box.w - pad * 2
            btn_h = scale_ui(42)
            y = box.y + scale_ui(76)
            all_btn = pygame.Rect(box.x + pad, y, btn_w, btn_h)
            y += btn_h + scale_ui(10)
            tab_btn = pygame.Rect(box.x + pad, y, btn_w, btn_h)
            y += btn_h + scale_ui(10)
            cancel = pygame.Rect(box.x + pad, y, btn_w, btn_h)
            return {"box": box, "all": all_btn, "tab": tab_btn,
                    "cancel": cancel}
        return None

    def _capture_layout(self):
        sw, sh = self._sw, self._sh
        w = min(scale_ui(520), sw - scale_ui(48))
        h = scale_ui(210)
        box = pygame.Rect(0, 0, w, h)
        box.center = (sw // 2, sh // 2)
        return {"box": box}

    # ================================================================
    # ВВОД
    # ================================================================
    def handle_input(self, inp) -> str | None:
        """Обработать ввод. Возвращает 'back' при выходе с экрана."""
        self._inp = inp
        self._ensure_layout()
        mouse = inp.mouse_screen
        clicked = inp.mouse_left_pressed

        # ---- Режим захвата клавиши ----
        if inp.capture_armed:
            captured = inp.consume_captured_scancode()
            if captured is None:
                # Любая мышь во время захвата — отмена, чтобы не «провалиться».
                if clicked:
                    inp.stop_key_capture()
                    self._capture_action = None
                    self._set_status(t("bind_cancelled"))
                return None
            if captured == 0:  # Escape — отмена
                self._capture_action = None
                return None
            if captured in RESERVED_SCANCODES:
                # Клавиша нужна игру — остаёмся в режиме захвата.
                inp.start_key_capture()
                self._set_status(t("bind_reserved"))
                return None
            action = self._capture_action
            self._capture_action = None
            if action:
                inp.rebind(action, captured)
                self.game.settings["keybinds"] = dict(inp.bindings)
                self._mark_dirty()
                self._set_status(
                    f"{t(KEYBIND_LABELS.get(action, action))}: "
                    f"{scancode_display_name(captured)}")
            return None

        # ---- Экран выбора фонов (оверлей поверх вкладок) ----
        if self.menu_bg.active:
            if self.menu_bg.handle_input(inp) == "close":
                self._mark_dirty()
            return None

        # ---- Модальные окна ----
        if self._modal is not None:
            return self._handle_modal_input(inp, mouse, clicked)

        # ---- Общие клавиши ----
        if inp.is_action("escape"):
            if self._open_dropdown is not None:
                self._open_dropdown = None
                self._dd_layout = None
                return None
            self._drag_row = None
            self.flush()
            return "back"

        # ---- Колесо: прокрутка контента ----
        wheel = getattr(inp, "mouse_wheel", 0)
        if wheel and self._content.collidepoint(mouse) and self._max_scroll > 0:
            if self._open_dropdown is not None:
                self._open_dropdown = None
                self._dd_layout = None
            self._scroll -= wheel * scale_ui(34)
            self._scroll = max(-self._max_scroll, min(0.0, self._scroll))
            self._scroll_by_tab[self.tab] = self._scroll

        # ---- Открытый выпадающий список ----
        if self._open_dropdown is not None and self._dd_layout is not None:
            dd = self._dd_layout
            if clicked:
                chosen = None
                for value, rect in dd["items"]:
                    if rect.collidepoint(mouse):
                        chosen = value
                        break
                row = self._row_by_id(dd["row_id"])
                self._open_dropdown = None
                self._dd_layout = None
                if chosen is not None and row is not None:
                    row["set"](chosen)
                # Клик «съедается», чтобы не сработало под списком.
                return None

        # ---- Вкладки ----
        if clicked:
            for tab_id, rect, _icon, _label in self._tabs_rects:
                if rect.collidepoint(mouse):
                    if tab_id != self.tab:
                        self._scroll_by_tab[self.tab] = self._scroll
                        self._open_dropdown = None
                        self._dd_layout = None
                        self.tab = tab_id
                        self._layout_key = None
                    return None

        # ---- Нижние кнопки ----
        if clicked and self._btn_reset.collidepoint(mouse):
            self._modal = "reset"
            return None
        if clicked and self._btn_back.collidepoint(mouse):
            self._drag_row = None
            self.flush()
            return "back"

        # ---- Строки (только внутри области контента: он обрезается) ----
        if self._content.collidepoint(mouse):
            content_mouse = (mouse[0] - self._content.x,
                             mouse[1] - self._content.y + int(self._scroll))
            for row in self._rows:
                rect = row["rect"]
                screen_rect = self._row_screen_rect(row)
                if not screen_rect.collidepoint(mouse):
                    continue
                kind = row["kind"]
                if kind == "slider":
                    track = self._slider_track(row, screen_rect)
                    if clicked and (track.collidepoint(mouse)
                                    or rect.collidepoint(content_mouse)):
                        self._drag_row = row["id"]
                        self._drag_slider(row, mouse)
                        break
                elif kind == "toggle" and clicked:
                    current = bool(self.game.settings.get(row["key"], False))
                    if row.get("invert"):
                        current = not current
                    self._set(row["key"], not current)
                    break
                elif kind == "dropdown" and clicked:
                    if self._open_dropdown == row["id"]:
                        self._open_dropdown = None
                        self._dd_layout = None
                    else:
                        self._open_dropdown = row["id"]
                        self._compute_dropdown_layout()
                    break
                elif kind == "action" and clicked:
                    if row.get("action") == "menu_bg":
                        self.menu_bg.open()
                    else:
                        self._open_nickname_modal(inp)
                    break
                elif kind == "keybind" and clicked:
                    self._capture_action = row["action"]
                    inp.start_key_capture()
                    break

        # ---- Перетаскивание слайдера ----
        # Выполняется и вне контента: зажатый ползунок должен корректно
        # завершиться (иначе «залипал» при отпускании за краем списка).
        if self._drag_row is not None:
            row = self._row_by_id(self._drag_row)
            if row is None or not inp.mouse_left:
                self._drag_row = None
            else:
                self._drag_slider(row, mouse)

        return None

    def _handle_modal_input(self, inp, mouse, clicked) -> str | None:
        rects = self._modal_layout()
        if rects is None:
            self._modal = None
            return None

        if self._modal == "nickname":
            # Текстовый ввод перехватывает всё, кроме кнопок модалки.
            if inp.is_action("text_cancel"):
                self._close_nickname_modal(inp)
                return None
            if inp.is_action("text_submit"):
                text = inp.get_action("text_submit") or ""
                self._commit_nickname(text)
                self._close_nickname_modal(inp)
                return None
            if inp.is_action("escape"):
                # Текстовый ввод уже неактивен — просто закрываемся.
                self._close_nickname_modal(inp)
                return None
            if clicked:
                if rects["ok"].collidepoint(mouse):
                    self._commit_nickname(inp.text_buffer)
                    self._close_nickname_modal(inp)
                elif rects["cancel"].collidepoint(mouse):
                    self._close_nickname_modal(inp)
                # клик по остальной области игнорируем (фокус в поле)
            return None

        if self._modal == "reset":
            if inp.is_action("escape"):
                self._modal = None
                return None
            if clicked:
                if rects["all"].collidepoint(mouse):
                    self._modal = None
                    self._reset("all")
                elif rects["tab"].collidepoint(mouse):
                    self._modal = None
                    self._reset(self.tab)
                elif rects["cancel"].collidepoint(mouse):
                    self._modal = None
            return None

        return None

    def _open_nickname_modal(self, inp):
        self._modal = "nickname"
        inp.start_text_input("", None)

    def _close_nickname_modal(self, inp):
        self._modal = None
        if inp.text_input_active:
            inp.stop_text_input()
        inp.text_buffer = ""

    def _commit_nickname(self, text):
        text = (text or "").strip()[:20]
        if not text:
            return  # пустой ввод — оставляем прежний ник
        self._set("nickname", text)

    # ---- Слайдеры ----
    def _slider_track(self, row, screen_rect):
        label_w = max(scale_ui(150), int(self._content.w * 0.32))
        x = screen_rect.x + label_w
        w = screen_rect.w - label_w - scale_ui(66)
        y = screen_rect.centery - max(3, scale_ui(4))
        return pygame.Rect(x, y, max(scale_ui(40), w),
                           max(8, scale_ui(8)))

    def _drag_slider(self, row, mouse):
        screen_rect = self._row_screen_rect(row)
        track = self._slider_track(row, screen_rect)
        if track.w <= 0:
            return
        frac = (mouse[0] - track.x) / track.w
        frac = max(0.0, min(1.0, frac))
        lo, hi = row["lo"], row["hi"]
        value = lo + (hi - lo) * frac
        if row["fmt"] == "percent":
            value = round(value, 2)
        else:
            value = round(value, 2)
        if abs(float(self.game.settings.get(row["key"], value)) - value) < 1e-6:
            return
        self._set(row["key"], value)

    # ================================================================
    # РЕНДЕР
    # ================================================================
    def render(self, surface):
        self._ensure_layout(surface)

        self._draw_title(surface)
        self._draw_panel(surface, self._panel)
        self._draw_tabs(surface)
        self._draw_content(surface)
        self._draw_bottom_bar(surface)
        self._draw_version(surface)

        # Модальные окна — поверх всего
        if self._modal == "nickname":
            self._render_nickname_modal(surface)
        elif self._modal == "reset":
            self._render_reset_modal(surface)
        if self._inp is not None and self._inp.capture_armed:
            self._render_capture_modal(surface)
        self.menu_bg.render(surface)

    def _draw_title(self, surface):
        sw = self._sw
        y = self._title_y
        draw_text(surface, t("settings_title"), sw // 2, y,
                  self.font_large, Colors.UI_HIGHLIGHT, anchor="center")
        line_w = scale_ui(140)
        line_y = y + int(scale_ui(34) * 1.15)
        pygame.draw.rect(surface, Colors.UI_ACCENT,
                         (sw // 2 - line_w // 2, line_y, line_w,
                          max(2, scale_ui(3))),
                         border_radius=scale_ui(2))

    def _draw_panel(self, surface, rect):
        radius = scale_ui(12)
        shadow = pygame.Rect(rect.x + 3, rect.y + 4, rect.w, rect.h)
        pygame.draw.rect(surface, Colors.UI_SHADOW, shadow,
                         border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_PANEL, rect, border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, rect,
                         width=max(1, scale_ui(2)), border_radius=radius)

    def _draw_tabs(self, surface):
        mouse = self._safe_mouse()
        # Разделитель под полосой вкладок.
        line_y = getattr(self, "_tabs_line_y",
                         self._panel.y + scale_ui(54))
        line = pygame.Rect(self._panel.x + scale_ui(16), line_y,
                           self._panel.w - scale_ui(32), 1)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, line)

        for tab_id, rect, icon, label_key in self._tabs_rects:
            active = tab_id == self.tab
            hovered = rect.collidepoint(mouse)
            if active:
                # Активная вкладка — акцентное подчёркивание на разделителе.
                bar = pygame.Rect(rect.x + scale_ui(8), line_y - scale_ui(1),
                                  rect.w - scale_ui(16), scale_ui(3))
                pygame.draw.rect(surface, Colors.UI_ACCENT, bar,
                                 border_radius=scale_ui(2))
                text_color = Colors.UI_HIGHLIGHT
                icon_color = Colors.UI_HIGHLIGHT
            elif hovered:
                pygame.draw.rect(surface, Colors.UI_BUTTON, rect,
                                 border_radius=scale_ui(8))
                text_color = Colors.UI_TEXT
                icon_color = Colors.UI_TEXT
            else:
                text_color = Colors.UI_TEXT_DIM
                icon_color = Colors.UI_TEXT_DIM

            # Иконка + подпись по центру вкладки.
            icon_size = scale_ui(18)
            label = t(label_key)
            text_w = self.font_small.size(label)[0]
            total = icon_size + scale_ui(10) + text_w
            ix = rect.centerx - total // 2
            icon_img = get_lucide_icon(icon, icon_size, icon_color)
            if icon_img is not None:
                surface.blit(icon_img, (ix, rect.centery - icon_size // 2))
                tx = ix + icon_size + scale_ui(10)
            else:
                tx = ix
            draw_text(surface, label, tx, rect.centery,
                      self.font_small, text_color, anchor="midleft")

    def _safe_mouse(self):
        if self._inp is not None:
            return tuple(self._inp.mouse_screen)
        return pygame.mouse.get_pos()

    def _draw_content(self, surface):
        content = self._content
        mouse = self._safe_mouse()

        # Внутренней рамки/подложки нет — строки лежат прямо на панели.
        if self._content_height > content.h:
            # Полоса прокрутки
            track = pygame.Rect(content.right + max(2, scale_ui(3)),
                                content.y + scale_ui(4),
                                max(3, scale_ui(4)),
                                content.h - scale_ui(8))
            pygame.draw.rect(surface, Colors.UI_BORDER_DIM, track,
                             border_radius=track.w // 2)
            frac = min(1.0, content.h / max(1, self._content_height))
            thumb_h = max(scale_ui(16), int(track.h * frac))
            thumb_y = track.y + int((track.h - thumb_h) *
                                    (-self._scroll) / max(1, self._max_scroll))
            thumb = pygame.Rect(track.x, thumb_y, track.w, thumb_h)
            pygame.draw.rect(surface, Colors.UI_BORDER, thumb,
                             border_radius=thumb.w // 2)

        surface.set_clip(content)
        for row in self._rows:
            rect = self._row_screen_rect(row)
            if rect.bottom < content.y - 4 or rect.top > content.bottom + 4:
                continue
            # Подсветка — строго по текущей строке (раньше «унаследованная»
            # от предыдущей строки подсветка распространялась на все строки
            # ниже курсора).
            hovered = rect.collidepoint(mouse)
            kind = row["kind"]
            if kind == "header":
                self._render_header(surface, row, rect)
            elif kind == "slider":
                self._render_slider(surface, row, rect, hovered)
            elif kind == "toggle":
                self._render_toggle(surface, row, rect, hovered)
            elif kind == "dropdown":
                self._render_dropdown(surface, row, rect, hovered)
            elif kind == "action":
                self._render_action(surface, row, rect, hovered)
            elif kind == "keybind":
                self._render_keybind(surface, row, rect, hovered)
        surface.set_clip(None)

        # Открытый список — вне клипа (поверх строк)
        if (self._open_dropdown is not None
                and self._dd_layout is not None
                and self._modal is None
                and not (self._inp is not None and self._inp.capture_armed)):
            self._render_dropdown_popup(surface)

    def _row_icon(self, surface, row, rect, color):
        icon = row.get("icon")
        if callable(icon):
            icon = icon(self.game.settings.get(row.get("key"), False))
        if not icon:
            return
        size = scale_ui(17)
        image = get_lucide_icon(icon, size, color)
        if image is not None:
            surface.blit(image, (rect.x + scale_ui(10),
                                 rect.centery - size // 2))

    def _render_header(self, surface, row, rect):
        color = Colors.UI_ACCENT
        self._row_icon(surface, row, rect, color)
        draw_text(surface, t(row["label"]),
                  rect.x + scale_ui(34), rect.bottom - scale_ui(4),
                  self.font_small, color, anchor="bottomleft")

    def _render_slider(self, surface, row, rect, hovered):
        value = float(self.game.settings.get(row["key"], row["lo"]))
        color = Colors.UI_TEXT if (hovered or self._drag_row == row["id"]) \
            else Colors.UI_TEXT_DIM
        self._row_icon(surface, row, rect, color)
        draw_text(surface, t(row["label"]), rect.x + scale_ui(34),
                  rect.centery, self.font_small,
                  Colors.UI_TEXT if hovered else Colors.UI_TEXT,
                  anchor="midleft")

        track = self._slider_track(row, rect)
        # Заливка
        pygame.draw.rect(surface, Colors.UI_BG_LIGHT, track,
                         border_radius=track.h // 2)
        span = (value - row["lo"]) / max(1e-6, row["hi"] - row["lo"])
        span = max(0.0, min(1.0, span))
        fill_w = int(track.w * span)
        if fill_w > 2:
            fill = pygame.Rect(track.x, track.y, fill_w, track.h)
            pygame.draw.rect(surface, Colors.UI_HIGHLIGHT, fill,
                             border_radius=track.h // 2)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, track, width=1,
                         border_radius=track.h // 2)
        # Ручка
        handle_r = max(scale_ui(6), track.h // 2 + scale_ui(3))
        hx = track.x + fill_w
        pygame.draw.circle(surface, Colors.UI_TEXT, (hx, track.centery),
                           handle_r)
        pygame.draw.circle(surface, Colors.UI_BORDER_DIM,
                           (hx, track.centery), handle_r, 1)

        # Значение
        if row["fmt"] == "percent":
            text = f"{int(round(value * 100))}%"
        else:
            text = f"{value:.2f}"
        draw_text(surface, text, rect.right - scale_ui(8), rect.centery,
                  self.font_small, Colors.UI_HIGHLIGHT, anchor="midright")

    def _render_toggle(self, surface, row, rect, hovered):
        value = bool(self.game.settings.get(row["key"], False))
        if row.get("invert"):
            value = not value
        color = Colors.UI_TEXT if hovered else Colors.UI_TEXT
        self._row_icon(surface, row, rect,
                       Colors.UI_TEXT_DIM if not value else
                       (Colors.UI_HIGHLIGHT if not hovered else
                        Colors.UI_HIGHLIGHT))
        draw_text(surface, t(row["label"]), rect.x + scale_ui(34),
                  rect.centery, self.font_small, color, anchor="midleft")

        sw = scale_ui(42)
        sh = scale_ui(22)
        pill = pygame.Rect(rect.right - sw - scale_ui(4),
                           rect.centery - sh // 2, sw, sh)
        bg = Colors.UI_GREEN if value else Colors.UI_BG_LIGHT
        border = Colors.UI_GREEN if value else Colors.UI_BORDER_DIM
        pygame.draw.rect(surface, bg, pill, border_radius=sh // 2)
        pygame.draw.rect(surface, border, pill, width=1,
                         border_radius=sh // 2)
        knob_r = sh // 2 - scale_ui(3)
        kx = (pill.right - knob_r - scale_ui(4) if value
              else pill.x + knob_r + scale_ui(4))
        pygame.draw.circle(surface, Colors.UI_TEXT,
                           (kx, pill.centery), knob_r)

    def _dropdown_value_text(self, row):
        value = row["get"]()
        for opt_value, label in row["options"]:
            if opt_value == value:
                return _option_label(label)
        return t("settings_custom")

    def _render_dropdown(self, surface, row, rect, hovered):
        self._row_icon(surface, row, rect, Colors.UI_TEXT_DIM)
        draw_text(surface, t(row["label"]), rect.x + scale_ui(34),
                  rect.centery, self.font_small,
                  Colors.UI_TEXT if hovered else Colors.UI_TEXT,
                  anchor="midleft")

        dd_w = scale_ui(230)
        box = pygame.Rect(rect.right - dd_w - scale_ui(4),
                          rect.y + scale_ui(3), dd_w,
                          rect.h - scale_ui(6))
        open_ = self._open_dropdown == row["id"]
        bg = Colors.UI_BUTTON_HOVER if (hovered or open_) else Colors.UI_BUTTON
        border = Colors.UI_HIGHLIGHT if open_ else Colors.UI_BORDER_DIM
        pygame.draw.rect(surface, bg, box, border_radius=scale_ui(6))
        pygame.draw.rect(surface, border, box, width=1,
                         border_radius=scale_ui(6))

        text = self._dropdown_value_text(row)
        draw_text(surface, text, box.x + scale_ui(10), box.centery,
                  self.font_small, Colors.UI_TEXT, anchor="midleft")

        chevron = get_lucide_icon("chevron-down", scale_ui(14),
                                  Colors.UI_TEXT_DIM)
        if chevron is not None:
            if open_:
                chevron = pygame.transform.flip(chevron, False, True)
            surface.blit(chevron, (box.right - scale_ui(24),
                                   box.centery - chevron.get_height() // 2))

    def _render_dropdown_popup(self, surface):
        dd = self._dd_layout
        row = self._row_by_id(dd["row_id"])
        if row is None:
            return
        current = row["get"]()
        radius = scale_ui(8)
        # Тень
        shadow = pygame.Rect(dd["rect"].x + 2, dd["rect"].y + 3,
                             dd["rect"].w, dd["rect"].h)
        pygame.draw.rect(surface, Colors.UI_SHADOW, shadow,
                         border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_BUTTON, dd["rect"],
                         border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_HIGHLIGHT, dd["rect"],
                         width=max(1, scale_ui(2)), border_radius=radius)

        mouse = self._safe_mouse()
        for value, rect in dd["items"]:
            hovered = rect.collidepoint(mouse)
            selected = value == current
            if hovered or selected:
                pygame.draw.rect(surface, Colors.UI_BUTTON_HOVER, rect,
                                 border_radius=scale_ui(5))
            label = None
            for opt_value, opt_label in row["options"]:
                if opt_value == value:
                    label = _option_label(opt_label)
                    break
            if label is None:
                label = str(value)
            color = (Colors.UI_HIGHLIGHT if selected
                     else Colors.UI_TEXT if hovered
                     else Colors.UI_TEXT)
            draw_text(surface, label, rect.x + scale_ui(10), rect.centery,
                      self.font_small, color, anchor="midleft")
            if selected:
                check = get_lucide_icon("circle-check", scale_ui(14),
                                        Colors.UI_HIGHLIGHT)
                if check is not None:
                    surface.blit(check, (rect.right - scale_ui(20),
                                         rect.centery - check.get_height() // 2))

    def _render_action(self, surface, row, rect, hovered):
        self._row_icon(surface, row, rect, Colors.UI_TEXT_DIM)
        draw_text(surface, t(row["label"]), rect.x + scale_ui(34),
                  rect.centery, self.font_small, Colors.UI_TEXT,
                  anchor="midleft")

        dd_w = scale_ui(230)
        box = pygame.Rect(rect.right - dd_w - scale_ui(4),
                          rect.y + scale_ui(3), dd_w, rect.h - scale_ui(6))
        bg = Colors.UI_BUTTON_HOVER if hovered else Colors.UI_BUTTON
        border = Colors.UI_HIGHLIGHT if hovered else Colors.UI_BORDER_DIM
        pygame.draw.rect(surface, bg, box, border_radius=scale_ui(6))
        pygame.draw.rect(surface, border, box, width=1,
                         border_radius=scale_ui(6))
        draw_text(surface, row["get"](), box.x + scale_ui(10), box.centery,
                  self.font_small, Colors.UI_HIGHLIGHT, anchor="midleft")

    def _render_keybind(self, surface, row, rect, hovered):
        action = row["action"]
        inp = self._inp
        scancode = inp.binding_for(action) if inp is not None \
            else DEFAULT_KEYBINDS.get(action)
        capturing = (self._capture_action == action
                     and inp is not None and inp.capture_armed)

        color = Colors.UI_HIGHLIGHT if capturing else (
            Colors.UI_TEXT if hovered else Colors.UI_TEXT_DIM)
        self._row_icon(surface, row, rect, color)
        draw_text(surface, t(row["label"]), rect.x + scale_ui(34),
                  rect.centery, self.font_small,
                  Colors.UI_TEXT if hovered else Colors.UI_TEXT,
                  anchor="midleft")

        # Клавиша справа
        keycap = get_keycap(scancode, scale_ui(24)) if scancode else None
        if keycap is not None:
            kw = keycap.get_width() + scale_ui(12)
        else:
            name = scancode_display_name(scancode)
            kw = max(scale_ui(46), self.font_small.size(name)[0] + scale_ui(16))
        chip = pygame.Rect(rect.right - kw - scale_ui(4),
                           rect.y + scale_ui(2), kw,
                           rect.h - scale_ui(4))
        bg = Colors.UI_BUTTON_HOVER if (hovered or capturing) else \
            Colors.UI_BG_LIGHT
        border = Colors.UI_HIGHLIGHT if (hovered or capturing) else \
            Colors.UI_BORDER_DIM
        pygame.draw.rect(surface, bg, chip, border_radius=scale_ui(6))
        pygame.draw.rect(surface, border, chip, width=1,
                         border_radius=scale_ui(6))
        if keycap is not None:
            surface.blit(keycap, (chip.centerx - keycap.get_width() // 2,
                                  chip.centery - keycap.get_height() // 2))
        else:
            draw_text(surface, scancode_display_name(scancode),
                      chip.centerx, chip.centery, self.font_small,
                      Colors.UI_TEXT, anchor="center")

    def _draw_bottom_bar(self, surface):
        pad = scale_ui(14)
        y = self._btn_reset.centery
        # Разделительная линия над нижней панелью
        bottom_h = getattr(self, "_bottom_h", scale_ui(58))
        line = pygame.Rect(self._panel.x + pad,
                           self._panel.bottom - bottom_h + scale_ui(6),
                           self._panel.w - pad * 2, 1)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, line)

        self._draw_button(surface, self._btn_reset, t("settings_reset"),
                          "rotate-ccw")
        self._draw_button(surface, self._btn_back, t("settings_back"),
                          "arrow-left-right")
        if self._status and self._status_timer > 0:
            draw_text(surface, self._status, self._panel.centerx, y,
                      self.font_small, Colors.YELLOW_WARN, anchor="center")

    def _draw_button(self, surface, rect, label, icon):
        mouse = self._safe_mouse()
        hovered = rect.collidepoint(mouse)
        radius = scale_ui(8)
        shadow = pygame.Rect(rect.x + 2, rect.y + 3, rect.w, rect.h)
        pygame.draw.rect(surface, Colors.UI_SHADOW, shadow,
                         border_radius=radius)
        bg = Colors.UI_BUTTON_HOVER if hovered else Colors.UI_BUTTON
        border = Colors.UI_HIGHLIGHT if hovered else Colors.UI_BORDER_DIM
        pygame.draw.rect(surface, bg, rect, border_radius=radius)
        pygame.draw.rect(surface, border, rect, width=max(1, scale_ui(2)),
                         border_radius=radius)
        icon_size = scale_ui(16)
        image = get_lucide_icon(icon, icon_size,
                                Colors.UI_HIGHLIGHT if hovered
                                else Colors.UI_TEXT_DIM)
        text_x = rect.centerx
        if image is not None:
            total = icon_size + scale_ui(8) + self.font_small.size(label)[0]
            ix = rect.centerx - total // 2
            surface.blit(image, (ix, rect.centery - icon_size // 2))
            text_x = ix + icon_size + scale_ui(8)
        draw_text(surface, label, text_x, rect.centery, self.font_small,
                  Colors.UI_HIGHLIGHT if hovered else Colors.UI_TEXT,
                  anchor="midleft")

    def _draw_version(self, surface):
        draw_text(surface, f"{GAME_VERSION_LABEL} — Python + Pygame CE",
                  self._sw // 2, self._sh - scale_ui(34),
                  self.font_tiny, Colors.UI_TEXT_DIM, anchor="center")

    # ---- Модалки ----
    def _draw_modal_shade(self, surface):
        shade = pygame.Surface((self._sw, self._sh), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 150))
        surface.blit(shade, (0, 0))

    def _render_nickname_modal(self, surface):
        rects = self._modal_layout()
        self._draw_modal_shade(surface)
        box = rects["box"]
        self._draw_panel(surface, box)

        draw_text(surface, t("settings_nick_title"), box.centerx,
                  box.y + scale_ui(24), self.font_medium,
                  Colors.UI_HIGHLIGHT, anchor="center")

        field = rects["field"]
        active = (self._inp is not None and self._inp.text_input_active)
        pygame.draw.rect(surface, Colors.UI_BG_LIGHT, field,
                         border_radius=scale_ui(8))
        pygame.draw.rect(surface,
                         Colors.UI_HIGHLIGHT if active else Colors.UI_BORDER_DIM,
                         field, width=max(1, scale_ui(2)),
                         border_radius=scale_ui(8))
        buffer = ""
        if self._inp is not None and self._inp.text_input_active:
            buffer = self._inp.text_buffer
        if buffer:
            draw_text(surface, buffer[:20], field.x + scale_ui(12),
                      field.centery, self.font_medium, Colors.UI_TEXT,
                      anchor="midleft")
        else:
            # Плейсхолдер — текущий ник
            draw_text(surface, self.game.settings.get("nickname", "Engineer"),
                      field.x + scale_ui(12), field.centery,
                      self.font_medium, Colors.UI_TEXT_DIM, anchor="midleft")
        # Мигающая каретка
        if active and int(pygame.time.get_ticks() / 400) % 2 == 0:
            caret_x = field.x + scale_ui(12) + self.font_medium.size(buffer[:20])[0]
            if caret_x < field.right - scale_ui(6):
                pygame.draw.line(surface, Colors.UI_HIGHLIGHT,
                                 (caret_x + scale_ui(2), field.y + scale_ui(8)),
                                 (caret_x + scale_ui(2), field.bottom - scale_ui(8)),
                                 max(1, scale_ui(2)))

        draw_text(surface, t("settings_nick_hint"), box.centerx,
                  field.bottom + scale_ui(16), self.font_tiny,
                  Colors.UI_TEXT_DIM, anchor="center")

        self._draw_button(surface, rects["ok"], t("settings_nick_save"),
                          "circle-check")
        self._draw_button(surface, rects["cancel"], t("settings_back"),
                          "arrow-left-right")

    def _render_reset_modal(self, surface):
        rects = self._modal_layout()
        self._draw_modal_shade(surface)
        box = rects["box"]
        self._draw_panel(surface, box)

        draw_text(surface, t("reset_title"), box.centerx,
                  box.y + scale_ui(24), self.font_medium,
                  Colors.UI_HIGHLIGHT, anchor="center")
        draw_text(surface, t("reset_question"), box.centerx,
                  box.y + scale_ui(50), self.font_small,
                  Colors.UI_TEXT_DIM, anchor="center")

        tab_label = t(dict((tid, lbl) for tid, _ic, lbl in TABS)
                      .get(self.tab, self.tab))
        self._draw_button(surface, rects["all"], t("reset_all"), "trash-2")
        self._draw_button(surface, rects["tab"],
                          f"{t('reset_tab')}: {tab_label}", "rotate-ccw")
        self._draw_button(surface, rects["cancel"], t("reset_cancel"),
                          "arrow-left-right")

    def _render_capture_modal(self, surface):
        rects = self._capture_layout()
        self._draw_modal_shade(surface)
        box = rects["box"]
        self._draw_panel(surface, box)

        draw_text(surface, t("bind_capture_title"), box.centerx,
                  box.y + scale_ui(26), self.font_medium,
                  Colors.UI_HIGHLIGHT, anchor="center")
        if self._capture_action:
            draw_text(surface, t(KEYBIND_LABELS.get(self._capture_action,
                                                    self._capture_action)),
                      box.centerx, box.y + scale_ui(64),
                      self.font_medium, Colors.UI_TEXT, anchor="center")
        draw_text(surface, t("bind_capture_hint"), box.centerx,
                  box.y + scale_ui(104), self.font_small,
                  Colors.UI_TEXT_DIM, anchor="center")
        draw_text(surface, t("bind_capture_sub"), box.centerx,
                  box.bottom - scale_ui(34), self.font_tiny,
                  Colors.UI_TEXT_DIM, anchor="center")

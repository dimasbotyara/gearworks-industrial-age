"""
ui/menu.py — Главное меню, вложенные режимы игры и сетевое лобби.
Выбор ника, настройки графики/звука/оптимизации.

Вся раскладка динамическая: позиции считаются от РЕАЛЬНОГО размера
окна и UI_SCALE, поэтому интерфейс не «съезжает» на любом разрешении
(1280x720, 1920x1080, 2560x1440, полный экран и т.д.).
Стиль — тёплая палитра Gruvbox.

Экран настроек вынесен в ui/settings_screen.SettingsScreen и
используется также в меню паузы.
"""
import logging
import math
import os
import platform
import random
import subprocess
import time
import pygame
from config import Colors, GAME_VERSION_LABEL
from utils import draw_text, create_font, scale_ui
from renderer.lucide_icons import get_lucide_icon
from core.translations import t, set_language
from paths import resource_path
from ui.menu_backgrounds import (
    FADE_DURATION,
    build_background_cycle,
    draw_background,
    pick_starting_background,
    read_background_options,
    smoothstep,
)
from ui.settings_screen import SettingsScreen


logger = logging.getLogger("gearworks.ui.menu")

BUTTON_ICONS = {
    'play': 'arrow-right', 'singleplayer': 'factory', 'multiplayer': 'route',
    'new_world': 'plus', 'load': 'package-open', 'open_saves': 'folder-open',
    'create_world': 'package-plus', 'edit_world_name': 'keyboard',
    'edit_seed': 'sprout', 'toggle_cheats': 'shield-check',
    'settings': 'settings', 'quit': 'package-x',
    'back': 'arrow-left-right',
    'en': 'circle-check', 'ru': 'circle-check',
    'host': 'building-2', 'join': 'mouse-pointer-2',
    'edit_port': 'toolbox', 'start_host': 'zap',
    'edit_address': 'compass', 'connect': 'circle-check',
    'scan_lan': 'search', 'continue': 'circle-check',
    'main_menu': 'map',
}


class Button:
    """Кнопка UI (скруглённая, gruvbox)."""

    def __init__(self, text, action=None, font=None, icon=None):
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.text = text
        self.font = font
        self.action = action
        self.icon = icon or BUTTON_ICONS.get(action)
        self.hovered = False
        self.pressed = False

    def update(self, mouse_pos, mouse_clicked):
        self.hovered = self.rect.collidepoint(mouse_pos)
        if self.hovered and mouse_clicked:
            self.pressed = True
            return self.action
        self.pressed = False
        return None

    def render(self, surface):
        r = self.rect
        if r.w <= 0 or r.h <= 0:
            return
        radius = max(4, min(r.h // 4, scale_ui(10)))

        # Тень
        shadow = pygame.Rect(r.x + 2, r.y + 3, r.w, r.h)
        pygame.draw.rect(surface, Colors.UI_SHADOW, shadow, border_radius=radius)

        # Фон
        if self.pressed:
            color = Colors.UI_BUTTON_PRESS
            border = Colors.UI_HIGHLIGHT
        elif self.hovered:
            color = Colors.UI_BUTTON_HOVER
            border = Colors.UI_HIGHLIGHT
        else:
            color = Colors.UI_BUTTON
            border = Colors.UI_BORDER_DIM
        pygame.draw.rect(surface, color, r, border_radius=radius)
        pygame.draw.rect(surface, border, r, width=max(1, scale_ui(2)),
                         border_radius=radius)

        # Акцентная полоска слева при наведении
        if self.hovered or self.pressed:
            bar = pygame.Rect(r.x, r.y + scale_ui(6), max(2, scale_ui(4)),
                              r.h - scale_ui(12))
            pygame.draw.rect(surface, Colors.UI_ACCENT, bar,
                             border_radius=max(1, scale_ui(2)))

        text_color = Colors.UI_HIGHLIGHT if (self.hovered or self.pressed) else Colors.UI_TEXT
        ty = r.centery + (scale_ui(1) if self.pressed else 0)
        icon_size = max(14, min(scale_ui(22), r.h - scale_ui(12)))
        icon = (get_lucide_icon(
            self.icon, icon_size,
            Colors.UI_HIGHLIGHT if (self.hovered or self.pressed)
            else Colors.UI_TEXT_DIM,
        ) if self.icon else None)
        text_x = r.centerx
        if icon is not None:
            surface.blit(icon, (r.x + scale_ui(18),
                                r.centery - icon_size // 2 +
                                (scale_ui(1) if self.pressed else 0)))
        draw_text(surface, self.text, text_x, ty,
                  self.font, text_color, anchor="center")


class Slider:
    """Ползунок UI (gruvbox)."""

    def __init__(self, label, value=0.5, font=None, value_font=None):
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.label = label
        self.value = value
        self.font = font
        self.value_font = value_font or font
        self.dragging = False

    def update(self, mouse_pos, mouse_down, mouse_pressed):
        if mouse_pressed and self.rect.collidepoint(mouse_pos):
            self.dragging = True
        if not mouse_down:
            self.dragging = False
        if self.dragging and self.rect.w > 0:
            rel_x = mouse_pos[0] - self.rect.x
            self.value = max(0.0, min(1.0, rel_x / self.rect.w))

    def render(self, surface):
        r = self.rect
        if r.w <= 0 or r.h <= 0:
            return

        # Подпись слева, значение справа
        draw_text(surface, self.label,
                  r.x, r.y - scale_ui(22),
                  self.font, Colors.UI_TEXT)
        draw_text(surface, f"{int(self.value * 100)}%",
                  r.right, r.y - scale_ui(22),
                  self.value_font, Colors.UI_HIGHLIGHT, anchor="topright")

        # Трек
        radius = max(3, r.h // 2)
        pygame.draw.rect(surface, Colors.UI_BG_SOFT, r, border_radius=radius)
        fill_w = int(r.w * self.value)
        if fill_w > 1:
            fill_rect = pygame.Rect(r.x, r.y, fill_w, r.h)
            pygame.draw.rect(surface, Colors.UI_HIGHLIGHT, fill_rect,
                             border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, r, width=1,
                         border_radius=radius)

        # Ручка
        handle_r = max(scale_ui(6), r.h // 2 + scale_ui(3))
        handle_x = min(r.right - handle_r + 2, r.x + fill_w)
        pygame.draw.circle(surface, Colors.UI_TEXT,
                           (handle_x, r.centery), handle_r)
        pygame.draw.circle(surface, Colors.UI_BORDER_DIM,
                           (handle_x, r.centery), handle_r, 1)


class MainMenu:
    """Главное меню игры."""

    def __init__(self, game):
        self.game = game
        s = game.settings
        # Устанавливаем текущий язык
        set_language(s.get('language', 'en'))

        # Экран при старте
        if s.get('first_launch', False):
            self.screen = 'language_select'
        else:
            self.screen = 'main'

        self.refresh_fonts()

        # Кнопки создаются один раз, rect'ы выставляет _layout()
        self.buttons_main = [
            Button(t("menu_play"), 'play'),
            Button(t("menu_settings"), 'settings'),
            Button(t("menu_quit"), 'quit'),
        ]
        self.buttons_play = [
            Button(t("menu_singleplayer"), 'singleplayer'),
            Button(t("menu_multiplayer"), 'multiplayer'),
            Button(t("lobby_back"), 'back'),
        ]
        self.buttons_singleplayer = [
            Button(t("world_new"), 'new_world'),
            Button(t("menu_load"), 'load'),
            Button(t("world_open_folder"), 'open_saves'),
            Button(t("lobby_back"), 'back'),
        ]
        self.buttons_new_world = [
            Button('', 'edit_world_name'),
            Button('', 'edit_seed'),
            Button('', 'toggle_cheats'),
            Button(t("world_create"), 'create_world'),
            Button(t("lobby_back"), 'back'),
        ]
        self.buttons_saves = []
        self.new_world_name = str(s.get('last_world_name', 'New World'))
        self.new_world_seed_text = ''
        self.new_world_seed = None
        self.new_world_cheats = False
        self.selected_save_filename = None
        self.menu_status = ''
        self._world_editing = None
        self._world_edit_buffer = ''
        self.buttons_lang = [
            Button(t("lang_en"), 'en'),
            Button(t("lang_ru"), 'ru'),
        ]
        self.buttons_multiplayer = [
            Button(t("lobby_host"), 'host'),
            Button(t("lobby_join"), 'join'),
            Button(t("lobby_back"), 'back'),
        ]
        self.buttons_mp_host = [
            Button("", 'edit_port'),
            Button(t("lobby_start_host"), 'start_host'),
            Button(t("lobby_back"), 'back'),
        ]
        self.buttons_mp_join = [
            Button("", 'edit_address'),
            Button("", 'edit_port'),
            Button(t("lobby_connect"), 'connect'),
            Button(t("lobby_scan"), 'scan_lan'),
            Button(t("lobby_back"), 'back'),
        ]

        # Ник/лобби
        self.nickname = s.get('nickname', 'Engineer')
        self.mp_port = str(s.get('mp_port', 7777))
        self.mp_address = s.get('mp_address', '127.0.0.1')
        self.mp_status = ''
        self._mp_editing = None  # host_port | join_address | join_port
        self._mp_edit_buffer = ''

        # Экран настроек (вкладки, слайдеры, переназначение клавиш)
        self.settings_screen = SettingsScreen(game)

        # LAN discovery
        self._lan_scanner = None
        self._lan_hosts = []
        self._lan_scan_timer = 0.0

        # Автоматическая ротация фоновых сцен. Стартовая сцена выбирается
        # случайно, а дальше идёт «мешок» цикла: все сцены по одному разу
        # в случайном порядке, поэтому новые показываются раньше виденных.
        # Режим, набор сцен и интервал берутся из настроек (Графика →
        # «Фоны меню») и перечитываются на лету в _sync_background_options.
        self._bg_timer = 0.0
        self._bg_switch_timer = 0.0
        self._bg_rng = random.Random()
        self._bg_options = read_background_options(game.settings)
        if self._bg_options.mode == 'single':
            self._bg_current = self._bg_options.scene
        else:
            self._bg_current = pick_starting_background(
                self._bg_rng, scenes=self._bg_options.scenes,
            )
        self._bg_previous = None
        self._bg_deck = build_background_cycle(
            self._bg_current, rng=self._bg_rng,
            scenes=self._bg_options.scenes,
        )
        self._bg_from = None
        self._bg_transition_elapsed = 0.0
        self._bg_surface_size = None
        self._bg_from_surface = None
        self._bg_to_surface = None

        # Кэш раскладки
        self._layout_key = None
        self._sw, self._sh = self._screen_size()
        self._layout()

    def _screen_size(self):
        """Размер экрана: surface игры, иначе дисплей, иначе 1280x720."""
        surf = getattr(self.game, 'screen', None)
        if surf is not None:
            try:
                return surf.get_size()
            except Exception:
                pass
        disp = pygame.display.get_surface()
        if disp is not None:
            return disp.get_size()
        return 1280, 720

    # ================================================================
    # ШРИФТЫ И РАСКЛАДКА
    # ================================================================
    def refresh_fonts(self):
        """Пересоздать шрифты (вызывается при смене масштаба/размера)."""
        self.font_title = create_font(52, bold=True)
        self.font_large = create_font(34, bold=True)
        self.font_medium = create_font(20)
        self.font_small = create_font(15)
        self.font_tiny = create_font(12)
        for group in (self._all_buttons() if hasattr(self, 'buttons_main') else []):
            group.font = self.font_medium
        if hasattr(self, 'settings_screen'):
            self.settings_screen.refresh_fonts()

    def _all_buttons(self):
        return (self.buttons_main + self.buttons_play + self.buttons_singleplayer +
                self.buttons_new_world + self.buttons_saves + self.buttons_lang +
                self.buttons_multiplayer + self.buttons_mp_host + self.buttons_mp_join)

    def _layout(self):
        """Пересчитать позиции всех элементов от реального размера окна."""
        # Шрифты виджетов
        for b in self._all_buttons():
            b.font = self.font_medium

        sw = self._sw
        sh = self._sh
        cx = sw // 2

        # Кнопки
        btn_w = max(scale_ui(300), min(scale_ui(440), int(sw * 0.28)))
        btn_h = scale_ui(52)
        gap = scale_ui(12)

        def place_column(buttons, top, big=False):
            h = int(btn_h * 1.18) if big else btn_h
            y = top
            for b in buttons:
                b.rect = pygame.Rect(cx - btn_w // 2, y, btn_w, h)
                y += h + gap
            return y - gap

        # ---- Меню игры ----
        place_column(self.buttons_main, int(sh * 0.44))
        place_column(self.buttons_play, int(sh * 0.38))
        place_column(self.buttons_singleplayer, int(sh * 0.34))
        place_column(self.buttons_new_world, int(sh * 0.32))
        place_column(self.buttons_saves, int(sh * 0.30))

        # ---- Выбор языка ----
        lang_h = int(btn_h * 1.25)
        lang_top = int(sh * 0.42)
        y = lang_top
        for b in self.buttons_lang:
            b.rect = pygame.Rect(cx - btn_w // 2, y, btn_w, lang_h)
            y += lang_h + scale_ui(18)

        # ---- Мультиплеер ----
        place_column(self.buttons_multiplayer, int(sh * 0.36))
        place_column(self.buttons_mp_host, int(sh * 0.32))
        place_column(self.buttons_mp_join, int(sh * 0.28))

    def _ensure_layout(self, surface=None):
        """Пересчитать раскладку, если размер окна или масштаб изменились."""
        import config as config_module
        if surface is not None:
            sw, sh = surface.get_size()
        else:
            sw, sh = self._screen_size()
        key = (sw, sh, round(config_module.UI_SCALE, 3))
        if key != self._layout_key:
            self._layout_key = key
            self._sw, self._sh = sw, sh
            self.refresh_fonts()
            self._layout()

    # ================================================================
    # ВВОД
    # ================================================================
    def _parse_port(self, value: str):
        try:
            port = int((value or '').strip())
        except (TypeError, ValueError):
            return None
        if 1 <= port <= 65535:
            return port
        return None

    def handle_input(self, inp) -> str:
        self._ensure_layout()
        mouse_pos = inp.mouse_screen
        clicked = inp.mouse_left_pressed

        if self.screen == 'language_select':
            for btn in self.buttons_lang:
                result = btn.update(mouse_pos, clicked)
                if result:
                    self.game.settings['language'] = result
                    self.game.settings['first_launch'] = False
                    set_language(result)
                    self._update_texts()
                    self._apply_settings()
                    self.screen = 'main'
                    return None

        elif self.screen == 'main':
            for btn in self.buttons_main:
                result = btn.update(mouse_pos, clicked)
                if result == 'play':
                    self.screen = 'play'
                elif result == 'settings':
                    self.screen = 'settings'
                elif result:
                    return result

        elif self.screen == 'play':
            if inp.is_action('escape'):
                self.screen = 'main'
                return None
            for btn in self.buttons_play:
                result = btn.update(mouse_pos, clicked)
                if result == 'singleplayer':
                    self.screen = 'singleplayer'
                elif result == 'multiplayer':
                    self.mp_status = ''
                    self.screen = 'multiplayer'
                elif result == 'back':
                    self.screen = 'main'

        elif self.screen == 'singleplayer':
            if inp.is_action('escape'):
                self.screen = 'play'
                return None
            for btn in self.buttons_singleplayer:
                result = btn.update(mouse_pos, clicked)
                if result == 'new_world':
                    self.menu_status = ''
                    self.screen = 'new_world'
                elif result == 'load':
                    self._refresh_save_buttons()
                    self.screen = 'load'
                elif result == 'open_saves':
                    self._open_saves_folder()
                elif result == 'back':
                    self.screen = 'play'

        elif self.screen == 'new_world':
            if self._world_editing:
                if inp.is_action('text_cancel'):
                    self._world_editing = None
                    self._world_edit_buffer = ''
                    return None
                if inp.text_input_active:
                    max_length = 48 if self._world_editing == 'name' else 20
                    self._world_edit_buffer = str(inp.text_buffer)[:max_length]
                    inp.text_buffer = self._world_edit_buffer
                return None
            if inp.is_action('escape'):
                self.screen = 'singleplayer'
                return None
            for btn in self.buttons_new_world:
                result = btn.update(mouse_pos, clicked)
                if result == 'edit_world_name':
                    self._begin_world_edit('name', self.new_world_name, inp)
                elif result == 'edit_seed':
                    self._begin_world_edit('seed', self.new_world_seed_text, inp)
                elif result == 'toggle_cheats':
                    self.new_world_cheats = not self.new_world_cheats
                elif result == 'create_world':
                    if inp.text_input_active:
                        pending_text = getattr(inp, 'text_buffer', None)
                        inp.stop_text_input()
                        if pending_text is not None:
                            self._on_world_text(pending_text)
                    name = self.new_world_name.strip()
                    seed_text = self.new_world_seed_text.strip()
                    if not name:
                        self.menu_status = t('world_name_required')
                        return None
                    try:
                        seed = int(seed_text) if seed_text else None
                    except ValueError:
                        self.menu_status = t('world_seed_invalid')
                        return None
                    self.new_world_name = name[:48]
                    self.new_world_seed = seed
                    self.game.settings['last_world_name'] = self.new_world_name
                    self._apply_settings()
                    return 'start'
                elif result == 'back':
                    self.screen = 'singleplayer'

        elif self.screen == 'load':
            if inp.is_action('escape'):
                self.screen = 'singleplayer'
                return None
            for btn in self.buttons_saves:
                result = btn.update(mouse_pos, clicked)
                if result == 'back':
                    self.screen = 'singleplayer'
                elif result and result.startswith('save:'):
                    self.selected_save_filename = result[5:]
                    return 'load'

        elif self.screen == 'multiplayer':
            if inp.is_action('escape'):
                self.screen = 'play'
                return None
            for btn in self.buttons_multiplayer:
                result = btn.update(mouse_pos, clicked)
                if result == 'host':
                    self.mp_status = ''
                    self.screen = 'mp_host'
                elif result == 'join':
                    self.mp_status = t("lobby_scanning")
                    self.screen = 'mp_join'
                    self._start_lan_scan(restart=True)
                elif result == 'back':
                    self.screen = 'play'
            return None

        elif self.screen == 'mp_host':
            if self._handle_mp_text_overlay(inp):
                return None
            if inp.is_action('escape') and not inp.text_input_active:
                self.screen = 'multiplayer'
                return None
            for btn in self.buttons_mp_host:
                result = btn.update(mouse_pos, clicked)
                if result == 'edit_port':
                    self._begin_mp_edit('host_port', self.mp_port, inp)
                elif result == 'start_host':
                    port = self._parse_port(self.mp_port)
                    if port is None:
                        self.mp_status = t("lobby_invalid_port")
                        return None
                    self.mp_port = str(port)
                    self.game.settings['mp_port'] = port
                    self.game._mp_port = port
                    self._apply_settings()
                    self.mp_status = t("lobby_hosting").format(port=port)
                    return 'host_game'
                elif result == 'back':
                    self.screen = 'multiplayer'
            return None

        elif self.screen == 'mp_join':
            if self._handle_mp_text_overlay(inp):
                return None
            if inp.is_action('escape') and not inp.text_input_active:
                self._stop_lan_scan()
                self.screen = 'multiplayer'
                return None

            # Клик по найденному хосту
            clicked_host = self._lan_host_at(mouse_pos) if clicked else None
            if clicked_host:
                self.mp_address = str(clicked_host.get('ip', self.mp_address))
                self.mp_port = str(clicked_host.get('port', self.mp_port))
                name = clicked_host.get('name', 'Host')
                self.mp_status = f"{name} — {self.mp_address}:{self.mp_port}"
                return None

            for btn in self.buttons_mp_join:
                result = btn.update(mouse_pos, clicked)
                if result == 'edit_address':
                    self._begin_mp_edit('join_address', self.mp_address, inp)
                elif result == 'edit_port':
                    self._begin_mp_edit('join_port', self.mp_port, inp)
                elif result == 'connect':
                    port = self._parse_port(self.mp_port)
                    address = (self.mp_address or '').strip()
                    if not address:
                        self.mp_status = t("lobby_invalid_address")
                        return None
                    if port is None:
                        self.mp_status = t("lobby_invalid_port")
                        return None
                    self.mp_port = str(port)
                    self.mp_address = address
                    self.game.settings['mp_port'] = port
                    self.game.settings['mp_address'] = address
                    self.game._mp_address = address
                    self.game._mp_port = port
                    self._apply_settings()
                    self._stop_lan_scan()
                    self.mp_status = t("lobby_connecting")
                    return 'join_game'
                elif result == 'scan_lan':
                    self._start_lan_scan(restart=True)
                    self.mp_status = t("lobby_scanning")
                elif result == 'back':
                    self._stop_lan_scan()
                    self.screen = 'multiplayer'
            return None

        elif self.screen == 'settings':
            result = self.settings_screen.handle_input(inp)
            if result == 'back':
                self.screen = 'main'
            return None

    def _begin_world_edit(self, field, value, inp):
        self._world_editing = field
        self._world_edit_buffer = str(value or '')
        inp.start_text_input(self._world_edit_buffer, self._on_world_text)

    def _on_world_text(self, text):
        if self._world_editing == 'name':
            self.new_world_name = (text or '').strip()[:48]
        elif self._world_editing == 'seed':
            self.new_world_seed_text = (text or '').strip()[:20]
        self._world_editing = None
        self._world_edit_buffer = ''

    def _refresh_save_buttons(self):
        from save.save_system import SaveSystem
        try:
            saves = SaveSystem().get_save_list()
        except OSError:
            logger.warning("Could not list world saves.", exc_info=True)
            saves = []
        self.buttons_saves = [
            Button(f"{entry.get('name') or entry['filename']}  ·  "
                   f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(entry['modified']))}",
                   f"save:{entry['filename']}")
            for entry in saves[:5]
        ]
        self.buttons_saves.append(Button(t('lobby_back'), 'back'))
        self._layout_key = None
        self._ensure_layout()

    def _open_saves_folder(self):
        from paths import saves_path
        path = saves_path()
        try:
            path.mkdir(parents=True, exist_ok=True)
            if platform.system() == 'Windows':
                os.startfile(str(path))
            elif platform.system() == 'Darwin':
                subprocess.Popen(['open', str(path)])
            else:
                subprocess.Popen(['xdg-open', str(path)])
            self.menu_status = t('world_folder_opened')
        except (OSError, AttributeError) as exc:
            logger.warning("Could not open saves folder '%s': %s", path, exc)
            self.menu_status = t('world_folder_error')

    def _begin_mp_edit(self, field, value, inp):
        self._mp_editing = field
        self._mp_edit_buffer = str(value or '')
        inp.start_text_input(self._mp_edit_buffer, self._on_mp_text)

    def _handle_mp_text_overlay(self, inp):
        if not self._mp_editing:
            return False
        if inp.is_action('text_cancel'):
            self._mp_editing = None
            self._mp_edit_buffer = ''
            return True
        if inp.text_input_active:
            max_length = 255 if self._mp_editing == 'join_address' else 5
            self._mp_edit_buffer = str(inp.text_buffer)[:max_length]
            inp.text_buffer = self._mp_edit_buffer
        return True

    def _on_mp_text(self, text):
        value = (text or '').strip()
        if self._mp_editing in ('host_port', 'join_port'):
            self.mp_port = value
        elif self._mp_editing == 'join_address':
            self.mp_address = value
        self._mp_editing = None
        self._mp_edit_buffer = ''

    def _update_texts(self):
        self.buttons_main[0].text = t("menu_play")
        self.buttons_main[1].text = t("menu_settings")
        self.buttons_main[2].text = t("menu_quit")
        self.buttons_play[0].text = t("menu_singleplayer")
        self.buttons_play[1].text = t("menu_multiplayer")
        self.buttons_play[2].text = t("lobby_back")
        self.buttons_singleplayer[0].text = t("world_new")
        self.buttons_singleplayer[1].text = t("menu_load")
        self.buttons_singleplayer[2].text = t("world_open_folder")
        self.buttons_singleplayer[3].text = t("lobby_back")
        self.buttons_new_world[3].text = t("world_create")
        self.buttons_new_world[4].text = t("lobby_back")
        self.buttons_lang[0].text = t("lang_en")
        self.buttons_lang[1].text = t("lang_ru")
        self.buttons_multiplayer[0].text = t("lobby_host")
        self.buttons_multiplayer[1].text = t("lobby_join")
        self.buttons_multiplayer[2].text = t("lobby_back")
        self.buttons_mp_host[1].text = t("lobby_start_host")
        self.buttons_mp_host[2].text = t("lobby_back")
        self.buttons_mp_join[2].text = t("lobby_connect")
        self.buttons_mp_join[3].text = t("lobby_scan")
        self.buttons_mp_join[4].text = t("lobby_back")

    def _start_lan_scan(self, restart=False):
        from network.discovery import LanScanner
        if restart:
            self._stop_lan_scan()
        if self._lan_scanner is None:
            try:
                self._lan_scanner = LanScanner()
                self._lan_scanner.start()
            except Exception as exc:
                logger.warning("Could not start the LAN game scanner: %s", exc)
                self._lan_scanner = None
        self._lan_scan_timer = 0.0
        self._refresh_lan_hosts()

    def _stop_lan_scan(self):
        if self._lan_scanner:
            try:
                self._lan_scanner.stop()
            except Exception:
                pass
        self._lan_scanner = None
        self._lan_hosts = []
        self._lan_scan_timer = 0.0

    def _refresh_lan_hosts(self):
        if self._lan_scanner:
            try:
                self._lan_hosts = self._lan_scanner.get_hosts()
            except Exception:
                self._lan_hosts = []
        else:
            self._lan_hosts = []

    def _lan_host_rects(self):
        """Прямоугольники найденных LAN-хостов (под кнопками Join)."""
        rects = []
        w = max(scale_ui(420), min(scale_ui(560), int(self._sw * 0.32)))
        h = scale_ui(30)
        x = self._sw // 2 - w // 2
        y = self.buttons_mp_join[-1].rect.bottom + scale_ui(26)
        for host in self._lan_hosts[:4]:
            rects.append((pygame.Rect(x, y, w, h), host))
            y += h + scale_ui(6)
        return rects

    def _lan_host_at(self, pos):
        if self.screen != 'mp_join':
            return None
        for rect, host in self._lan_host_rects():
            if rect.collidepoint(pos):
                return host
        return None

    def _apply_settings(self):
        """Синхронизировать локальное состояние лобби/ника и сохранить.

        Значения самих настроек (громкость, графика и т.д.) применяются
        экраном настроек сразу при изменении; здесь остаётся только то,
        что живёт в локальных полях меню.
        """
        s = self.game.settings
        s['nickname'] = self.nickname
        s['mp_port'] = self._parse_port(self.mp_port) or 7777
        s['mp_address'] = self.mp_address
        sound = getattr(self.game, 'sound', None)
        if sound is not None:
            sound.update_volumes(s)
        manager = getattr(self.game, 'settings_manager', None)
        if manager is not None:
            try:
                manager.save(s)
            except Exception:
                logger.warning("Could not save settings from the menu.",
                               exc_info=True)

    def _switch_background_to(self, index):
        """Плавно перевести фон на ``index`` (с кроссфейдом из текущего)."""
        if index == self._bg_current:
            return
        self._bg_previous = self._bg_current
        self._bg_from = self._bg_current
        self._bg_current = index
        self._bg_transition_elapsed = 0.0

    def _start_next_background(self):
        """Выбрать следующую сцену; переключение доступно только таймеру."""
        allowed = self._bg_options.scenes
        if not allowed or self._bg_options.mode != 'random':
            return
        if not self._bg_deck:
            # Цикл закончился: перемешиваем новый, не начиная его со сцены,
            # которая только что была на экране.
            self._bg_deck = build_background_cycle(
                self._bg_current, recent=(self._bg_previous,),
                rng=self._bg_rng, scenes=allowed,
            )
        if not self._bg_deck:
            return
        next_index = self._bg_deck.pop(0)
        self._switch_background_to(next_index)

    def _sync_background_options(self):
        """Перечитать настройки фонов и мягко применить изменения."""
        options = read_background_options(self.game.settings)
        if options == self._bg_options:
            return
        self._bg_options = options
        self._bg_switch_timer = 0.0
        if options.mode == 'single':
            # Один выбранный фон: ротация выключена.
            self._bg_deck = []
            self._switch_background_to(options.scene)
            return
        if not options.scenes:
            # Ничего не выбрано — чёрный фон, кроссфейд не нужен.
            self._bg_deck = []
            self._bg_from = None
            self._bg_transition_elapsed = 0.0
            return
        # Набор сцен для рандома мог измениться: начинаем новый цикл.
        if self._bg_current not in options.scenes:
            self._switch_background_to(pick_starting_background(
                self._bg_rng, scenes=options.scenes,
            ))
        self._bg_deck = build_background_cycle(
            self._bg_current, recent=(self._bg_previous,),
            rng=self._bg_rng, scenes=options.scenes,
        )

    def current_background(self):
        """Текущая фоновая сцена и её время — для экрана загрузки мира.

        Возвращает ``None``, если выбран «чёрный» фон: тогда экран загрузки
        остаётся со своей тёмной подложкой.
        """
        if self._bg_options.blank:
            return None
        return self._bg_current, self._bg_timer

    def advance_background(self, dt):
        """Продвинуть анимацию фонов, не трогая остальной интерфейс меню."""
        self._update_backgrounds(dt)

    def _advance_fade(self, step):
        """Досчитать кроссфейд между сценами."""
        if self._bg_from is None:
            return
        self._bg_transition_elapsed += step
        if self._bg_transition_elapsed >= FADE_DURATION:
            self._bg_from = None
            self._bg_transition_elapsed = 0.0

    def _update_backgrounds(self, dt):
        """Продвинуть анимацию и переключать сцены по интервалу из настроек."""
        dt = max(0.0, float(dt))
        self._sync_background_options()
        self._bg_timer += dt

        # Одиночный фон и «чёрный» вариант не ротируются — только анимация.
        if self._bg_options.mode != 'random' or not self._bg_options.scenes:
            self._advance_fade(dt)
            return

        interval = self._bg_options.interval
        remaining = dt

        # Обрабатываем и большие dt без пропуска периода ротации.
        while remaining > 1e-9:
            until_switch = max(0.0, interval - self._bg_switch_timer)
            step = min(remaining, until_switch)
            self._bg_switch_timer += step
            remaining -= step

            self._advance_fade(step)

            if self._bg_switch_timer >= interval - 1e-9:
                self._bg_switch_timer = 0.0
                self._start_next_background()

    def update(self, dt):
        self._update_backgrounds(dt)
        if hasattr(self, 'settings_screen'):
            self.settings_screen.update(dt)
        if self.screen == 'mp_join' and self._lan_scanner:
            self._lan_scan_timer += dt
            if self._lan_scan_timer >= 1.0:
                self._lan_scan_timer = 0.0
                self._refresh_lan_hosts()

    # ================================================================
    # РЕНДЕР
    # ================================================================
    def render(self, surface):
        self._ensure_layout(surface)
        surface.fill(Colors.UI_BG)

        # Анимированный фон меню (ротация не управляется вводом).
        self._draw_background(surface)

        if self.screen == 'main':
            self._render_main(surface)
        elif self.screen == 'play':
            self._render_button_screen(surface, t('menu_play'), self.buttons_play)
        elif self.screen == 'singleplayer':
            self._render_singleplayer(surface)
        elif self.screen == 'new_world':
            self._render_new_world(surface)
        elif self.screen == 'load':
            self._render_load(surface)
        elif self.screen == 'settings':
            self._render_settings(surface)
        elif self.screen == 'language_select':
            self._render_language_select(surface)
        elif self.screen == 'multiplayer':
            self._render_multiplayer(surface)
        elif self.screen == 'mp_host':
            self._render_mp_host(surface)
        elif self.screen == 'mp_join':
            self._render_mp_join(surface)

        if self.screen == 'new_world' and self._world_editing:
            self._render_world_input_overlay(surface)
        elif self.screen in ('mp_host', 'mp_join') and self._mp_editing:
            self._render_mp_input_overlay(surface)

    def _draw_background(self, surface):
        """Нарисовать текущий фон и, если нужно, плавный кроссфейд."""
        sw, sh = surface.get_size()
        # Рандом включён, но ни одна сцена не выбрана — просто чёрный фон.
        if self._bg_options.blank:
            surface.fill((0, 0, 0))
            return
        if self._bg_from is None:
            draw_background(surface, self._bg_current, self._bg_timer, sw, sh)
            return

        size = (sw, sh)
        if self._bg_surface_size != size:
            self._bg_from_surface = pygame.Surface(size)
            self._bg_to_surface = pygame.Surface(size)
            self._bg_surface_size = size

        draw_background(self._bg_from_surface, self._bg_from,
                        self._bg_timer, sw, sh)
        draw_background(self._bg_to_surface, self._bg_current,
                        self._bg_timer, sw, sh)
        progress = smoothstep(self._bg_transition_elapsed / FADE_DURATION)
        self._bg_from_surface.set_alpha(None)
        self._bg_to_surface.set_alpha(None)
        surface.blit(self._bg_from_surface, (0, 0))
        self._bg_to_surface.set_alpha(int(255 * progress))
        surface.blit(self._bg_to_surface, (0, 0))
        self._bg_to_surface.set_alpha(None)

    # ---- Общие элементы ----
    def _draw_panel(self, surface, rect):
        """Панель с тенью и рамкой."""
        radius = scale_ui(12)
        shadow = pygame.Rect(rect.x + 3, rect.y + 4, rect.w, rect.h)
        pygame.draw.rect(surface, Colors.UI_SHADOW, shadow, border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_PANEL, rect, border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, rect,
                         width=max(1, scale_ui(2)), border_radius=radius)

    def _draw_title(self, surface, title, subtitle=None):
        sw, sh = self._sw, self._sh
        y = int(sh * 0.11)
        draw_text(surface, title, sw // 2, y,
                  self.font_large, Colors.UI_HIGHLIGHT, anchor="center")
        # Акцентная линия под заголовком
        line_w = scale_ui(140)
        line_y = y + scale_ui(38)
        pygame.draw.rect(surface, Colors.UI_ACCENT,
                         (sw // 2 - line_w // 2, line_y, line_w, max(2, scale_ui(3))),
                         border_radius=scale_ui(2))
        if subtitle:
            draw_text(surface, subtitle, sw // 2, line_y + scale_ui(14),
                      self.font_small, Colors.UI_TEXT_DIM, anchor="center")

    def _draw_version(self, surface):
        draw_text(surface, f"{GAME_VERSION_LABEL} — Python + Pygame CE",
                  self._sw // 2, self._sh - scale_ui(42),
                  self.font_tiny, Colors.UI_TEXT_DIM, anchor="center")

    # ---- Экраны ----
    def _render_main(self, surface):
        sw, sh = self._sw, self._sh

        # Логотип
        draw_text(surface, "Gearworks", sw // 2, int(sh * 0.10),
                  self.font_title, Colors.UI_HIGHLIGHT, anchor="center")
        draw_text(surface, "Industrial Age", sw // 2, int(sh * 0.10) + scale_ui(62),
                  self.font_medium, Colors.UI_TEXT_DIM, anchor="center")

        # Акцентная линия
        line_w = scale_ui(180)
        ly = int(sh * 0.10) + scale_ui(96)
        pygame.draw.rect(surface, Colors.UI_ACCENT,
                         (sw // 2 - line_w // 2, ly, line_w, max(2, scale_ui(3))),
                         border_radius=scale_ui(2))

        # Ник в «чипе»
        nick_y = ly + scale_ui(26)
        nick_surf_w = max(scale_ui(120), self.font_small.size(self.nickname)[0] + scale_ui(28))
        chip = pygame.Rect(sw // 2 - nick_surf_w // 2, nick_y,
                           nick_surf_w, scale_ui(30))
        pygame.draw.rect(surface, Colors.UI_BG_LIGHT, chip,
                         border_radius=scale_ui(15))
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, chip, width=1,
                         border_radius=scale_ui(15))
        draw_text(surface, self.nickname, chip.centerx, chip.centery,
                  self.font_small, Colors.UI_ACCENT, anchor="center")

        # Панель с кнопками
        first = self.buttons_main[0].rect
        last = self.buttons_main[-1].rect
        pad = scale_ui(18)
        panel = pygame.Rect(first.x - pad, first.y - pad,
                            first.w + pad * 2,
                            last.bottom - first.y + pad * 2)
        self._draw_panel(surface, panel)

        for btn in self.buttons_main:
            btn.render(surface)

        self._draw_version(surface)

    def _render_button_screen(self, surface, title, buttons):
        self._draw_title(surface, title)
        first, last = buttons[0].rect, buttons[-1].rect
        pad = scale_ui(20)
        panel = pygame.Rect(first.x - pad, first.y - pad,
                            first.w + pad * 2,
                            last.bottom - first.y + pad * 2)
        self._draw_panel(surface, panel)
        for button in buttons:
            button.render(surface)
        self._draw_version(surface)

    def _render_singleplayer(self, surface):
        self._render_button_screen(surface, t('menu_singleplayer'),
                                   self.buttons_singleplayer)
        if self.menu_status:
            draw_text(surface, self.menu_status, self._sw // 2,
                      self._sh - scale_ui(78), self.font_small,
                      Colors.YELLOW_WARN, anchor='center')

    def _render_new_world(self, surface):
        self._draw_title(surface, t('world_new'))
        self.buttons_new_world[0].text = (
            f"{t('world_name')}: {self.new_world_name or t('world_name_placeholder')}"
        )
        self.buttons_new_world[1].text = (
            f"{t('world_seed')}: {self.new_world_seed_text or t('world_seed_random')}"
        )
        cheats_state = t('settings_on') if self.new_world_cheats else t('settings_off')
        self.buttons_new_world[2].text = f"{t('world_cheats')}: {cheats_state}"
        first, last = self.buttons_new_world[0].rect, self.buttons_new_world[-1].rect
        pad = scale_ui(20)
        panel = pygame.Rect(first.x - pad, first.y - pad,
                            first.w + pad * 2,
                            last.bottom - first.y + pad * 2)
        self._draw_panel(surface, panel)
        for button in self.buttons_new_world:
            button.render(surface)
        draw_text(surface, t('world_edit_hint'), self._sw // 2,
                  panel.bottom + scale_ui(18), self.font_small,
                  Colors.UI_TEXT_DIM, anchor='center')
        if self.menu_status:
            draw_text(surface, self.menu_status, self._sw // 2,
                      panel.bottom + scale_ui(44), self.font_small,
                      Colors.YELLOW_WARN, anchor='center')
        self._draw_version(surface)

    def _render_world_input_overlay(self, surface):
        is_name = self._world_editing == 'name'
        self._render_text_input_overlay(
            surface,
            t('world_input_name_title' if is_name
              else 'world_input_seed_title'),
            t('world_input_name_placeholder' if is_name
              else 'world_input_seed_placeholder'),
            self._world_edit_buffer,
        )

    def _render_mp_input_overlay(self, surface):
        is_address = self._mp_editing == 'join_address'
        self._render_text_input_overlay(
            surface,
            t('lobby_address_input_title' if is_address
              else 'lobby_port_input_title'),
            t('lobby_address_input_placeholder' if is_address
              else 'lobby_port_input_placeholder'),
            self._mp_edit_buffer,
        )

    def _render_text_input_overlay(self, surface, title, placeholder, text):
        """Show the active menu text input as a focused, modal text field."""
        sw, sh = surface.get_size()
        dim = pygame.Surface((sw, sh), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 178))
        surface.blit(dim, (0, 0))

        margin = scale_ui(20)
        panel_w = min(max(scale_ui(320), int(sw * 0.82)), sw - margin * 2)
        panel_h = scale_ui(224)
        panel = pygame.Rect((sw - panel_w) // 2, (sh - panel_h) // 2,
                            panel_w, panel_h)
        self._draw_panel(surface, panel)

        draw_text(surface, title, panel.centerx, panel.y + scale_ui(34),
                  self.font_medium, Colors.UI_HIGHLIGHT, anchor='center')

        field = pygame.Rect(panel.x + scale_ui(26), panel.y + scale_ui(66),
                            panel.w - scale_ui(52), scale_ui(58))
        pygame.draw.rect(surface, Colors.UI_BG_SOFT, field,
                         border_radius=scale_ui(8))
        pygame.draw.rect(surface, Colors.UI_HIGHLIGHT, field,
                         width=max(1, scale_ui(2)),
                         border_radius=scale_ui(8))

        shown_text = text or placeholder
        available_width = field.w - scale_ui(34)
        while shown_text and self.font_medium.size(shown_text)[0] > available_width:
            shown_text = shown_text[1:]
        text_color = Colors.UI_TEXT if text else Colors.UI_TEXT_DIM
        text_x = field.x + scale_ui(16)
        draw_text(surface, shown_text, text_x, field.centery, self.font_medium,
                  text_color, anchor='midleft')
        if int(self._bg_timer * 2) % 2 == 0:
            caret_x = (min(field.right - scale_ui(12),
                           text_x + self.font_medium.size(shown_text)[0] + scale_ui(3))
                       if text else text_x)
            pygame.draw.line(surface, Colors.UI_ACCENT,
                             (caret_x, field.y + scale_ui(14)),
                             (caret_x, field.bottom - scale_ui(14)),
                             max(1, scale_ui(2)))
        try:
            pygame.key.set_text_input_rect(field)
        except Exception:
            # Text-input placement is only a hint for IME candidate windows.
            pass

        draw_text(surface, t('world_input_hint'), panel.centerx,
                  field.bottom + scale_ui(26), self.font_small,
                  Colors.UI_TEXT_DIM, anchor='center')

    def _render_load(self, surface):
        self._draw_title(surface, t('menu_load'))
        first, last = self.buttons_saves[0].rect, self.buttons_saves[-1].rect
        pad = scale_ui(20)
        panel = pygame.Rect(first.x - pad, first.y - pad,
                            first.w + pad * 2,
                            last.bottom - first.y + pad * 2)
        self._draw_panel(surface, panel)
        for button in self.buttons_saves:
            button.render(surface)
        if len(self.buttons_saves) == 1:
            draw_text(surface, t('world_no_saves'), self._sw // 2,
                      first.y - scale_ui(38), self.font_small,
                      Colors.UI_TEXT_DIM, anchor='center')
        self._draw_version(surface)

    def _render_settings(self, surface):
        """Экран настроек — общий компонент с меню паузы."""
        self.settings_screen.render(surface)

    def _render_language_select(self, surface):
        sw, sh = self._sw, self._sh

        draw_text(surface, t("lang_select_title"), sw // 2, int(sh * 0.18),
                  self.font_large, Colors.UI_HIGHLIGHT, anchor="center")

        line_w = scale_ui(160)
        ly = int(sh * 0.18) + scale_ui(50)
        pygame.draw.rect(surface, Colors.UI_ACCENT,
                         (sw // 2 - line_w // 2, ly, line_w, max(2, scale_ui(3))),
                         border_radius=scale_ui(2))

        draw_text(surface, "Choose your language", sw // 2, ly + scale_ui(18),
                  self.font_small, Colors.UI_TEXT_DIM, anchor="center")

        # Панель с кнопками
        first = self.buttons_lang[0].rect
        last = self.buttons_lang[-1].rect
        pad = scale_ui(22)
        panel = pygame.Rect(first.x - pad, first.y - pad,
                            first.w + pad * 2,
                            last.bottom - first.y + pad * 2)
        self._draw_panel(surface, panel)

        for btn in self.buttons_lang:
            btn.render(surface)
            flag = self._get_flag_icon(btn.action)
            if flag is not None:
                fx = btn.rect.x + scale_ui(16)
                fy = btn.rect.centery - flag.get_height() // 2
                surface.blit(flag, (fx, fy))

        self._draw_version(surface)

    def _get_flag_icon(self, lang_code: str):
        """Загрузить и закешировать пиксельную иконку флага для кнопки языка."""
        w, h = max(1, scale_ui(30)), max(1, scale_ui(21))
        key = (lang_code, w, h)
        if not hasattr(self, '_flag_cache'):
            self._flag_cache = {}
        if key not in self._flag_cache:
            path = resource_path(f'assets/icons/flags/{lang_code}.png')
            try:
                raw = pygame.image.load(str(path)).convert_alpha()
                self._flag_cache[key] = pygame.transform.scale(raw, (w, h))
            except Exception as exc:
                logger.warning("Failed to load flag icon %s: %s", path, exc)
                self._flag_cache[key] = None
        return self._flag_cache[key]

    def _render_multiplayer(self, surface):
        sw, sh = self._sw, self._sh
        self._draw_title(surface, t("lobby_title"),
                         f"{t('settings_nickname')}: {self.nickname}")

        first = self.buttons_multiplayer[0].rect
        last = self.buttons_multiplayer[-1].rect
        pad = scale_ui(20)
        panel = pygame.Rect(first.x - pad, first.y - pad,
                            first.w + pad * 2,
                            last.bottom - first.y + pad * 2)
        self._draw_panel(surface, panel)

        for btn in self.buttons_multiplayer:
            btn.render(surface)

        if self.mp_status:
            draw_text(surface, self.mp_status, sw // 2, sh - scale_ui(90),
                      self.font_small, Colors.YELLOW_WARN, anchor="center")
        self._draw_version(surface)

    def _render_mp_host(self, surface):
        sw, sh = self._sw, self._sh
        self._draw_title(surface, t("lobby_host"),
                         f"{t('settings_nickname')}: {self.nickname}")

        self.buttons_mp_host[0].text = f"{t('lobby_port')}: {self.mp_port}"

        first = self.buttons_mp_host[0].rect
        last = self.buttons_mp_host[-1].rect
        pad = scale_ui(20)
        panel = pygame.Rect(first.x - pad, first.y - pad,
                            first.w + pad * 2,
                            last.bottom - first.y + pad * 2)
        self._draw_panel(surface, panel)

        for btn in self.buttons_mp_host:
            btn.render(surface)

        if self.mp_status:
            draw_text(surface, self.mp_status, sw // 2,
                      panel.bottom + scale_ui(26),
                      self.font_small, Colors.YELLOW_WARN, anchor="center")
        self._draw_version(surface)

    def _render_mp_join(self, surface):
        sw, sh = self._sw, self._sh
        self._draw_title(surface, t("lobby_join"),
                         f"{t('settings_nickname')}: {self.nickname}")

        self.buttons_mp_join[0].text = f"{t('lobby_address')}: {self.mp_address}"
        self.buttons_mp_join[1].text = f"{t('lobby_port')}: {self.mp_port}"

        first = self.buttons_mp_join[0].rect
        last = self.buttons_mp_join[-1].rect
        pad = scale_ui(20)
        panel = pygame.Rect(first.x - pad, first.y - pad,
                            first.w + pad * 2,
                            last.bottom - first.y + pad * 2)
        self._draw_panel(surface, panel)

        for btn in self.buttons_mp_join:
            btn.render(surface)

        # Найденные хосты в LAN
        host_rects = self._lan_host_rects()
        status_y = sh - scale_ui(90)
        if host_rects:
            draw_text(surface, "LAN:", sw // 2, host_rects[0][0].y - scale_ui(24),
                      self.font_small, Colors.UI_TEXT_DIM, anchor="center")
            for rect, host in host_rects:
                hovered = rect.collidepoint(pygame.mouse.get_pos())
                color = Colors.UI_BUTTON_HOVER if hovered else Colors.UI_BG_LIGHT
                pygame.draw.rect(surface, color, rect, border_radius=scale_ui(6))
                pygame.draw.rect(surface,
                                 Colors.UI_HIGHLIGHT if hovered else Colors.UI_BORDER_DIM,
                                 rect, width=1, border_radius=scale_ui(6))
                label = f"{host.get('name', 'Host')}  {host.get('ip')}:{host.get('port')}  ({host.get('players', 0)})"
                icon = get_lucide_icon(
                    'circle-check' if hovered else 'circle-dot',
                    scale_ui(16), Colors.UI_HIGHLIGHT if hovered
                    else Colors.UI_TEXT_DIM,
                )
                if icon is not None:
                    surface.blit(icon, (rect.x + scale_ui(8),
                                        rect.centery - icon.get_height() // 2))
                draw_text(surface, label, rect.centerx + scale_ui(7), rect.centery,
                          self.font_small, Colors.UI_TEXT, anchor="center")
            status_y = host_rects[-1][0].bottom + scale_ui(20)
        elif self._lan_scanner:
            # Показываем "нет хостов" только если статус не "Scanning..."
            if self.mp_status != t("lobby_scanning"):
                draw_text(surface, t("lobby_no_hosts"),
                          sw // 2, panel.bottom + scale_ui(26),
                          self.font_small, Colors.UI_TEXT_DIM, anchor="center")

        if self.mp_status:
            draw_text(surface, self.mp_status, sw // 2, status_y,
                      self.font_small, Colors.YELLOW_WARN, anchor="center")
        self._draw_version(surface)

"""
core/game.py — Главный игровой цикл, управление состояниями.
Связывает все системы воедино.
"""
import logging
import math
import pygame
from config import (
    TILE_SIZE, Direction, ItemType,
    BUILDING_SIZES, Colors, BUILDING_MINE_TIMES, PLAYER_BUILD_RANGE,
    PLAYER_MINING_RANGE, COLONY_MANUAL_MINE_SECONDS
)
from core.camera import Camera
from core.input_manager import InputManager
from core.sound_manager import SoundManager
from entities.player import Player
from entities.dropped_items import DroppedItemManager, PICKUP_RADIUS
from entities.building_inventory import building_dismantle_contents
from entities.vehicles import VehicleManager, Car, Tank
from world.grid import Grid
from world.world_gen import WorldGenerator
from world.trees import TreeManager
from world.pollution import PollutionSystem
from systems.power_grid import (
    PowerGrid, SmallPowerPole, BigPowerPole, Substation
)
from systems.fluid_system import FluidSystem
from systems.combat import CombatSystem
from systems.biters import ParasiteManager
from systems.demolition import CooperativeDemolition, DemolitionSession
from systems.research import ResearchSystem
from systems.crafting import CraftingSystem
from buildings.conveyor import Conveyor, Splitter
from buildings.inserter import Inserter
from buildings.drill import DrillBurner, DrillElectric
from buildings.furnace import FurnaceStone, FurnaceElectric
from buildings.assembler import Assembler
from buildings.storage import Storage
from buildings.pipes import Pipe
from buildings.water_pump import WaterPump
from buildings.boiler import Boiler
from buildings.steam_turbine import SteamTurbine
from buildings.oil_buildings import Pumpjack, Refinery, ChemicalPlant
from buildings.lab import Lab
from buildings.walls import Wall
from buildings.turrets import GunTurret, LaserTurret, FlameTurret
from buildings.rails import Rail, TrainStation
from buildings.rocket_silo import RocketSilo
from utils import draw_text, create_font, draw_progress_bar, scale_ui, distance_tile
from core.translations import t, set_language


logger = logging.getLogger("gearworks.game")


class GameState:
    MENU = "menu"
    PLAYING = "playing"
    PAUSED = "paused"
    INVENTORY = "inventory"
    RESEARCH = "research"
    VICTORY = "victory"
    LOADING = "loading"


# Маппинг item_type -> класс здания
BUILDING_CLASSES = {
    ItemType.CONVEYOR: lambda tx, ty, r: Conveyor(tx, ty, r, fast=False),
    ItemType.CONVEYOR_FAST: lambda tx, ty, r: Conveyor(tx, ty, r, fast=True),
    ItemType.SPLITTER: lambda tx, ty, r: Splitter(tx, ty, r),
    ItemType.INSERTER: lambda tx, ty, r: Inserter(tx, ty, r, is_filter=False),
    ItemType.FILTER_INSERTER: lambda tx, ty, r: Inserter(tx, ty, r, is_filter=True),
    ItemType.DRILL_BURNER: lambda tx, ty, r: DrillBurner(tx, ty, r),
    ItemType.DRILL_ELECTRIC: lambda tx, ty, r: DrillElectric(tx, ty, r),
    ItemType.FURNACE_STONE: lambda tx, ty, r: FurnaceStone(tx, ty, r),
    ItemType.FURNACE_ELECTRIC: lambda tx, ty, r: FurnaceElectric(tx, ty, r),
    ItemType.ASSEMBLER: lambda tx, ty, r: Assembler(tx, ty, r),
    ItemType.STORAGE: lambda tx, ty, r: Storage(tx, ty, r),
    ItemType.PIPE: lambda tx, ty, r: Pipe(tx, ty, r),
    ItemType.WATER_PUMP: lambda tx, ty, r: WaterPump(tx, ty, r),
    ItemType.BOILER: lambda tx, ty, r: Boiler(tx, ty, r),
    ItemType.STEAM_TURBINE: lambda tx, ty, r: SteamTurbine(tx, ty, r),
    ItemType.PUMPJACK: lambda tx, ty, r: Pumpjack(tx, ty, r),
    ItemType.REFINERY: lambda tx, ty, r: Refinery(tx, ty, r),
    ItemType.CHEMICAL_PLANT: lambda tx, ty, r: ChemicalPlant(tx, ty, r),
    ItemType.LAB: lambda tx, ty, r: Lab(tx, ty, r),
    ItemType.WALL: lambda tx, ty, r: Wall(tx, ty, r),
    ItemType.TURRET_GUN: lambda tx, ty, r: GunTurret(tx, ty, r),
    ItemType.TURRET_LASER: lambda tx, ty, r: LaserTurret(tx, ty, r),
    ItemType.TURRET_FLAME: lambda tx, ty, r: FlameTurret(tx, ty, r),
    ItemType.POWER_POLE_SMALL: lambda tx, ty, r: SmallPowerPole(tx, ty, r),
    ItemType.POWER_POLE_BIG: lambda tx, ty, r: BigPowerPole(tx, ty, r),
    ItemType.SUBSTATION: lambda tx, ty, r: Substation(tx, ty, r),
    ItemType.RAIL: lambda tx, ty, r: Rail(tx, ty, r),
    ItemType.TRAIN_STATION: lambda tx, ty, r: TrainStation(tx, ty, r),
    ItemType.ROCKET_SILO: lambda tx, ty, r: RocketSilo(tx, ty, r),
}


class Game:
    """
    Главный класс игры. Управляет состояниями, обновлением и рендером.
    """

    def __init__(self, screen, clock, settings, settings_manager):
        self.screen = screen
        self.clock = clock
        self.settings = settings
        self.settings_manager = settings_manager

        # Состояние
        self.state = GameState.MENU
        self.running = True
        self.debug_mode = False

        # Внутриигровая консоль и читы.
        # Читы привязаны к миру/сохранению, а не к игре целиком.
        self._console = None
        self.cheats_enabled = False
        self.cheats_banner_timer = 0.0   # 5-секундная плашка над инвентарём
        self.session_time = 0.0
        self.show_fps = False
        self.show_minimap = True
        self.muted = False
        self._mute_restore_volume = None

        # Ввод
        self.input = InputManager()

        # Звук
        self.sound = SoundManager(settings)

        # Камера
        self.camera = Camera(screen.get_width(), screen.get_height())

        # Шрифты
        self.font_large = create_font(32, bold=True)
        self.font_medium = create_font(20)
        self.font_small = create_font(14)
        self.font_tiny = create_font(11)

        # Загрузка (прогресс фоновой генерации)
        self._loading_progress = 0.0
        self._loading_message = ""
        self._loading_done = False
        self._loading_error = None

        # Мир (инициализируется при старте игры)
        self.grid = None
        self.player = None
        self.tree_manager = None
        self.pollution = None
        self.power_grid = None
        self.fluid_system = None
        self.combat = None
        self.biters = None
        self.research = None
        self.crafting = None
        self.vehicles = None
        self.dropped_items = DroppedItemManager()

        # Ракетная шахта
        self.rocket_silo = None

        # Сеть (мультиплеер)
        self.network_client = None
        self.network_server = None
        # Stable client profile IDs map to their last server-synced inventories.
        self.multiplayer_inventories = {}
        self._pending_multiplayer = None  # ('host', port) | ('join', host, port)

        # UI модули (ленивая инициализация)
        self._menu = None
        self._hud = None
        self._inventory_ui = None
        self._building_ui = None
        self._minimap = None
        self._chat = None
        self._world_renderer = None

        # Пауза: отдельный кликабельный экран поверх игрового мира.
        # Меню паузы не зависит от горячих клавиш — мышью доступны
        # продолжение, настройки, главное меню и выход из приложения.
        self._pause_screen = 'main'
        self._pause_buttons = None
        self._pause_settings_buttons = None
        self._pause_sliders = None

        # Метаданные мира
        self.world_meta = None

        # Состояние строительства
        self.last_built_tile = None
        self.last_demolished_tile = None

        # Shared manual deconstruction. A session belongs to the target, not
        # one player, so joining/leaving workers never resets its progress.
        self.demolition = CooperativeDemolition()
        self._local_demolition_key = None
        self._demolish_target = None  # compatibility/UI view of local session
        self._demolish_progress = 0.0
        self._demolish_total = 0.0
        self._demolition_heartbeat_timer = 0.0
        self._demolition_network_started = False
        self._demolition_events = []  # host -> websocket sync loop

        # Последний размер окна до перехода в полный экран
        self._windowed_size = (screen.get_width(), screen.get_height())

        # Таймеры обновлений
        self._building_update_timer = 0.0
        self._building_update_interval = 0.1
        self._turret_scan_timer = 0.0
        self._turret_scan_interval = 0.3
        logger.debug(
            "Game core ready (display=%sx%s, fullscreen=%s).",
            screen.get_width(), screen.get_height(),
            bool(settings.get('fullscreen', False)),
        )

    # ================================================================
    # ЛЕНИВЫЕ СВОЙСТВА UI
    # ================================================================
    @property
    def menu(self):
        if self._menu is None:
            from ui.menu import MainMenu
            self._menu = MainMenu(self)
        return self._menu

    @property
    def hud(self):
        if self._hud is None:
            from ui.hud import HUD
            self._hud = HUD(self)
        return self._hud

    @property
    def inventory_ui(self):
        if self._inventory_ui is None:
            from ui.inventory_ui import InventoryUI
            self._inventory_ui = InventoryUI(self)
        return self._inventory_ui

    @property
    def building_ui(self):
        if self._building_ui is None:
            from ui.building_ui import BuildingUI
            self._building_ui = BuildingUI(self)
        return self._building_ui

    @property
    def minimap(self):
        if self._minimap is None:
            from ui.minimap import Minimap
            self._minimap = Minimap(self)
        return self._minimap

    @property
    def chat(self):
        if self._chat is None:
            from ui.chat import Chat
            self._chat = Chat(self)
        return self._chat

    @property
    def world_renderer(self):
        if self._world_renderer is None:
            from renderer.renderer import WorldRenderer
            self._world_renderer = WorldRenderer(self)
        return self._world_renderer

    @property
    def console(self):
        if self._console is None:
            from ui.game_console import GameConsole
            self._console = GameConsole(self)
        return self._console

    # ================================================================
    # ЧИТЫ (per-world / per-save)
    # ================================================================
    def set_cheats_state(self, enabled: bool, show_banner: bool = True):
        """
        Установить состояние читов для текущего мира.

        show_banner=True показывает 5-секундную плашку над инвентарём
        (при активации). При загрузке/синхронизации мира плашка не
        показывается — остаётся только индикатор в меню паузы.
        """
        enabled = bool(enabled)
        changed = enabled and not self.cheats_enabled
        self.cheats_enabled = enabled
        if enabled and show_banner and (changed or self.cheats_banner_timer <= 0):
            self.cheats_banner_timer = 5.0
        if not enabled:
            self.cheats_banner_timer = 0.0
        if changed:
            logger.info("Cheats enabled for the current world/save.")

    def enable_cheats(self):
        """Активировать читы и уведомить всех игроков (мультиплеер)."""
        if self.cheats_enabled:
            return False
        self.set_cheats_state(True, show_banner=True)
        # В мультиплеере плашка появляется у ВСЕХ игроков.
        if self.network_server:
            from network.protocol import make_cheats_state
            self.network_server.queue_broadcast(
                make_cheats_state('host', True))
        elif self.network_client and getattr(self.network_client,
                                             'connected', False):
            self.network_client.send_cheats_state(True)
        return True

    def reset_cheats_state(self):
        """Сброс читов (новый мир / пересоздание мира)."""
        self.cheats_enabled = False
        self.cheats_banner_timer = 0.0

    # ================================================================
    # ДИСПЛЕЙ / ШРИФТЫ
    # ================================================================
    def _apply_display_mode(self):
        """
        Пересоздать дисплей согласно настройкам.
        Полный экран — всегда нативное разрешение монитора, чтобы
        интерфейс не «ехал» и масштабировался корректно.
        """
        import config as config_module

        if self.settings.get('fullscreen', False):
            try:
                w, h = pygame.display.get_desktop_sizes()[0]
            except Exception:
                w, h = self._windowed_size
            flags = pygame.FULLSCREEN
        else:
            w, h = self._windowed_size
            flags = pygame.RESIZABLE

        self.screen = pygame.display.set_mode(
            (w, h), flags,
            vsync=1 if self.settings.get('vsync', True) else 0,
        )

        sw, sh = self.screen.get_size()
        config_module.UI_SCALE = config_module.calculate_ui_scale(sw, sh)
        from utils import _font_cache
        _font_cache.clear()
        self._refresh_fonts()
        self.camera.on_resize(sw, sh)

        self.settings['screen_width'] = sw
        self.settings['screen_height'] = sh
        self.settings_manager.save(self.settings)
        logger.info(
            "Display mode changed to %s (%sx%s, UI scale %.2fx).",
            "fullscreen" if self.settings.get('fullscreen') else "windowed",
            sw, sh, config_module.UI_SCALE,
        )

    def _refresh_fonts(self):
        """Пересоздать шрифты после смены масштаба UI."""
        self.font_large = create_font(32, bold=True)
        self.font_medium = create_font(20)
        self.font_small = create_font(14)
        self.font_tiny = create_font(11)
        for ui in (self._hud, self._inventory_ui, self._building_ui,
                   self._minimap, self._chat, self._console):
            refresh = getattr(ui, 'refresh_fonts', None)
            if callable(refresh):
                refresh()
        if self._menu is not None:
            self._menu.refresh_fonts()
        if self._world_renderer is not None:
            refresh = getattr(self._world_renderer.building_renderer,
                              'refresh_fonts', None)
            if callable(refresh):
                refresh()

    # ================================================================
    # МЕНЮ ПАУЗЫ
    # ================================================================
    def _ensure_pause_ui(self):
        """Создать и разложить кнопки паузы.

        Кнопки используют тот же стиль, что и главное меню, но сами
        являются частью Game: возврат в игру не теряет текущий мир.
        """
        from ui.menu import Button, Slider

        if self._pause_buttons is None:
            self._pause_buttons = [
                Button(t("pause_continue"), 'continue', self.font_medium),
                Button(t("pause_settings"), 'settings', self.font_medium),
                Button(t("pause_main_menu"), 'main_menu', self.font_medium),
                Button(t("pause_quit"), 'quit', self.font_medium),
            ]
        if self._pause_sliders is None:
            self._pause_sliders = [
                Slider(t("settings_master_vol"),
                       self.settings.get('master_volume', 0.7),
                       self.font_small),
                Slider(t("settings_music_vol"),
                       self.settings.get('music_volume', 0.5),
                       self.font_small),
                Slider(t("settings_sfx_vol"),
                       self.settings.get('sfx_volume', 0.8),
                       self.font_small),
                Slider(t("settings_particles"),
                       self.settings.get('particle_density', 1.0),
                       self.font_small),
            ]
        if self._pause_settings_buttons is None:
            self._pause_settings_buttons = [
                Button('', 'toggle_lang', self.font_medium),
                Button('', 'toggle_lowq', self.font_medium),
                Button(t("settings_back"), 'back', self.font_medium),
            ]

        sw, sh = self.screen.get_size()
        btn_w = max(scale_ui(300), min(scale_ui(440), int(sw * 0.30)))
        btn_h = scale_ui(50)
        gap = scale_ui(12)
        cx = sw // 2

        def place(buttons, top, height=btn_h, spacing=gap):
            y = top
            for button in buttons:
                button.font = self.font_medium
                button.rect = pygame.Rect(cx - btn_w // 2, y,
                                          btn_w, height)
                y += height + spacing

        place(self._pause_buttons, int(sh * 0.30))

        # Настройки паузы используют реальные текущие значения и тот же
        # Slider, что и главное меню.
        slider_w = max(scale_ui(320), min(scale_ui(480), int(sw * 0.34)))
        slider_h = scale_ui(14)
        slider_x = cx - slider_w // 2
        row_h = scale_ui(58)
        slider_top = int(sh * 0.22)
        for i, slider in enumerate(self._pause_sliders):
            slider.font = self.font_small
            slider.value_font = self.font_small
            slider.label = (
                t(("settings_master_vol", "settings_music_vol",
                   "settings_sfx_vol", "settings_particles")[i])
            )
            slider.rect = pygame.Rect(slider_x, slider_top + i * row_h,
                                      slider_w, slider_h)

        settings_top = slider_top + len(self._pause_sliders) * row_h + scale_ui(10)
        place(self._pause_settings_buttons, settings_top,
              height=scale_ui(46), spacing=scale_ui(10))

        # Переводим надписи при смене языка без пересоздания UI.
        self._pause_buttons[0].text = t("pause_continue")
        self._pause_buttons[1].text = t("pause_settings")
        self._pause_buttons[2].text = t("pause_main_menu")
        self._pause_buttons[3].text = t("pause_quit")
        self._pause_settings_buttons[0].text = (
            f"{t('settings_language')}: "
            f"{t('lang_' + self.settings.get('language', 'en'))}"
        )
        low_q = t("settings_on") if self.settings.get('low_quality_mode', False) else t("settings_off")
        self._pause_settings_buttons[1].text = (
            f"{t('settings_low_quality')}: {low_q}"
        )
        self._pause_settings_buttons[2].text = t("settings_back")

    def _apply_pause_settings(self):
        """Сохранить значения, изменённые в настройках паузы."""
        if self._pause_sliders is None:
            return
        self.settings['master_volume'] = self._pause_sliders[0].value
        self.settings['music_volume'] = self._pause_sliders[1].value
        self.settings['sfx_volume'] = self._pause_sliders[2].value
        self.settings['particle_density'] = self._pause_sliders[3].value
        self.sound.update_volumes(self.settings)
        if self._world_renderer is not None:
            self._world_renderer.particles.density = self.settings.get(
                'particle_density', 1.0
            )
        self.settings_manager.save(self.settings)

    def _handle_pause_input(self) -> str:
        """Обработать мышь/клавиатуру в меню паузы."""
        self._ensure_pause_ui()
        clicked = self.input.mouse_left_pressed
        mouse_pos = self.input.mouse_screen

        if self._pause_screen == 'main':
            for button in self._pause_buttons:
                result = button.update(mouse_pos, clicked)
                if result == 'continue':
                    self._pause_screen = 'main'
                    self.state = GameState.PLAYING
                    return None
                if result == 'settings':
                    self._pause_screen = 'settings'
                    return None
                if result == 'main_menu':
                    self._apply_pause_settings()
                    self.disconnect_network()
                    self._pause_screen = 'main'
                    self.menu.screen = 'main'
                    self.state = GameState.MENU
                    return None
                if result == 'quit':
                    self._apply_pause_settings()
                    self.disconnect_network()
                    return 'quit'
        else:
            for slider in self._pause_sliders:
                slider.update(mouse_pos, self.input.mouse_left, clicked)
            for button in self._pause_settings_buttons:
                result = button.update(mouse_pos, clicked)
                if result == 'toggle_lang':
                    language = self.settings.get('language', 'en')
                    language = 'ru' if language == 'en' else 'en'
                    self.settings['language'] = language
                    set_language(language)
                    if self._menu is not None:
                        self._menu._update_texts()
                elif result == 'toggle_lowq':
                    value = not self.settings.get('low_quality_mode', False)
                    self.settings['low_quality_mode'] = value
                    if self.grid is not None:
                        self.grid.low_quality = value
                elif result == 'back':
                    self._apply_pause_settings()
                    self._pause_screen = 'main'
        return None

    # ================================================================
    # ОБРАБОТКА СОБЫТИЙ
    # ================================================================
    def handle_events(self, events) -> bool:
        """Обработка событий. Возвращает False для выхода."""
        console_open = self._console is not None and self._console.visible
        self.input.update(
            events,
            self.camera if (self.state == GameState.PLAYING
                            and not console_open
                            and not (self._building_ui and self._building_ui.visible))
            else None
        )

        # Переключение полноэкранного режима
        if self.input.is_action('fullscreen'):
            if not self.settings.get('fullscreen', False):
                self._windowed_size = self.screen.get_size()
            self.settings['fullscreen'] = not self.settings.get('fullscreen', False)
            self._apply_display_mode()

        # ---- Игровая консоль («~» / F10) ----
        if self.input.is_action('console_toggle') and self.state in (
                GameState.PLAYING, GameState.PAUSED):
            self.console.toggle()
            return True
        if self.console.visible:
            self.console.handle_input()
            return True

        # Обработка по состояниям
        if self.state == GameState.MENU:
            result = self.menu.handle_input(self.input)
            if result == 'quit':
                return False
            elif result == 'start':
                self._pending_multiplayer = None
                self.disconnect_network()
                self.start_new_game()
            elif result == 'load':
                self._pending_multiplayer = None
                self.disconnect_network()
                self.load_game()
            elif result == 'host_game':
                port = int(getattr(self, '_mp_port', self.settings.get('mp_port', 7777)))
                self._pending_multiplayer = ('host', port)
                self.start_new_game()
            elif result == 'join_game':
                host = str(getattr(self, '_mp_address', self.settings.get('mp_address', '127.0.0.1')))
                port = int(getattr(self, '_mp_port', self.settings.get('mp_port', 7777)))
                self._pending_multiplayer = ('join', host, port)
                self.start_new_game()

        elif self.state == GameState.PLAYING:
            self._handle_playing_input()

        elif self.state == GameState.PAUSED:
            if self.input.is_action('escape'):
                if self._pause_screen == 'settings':
                    self._apply_pause_settings()
                    self._pause_screen = 'main'
                else:
                    self.state = GameState.PLAYING
            elif self.input.is_action('quicksave'):
                self.save_game("quicksave.json")
            elif self.input.is_action('quickload'):
                self.load_game("quicksave.json")
            else:
                if self._handle_pause_input() == 'quit':
                    return False

        elif self.state == GameState.INVENTORY:
            hotbar = self.input.get_action('hotbar')
            if hotbar is not None:
                self._handle_hotbar(hotbar)
            if self.input.is_action('drop_item'):
                if not self._drop_cursor_item(self.player):
                    self._drop_selected_item()
            if self.input.is_action('escape') or self.input.is_action('inventory'):
                self._close_inventory()
            else:
                self.inventory_ui.handle_input(self.input, self.player)

        elif self.state == GameState.VICTORY:
            if self.input.is_action('escape'):
                self.state = GameState.PLAYING  # Песочница

        return True

    def _spawn_world_drop(self, item_type, count, x=None, y=None):
        """Place a stack in front of the player so it can be picked back up."""
        if count <= 0 or not item_type or not self.player:
            return 0
        if self.dropped_items is None:
            self.dropped_items = DroppedItemManager()
        angle = getattr(self.player, 'angle', 0.0)
        if x is None:
            x = self.player.x + math.cos(angle) * 48
        if y is None:
            y = self.player.y + math.sin(angle) * 48
        return self.dropped_items.drop(item_type, count, x, y)

    def _building_drop_position(self, building):
        """Place contents near a demolished building without instant repickup."""
        x, y = building.get_center_world()
        if self.player:
            dx, dy = x - self.player.x, y - self.player.y
            length = math.hypot(dx, dy)
            if length < PICKUP_RADIUS + 12:
                angle = (math.atan2(dy, dx) if length > 0.001
                         else getattr(self.player, 'angle', 0.0))
                x = self.player.x + math.cos(angle) * (PICKUP_RADIUS + 12)
                y = self.player.y + math.sin(angle) * (PICKUP_RADIUS + 12)
        return float(x), float(y)

    def _spawn_building_drop_contents(self, contents, position):
        if not contents:
            return
        x, y = position
        for item_type, count in contents:
            self._spawn_world_drop(item_type, count, x, y)

    def _drop_building_contents(self, building, contents=None,
                                position=None):
        """Snapshot and spill all recoverable item buffers before removal."""
        contents = (building_dismantle_contents(building)
                    if contents is None else contents)
        position = (self._building_drop_position(building)
                    if position is None else position)
        self._spawn_building_drop_contents(contents, position)
        return contents, position

    def _sync_hotbar_selection(self):
        """Re-derive the selected item from its physical inventory slot."""
        if not self.player:
            return None
        item_type = self.player.sync_hotbar_selection()
        if (self.input.build_item and
                self.input.build_item != item_type):
            self.input.cancel_building()
        return item_type

    def _drop_cursor_item(self, player=None) -> bool:
        player = player or self.player
        cursor = getattr(player, 'cursor_stack', None) if player else None
        if cursor is None or cursor.is_empty():
            return False
        self._spawn_world_drop(cursor.item_type, cursor.count)
        cursor.clear()
        if self.sound:
            self.sound.play('ui_click')
        return True

    def _drop_selected_item(self) -> bool:
        """Drop one item from the selected physical quickbar stack."""
        if not self.player:
            return False
        index = getattr(self.player, 'selected_hotbar_slot', -1)
        if not 0 <= index < min(9, self.player.inventory.size):
            return False
        slot = self.player.inventory.slots[index]
        if slot.is_empty():
            self._sync_hotbar_selection()
            return False
        item_type = slot.item_type
        if slot.remove(1) != 1:
            return False
        self._sync_hotbar_selection()
        self._spawn_world_drop(item_type, 1)
        if self.sound:
            self.sound.play('ui_click')
        return True

    def _close_inventory(self):
        """Closing with a stack on the cursor explicitly drops that stack."""
        self._drop_cursor_item(self.player)
        self.state = GameState.PLAYING

    def _handle_playing_input(self):
        """Обработка ввода в игровом режиме."""
        inp = self.input

        # ESC — Пауза или отмена
        if inp.is_action('escape'):
            if inp.build_item:
                inp.cancel_building()
            elif self.building_ui.visible:
                self.building_ui.close()
            else:
                self._pause_screen = 'main'
                self.state = GameState.PAUSED

        # A building panel is modal: clicks and the wheel belong to the panel,
        # not construction, mining, or camera zoom underneath it.
        if self.building_ui.visible:
            if inp.is_action('interact'):
                self.building_ui.close()
                return
            self.building_ui.handle_input(inp)
            return
        if inp.is_action('escape'):
            return

        # HUD clicks are handled before world clicks so a hotbar slot never
        # accidentally opens a building underneath it.
        hotbar_clicked = self.hud.handle_input(inp)

        # Инвентарь (I) или взаимодействие (E)
        if inp.is_action('inventory'):
            if not self.player.in_vehicle:
                self.state = GameState.INVENTORY
                return

        if inp.is_action('interact'):
            if self.player.in_vehicle:
                self.player.exit_vehicle()
            else:
                vehicle = self.vehicles.get_vehicle_at(
                    self.player.x, self.player.y, 50
                )
                if vehicle:
                    self.player.enter_vehicle(vehicle)
                else:
                    tx, ty = inp.mouse_tile
                    building = self.grid.get_building_at(tx, ty)
                    if building:
                        if self._building_in_interaction_range(building):
                            self.building_ui.open(building)
                        else:
                            self.sound.play('ui_error')
                        return
                    self.state = GameState.INVENTORY
                    return

        # Left-clicking a reachable building opens its item panel, just like E.
        if (inp.mouse_left_pressed and not hotbar_clicked and
                not inp.build_item and not self.player.in_vehicle):
            tx, ty = inp.mouse_tile
            building = self.grid.get_building_at(tx, ty)
            if building:
                if self._building_in_interaction_range(building):
                    self.building_ui.open(building)
                else:
                    self.sound.play('ui_error')
                return

        # Z drops one item from the selected real quickbar slot in the world.
        if inp.is_action('drop_item'):
            self._drop_selected_item()

        # Чат (Enter в мультиплеере)
        if inp.is_action('enter'):
            if self.network_client and self.network_client.connected:
                self.chat.open(inp)

        # Поворот R (уже обработан в InputManager, просто для звука)
        if inp.is_action('rotate') and inp.build_item:
            pass

        # Пипетка Q selects a building only when it occupies a physical
        # quickbar slot, keeping all item selection tied to the first nine.
        if inp.is_action('pipette'):
            tx, ty = inp.mouse_tile
            building = self.grid.get_building_at(tx, ty)
            if building:
                slot = self.player.inventory.get_first_slot_with(
                    building.item_type
                )
                if 0 <= slot < 9:
                    self.player.selected_hotbar_slot = -1
                    self._handle_hotbar(slot)

        hotbar = inp.get_action('hotbar')
        if hotbar is not None:
            self._handle_hotbar(hotbar)

        selected = self.player.selected_item
        if inp.is_action('shoot') and (
                self.player.in_vehicle or
                self.player.weapon in (ItemType.PISTOL, ItemType.RIFLE)):
            self._handle_shooting(temporary=not bool(self.player.in_vehicle))
        elif inp.mouse_left and not inp.build_item and not hotbar_clicked:
            if self.player.in_vehicle:
                if inp.mouse_left_pressed:
                    self._handle_shooting()
            elif selected in (ItemType.PISTOL, ItemType.RIFLE):
                # Pistols fire once per click; rifles keep firing while held.
                if inp.mouse_left_pressed or selected == ItemType.RIFLE:
                    self._handle_shooting()
            elif selected in (ItemType.AXE, ItemType.PICKAXE):
                self._handle_natural_mining(
                    is_drag=not inp.mouse_left_pressed
                )

        # ЛКМ — постройка (включая drag-to-build)
        if inp.mouse_left and inp.build_item and not hotbar_clicked:
            is_drag = not inp.mouse_left_pressed
            self._handle_build(is_drag=is_drag)
        elif not inp.mouse_left or hotbar_clicked:
            self.last_built_tile = None

        # ПКМ в режиме строительства — отмена выбора здания
        if inp.build_item and inp.mouse_right_pressed:
            inp.cancel_building()
            self.sound.play('ui_click')
            return

        # ПКМ — снос / добыча; ЛКМ с выбранным инструментом добывает природу.
        if inp.mouse_right:
            is_drag = not inp.mouse_right_pressed
            self._handle_right_click(is_drag=is_drag)
        elif (inp.mouse_left and not inp.build_item and not hotbar_clicked and
              selected in (ItemType.AXE, ItemType.PICKAXE)):
            self._cancel_demolish()
            self.last_demolished_tile = None
        else:
            if getattr(self, 'player', None) and getattr(self.player, 'mining_target', None):
                self.player.stop_mining()
            self._cancel_demolish()
            self.last_demolished_tile = None

        # Tab — переключение дебага
        if inp.is_action('debug'):
            self.debug_mode = not self.debug_mode

        # Быстрое сохранение / загрузка
        if inp.is_action('quicksave'):
            self.save_game("quicksave.json")
        if inp.is_action('quickload'):
            self.load_game("quicksave.json")

    def _emit_shot_particles(self, bullet_data: dict, angle: float,
                             rifle: bool = False):
        """Добавить искры, дым и гильзу для выстрела игрока."""
        if not self.settings.get('low_quality_mode', False):
            particles = self.world_renderer.particles
            particles.emit_muzzle(
                bullet_data.get('muzzle_x', bullet_data['x']),
                bullet_data.get('muzzle_y', bullet_data['y']),
                angle,
                count=7 if rifle else 5,
            )
            particles.emit_shell(self.player.x, self.player.y, angle)

    def _handle_shooting(self, temporary=False):
        """Fire a weapon, optionally drawing it only for the brief space-shot window."""
        if self.player.in_vehicle:
            vehicle = self.player.in_vehicle
            wx, wy = self.input.mouse_world
            bullet_data = vehicle.shoot(wx, wy)
            if bullet_data:
                self.combat.fire_bullet(bullet_data)
                if isinstance(vehicle, Tank):
                    self.sound.play('tank_cannon')
                else:
                    self.sound.play('pistol_shot')
                # Синхронизация
                if self.network_client:
                    self.network_client.send_shoot(
                        bullet_data['x'], bullet_data['y'],
                        bullet_data['angle'], 'vehicle'
                    )
        else:
            bullet_data = self.player.shoot()
            if bullet_data:
                if temporary:
                    self.player.hold_temporary_weapon(3.0)
                self.combat.fire_bullet(bullet_data)
                weapon = self.player.weapon
                if weapon == ItemType.PISTOL:
                    self.sound.play('pistol_shot')
                elif weapon == ItemType.RIFLE:
                    self.sound.play('rifle_shot')
                self._emit_shot_particles(
                    bullet_data, bullet_data.get('angle', self.player.angle),
                    rifle=(weapon == ItemType.RIFLE)
                )
                # Синхронизация
                if self.network_client:
                    self.network_client.send_shoot(
                        bullet_data['x'], bullet_data['y'],
                        bullet_data['angle'], weapon or 'pistol'
                    )

    def _handle_hotbar(self, slot: int):
        """Select or deselect one of the first nine physical inventory slots."""
        if not 0 <= slot < 9 or not self.player:
            return False

        player = self.player
        player.clear_active_tool()
        player.clear_temporary_weapon()
        self.input.cancel_building()

        if player.selected_hotbar_slot == slot:
            player.selected_hotbar_slot = -1
            player.selected_item = None
            return False

        player.selected_hotbar_slot = slot
        stack = player.inventory.slots[slot]
        item_type = None if stack.is_empty() else stack.item_type
        player.selected_item = item_type
        if item_type in BUILDING_CLASSES:
            self.input.select_building(item_type)
        return item_type is not None

    def _handle_build(self, is_drag=False):
        """Постройка здания. is_drag указывает, что это перетаскивание (чтобы не спамить ошибками)."""
        inp = self.input
        item_type = inp.build_item
        tx = inp.build_ghost_tx
        ty = inp.build_ghost_ty

        # Защита от спама при перетаскивании по одной и той же клетке
        if is_drag and getattr(self, 'last_built_tile', None) == (tx, ty):
            return

        # Авто-поворот конвейеров при перетаскивании
        if is_drag and getattr(self, 'last_built_tile', None) and item_type in (ItemType.CONVEYOR, ItemType.CONVEYOR_FAST):
            last_tx, last_ty = self.last_built_tile
            dx = tx - last_tx
            dy = ty - last_ty
            
            # Меняем поворот только если мы сдвинулись ровно на 1 клетку по одной оси
            if abs(dx) + abs(dy) == 1:
                if dx > 0: inp.build_rotation = Direction.EAST
                elif dx < 0: inp.build_rotation = Direction.WEST
                elif dy > 0: inp.build_rotation = Direction.SOUTH
                elif dy < 0: inp.build_rotation = Direction.NORTH
            elif abs(dx) > 1 or abs(dy) > 1:
                # Если курсор прыгнул, не меняем направление
                pass

        rotation = inp.build_rotation

        if item_type not in BUILDING_CLASSES:
            return

        # Проверяем наличие в инвентаре
        if not self.player.inventory.has_item(item_type):
            if not is_drag:
                self.sound.play('ui_error')
            return

        # Проверяем дистанцию до игрока (строить бесконечно далеко нельзя)
        if not self._in_build_range(tx, ty, item_type, rotation):
            if not is_drag:
                self.sound.play('ui_error')
            return

        # Проверяем возможность установки
        can, reason = self.grid.can_place_building(tx, ty, item_type, rotation)
        if not can:
            if not is_drag:
                self.sound.play('ui_error')
            return

        # Создаём здание
        building = BUILDING_CLASSES[item_type](tx, ty, rotation)

        if self.grid.place_building(building, tx, ty):
            self.player.inventory.remove_item(item_type, 1)
            self._sync_hotbar_selection()
            self.sound.play('build_place')
            self.last_built_tile = (tx, ty)

            # Регистрируем в подсистемах
            if hasattr(building, 'pollution_rate') and building.pollution_rate > 0:
                self.pollution.register_source(building)

            if isinstance(building, (SmallPowerPole, BigPowerPole, Substation)):
                self.power_grid.add_pole(building)

            if isinstance(building, Pipe):
                self.fluid_system.mark_dirty()

            if isinstance(building, RocketSilo):
                self.rocket_silo = building

            # Устанавливаем текущее исследование в лаборатории
            if isinstance(building, Lab):
                current = self.research.get_current_research()
                if current:
                    building.set_research(current)

            # Инвалидируем кэши соседних зданий
            self._invalidate_neighbors(tx, ty)

            # Синхронизация
            if self.network_client:
                self.network_client.send_build(item_type, tx, ty, rotation)

    def _handle_right_click(self, is_drag=False):
        """RMB: use the required equipped tool on buildings or natural targets."""
        tx, ty = self.input.mouse_tile

        # Colony cores and their structures require the axe; player-built
        # structures require the pickaxe. An unequipped tool cannot be
        # silently conjured as a contextual animation.
        colony = self.grid.get_parasite_structure_at(tx, ty)
        building = self.grid.get_building_at(tx, ty)
        target = colony or building
        if target is not None:
            kind = self._target_kind(target)
            required_tool = ('axe' if kind in
                             ('colony', 'colony_structure', 'larva')
                             else 'pickaxe')
            if not self.player.has_tool(required_tool):
                self._cancel_demolish()
                self.player.stop_mining()
                self.player.clear_active_tool()
                if not is_drag:
                    self.sound.play('ui_error')
                return
            if self.player.mining_target:
                self.player.stop_mining()
            self.player.set_active_tool(required_tool)
            # An authoritative multiplayer snapshot can arrive between the
            # local RMB press and the host registering it. Rejoin if that
            # optimistic local session was cleared; never leave a held worker
            # silently contributing nowhere.
            if (self._demolish_target is not target or
                    self.demolition.get(self._local_demolition_key) is None):
                if not self._in_demolition_range(target):
                    if not is_drag:
                        self.sound.play('ui_error')
                    return
                self._start_demolish(target)
            self.last_demolished_tile = (tx, ty)
            return

        self._cancel_demolish()
        self._handle_natural_mining(is_drag=is_drag)

    def _handle_natural_mining(self, is_drag=False):
        """Chop a tree with the axe or mine an ore deposit with the pickaxe."""
        tx, ty = self.input.mouse_tile
        wx, wy = self.input.mouse_world
        tree = (self.tree_manager.get_tree_at(wx, wy, 24)
                if self.tree_manager else None)
        if tree:
            if not self.player.has_tool('axe'):
                self.player.stop_mining()
                self.player.clear_active_tool()
                if not is_drag:
                    self.sound.play('ui_error')
                return
            self.player.set_active_tool('axe')
            if not is_drag or self.player.mining_target != tree:
                self.player.start_mining(tree)
            return

        tile = self.grid.get_tile(tx, ty)
        if tile and tile.is_resource() and tile.resource_amount > 0:
            if not self.player.has_tool('pickaxe'):
                self.player.stop_mining()
                self.player.clear_active_tool()
                if not is_drag:
                    self.sound.play('ui_error')
                return
            self.player.set_active_tool('pickaxe')
            if not is_drag or self.player.mining_target != tile:
                self.player.start_mining(tile)
        else:
            if self.player.mining_target:
                self.player.stop_mining()
            self.player.clear_active_tool()

    def _building_in_interaction_range(self, building) -> bool:
        """Check reach against the nearest occupied tile of a building."""
        if not building or not self.player or self.player.in_vehicle:
            return False
        ptx, pty = self.player.get_tile_pos()
        return any(
            distance_tile(ptx, pty, tx, ty) <= PLAYER_MINING_RANGE
            for tx, ty in building.get_tiles()
        )

    def _in_build_range(self, tx, ty, item_type=None, rotation=0) -> bool:
        """Distance from player to a building's nearest tile is bounded."""
        ptx, pty = self.player.get_tile_pos()
        w, h = BUILDING_SIZES.get(item_type, (1, 1)) if item_type else (1, 1)
        if rotation in (Direction.EAST, Direction.WEST):
            w, h = h, w
        nx = max(tx, min(ptx, tx + w - 1))
        ny = max(ty, min(pty, ty + h - 1))
        return distance_tile(ptx, pty, nx, ny) <= PLAYER_BUILD_RANGE

    @staticmethod
    def _target_kind(target) -> str:
        if getattr(target, 'is_parasite_colony', False):
            return 'colony'
        if getattr(target, 'is_parasite_structure', False):
            return getattr(target, 'demolition_kind', 'colony_structure')
        return 'building'

    def _demolition_key(self, target) -> str:
        kind = self._target_kind(target)
        if kind == 'colony':
            return getattr(target, 'colony_id', f'colony:{target.tx}:{target.ty}')
        if kind in ('colony_structure', 'larva'):
            return f'{kind}:{target.tx}:{target.ty}'
        return f'building:{target.tx}:{target.ty}'

    def _demolition_metadata(self, target) -> dict:
        return {
            'kind': self._target_kind(target),
            'tx': int(target.tx),
            'ty': int(target.ty),
        }

    def _demolition_total(self, target) -> float:
        kind = self._target_kind(target)
        if kind == 'colony':
            # One player needs about a minute to break a healthy core. Each
            # additional worker contributes the same direct HP damage rate.
            return float(COLONY_MANUAL_MINE_SECONDS)
        if kind in ('colony_structure', 'larva'):
            return max(0.5, float(getattr(target, 'manual_mine_time', 3.0)))
        return float(BUILDING_MINE_TIMES.get(target.item_type, 1.0))

    def _local_demolition_worker_id(self) -> str:
        if self.network_client and self.network_client.player_id:
            return self.network_client.player_id
        # Stable across switching a freshly created single-player world into
        # host mode; this prevents a held host worker from becoming stale.
        return 'host'

    def get_demolition_target(self, kind: str, tx: int, ty: int):
        if self.grid is None:
            return None
        if kind in ('colony', 'colony_structure', 'larva'):
            target = self.grid.get_parasite_structure_at(int(tx), int(ty))
            if not target or not getattr(target, 'alive', False):
                return None
            if self._target_kind(target) != kind:
                return None
            return target
        target = self.grid.get_building_at(int(tx), int(ty))
        return target if target and getattr(target, 'alive', False) else None

    @staticmethod
    def _tiles_for_target(target) -> list:
        get_tiles = getattr(target, 'get_tiles', None)
        if callable(get_tiles):
            tiles = get_tiles()
            if tiles:
                return tiles
        return [(getattr(target, 'tx', 0), getattr(target, 'ty', 0))]

    def is_position_in_demolition_range(self, world_x: float, world_y: float,
                                        target) -> bool:
        """Server-safe range validation for host and remote workers."""
        ptx, pty = int(world_x // TILE_SIZE), int(world_y // TILE_SIZE)
        return any(
            distance_tile(ptx, pty, tx, ty) <= PLAYER_BUILD_RANGE
            for tx, ty in self._tiles_for_target(target)
        )

    def _in_demolition_range(self, target) -> bool:
        return self.is_position_in_demolition_range(
            self.player.x, self.player.y, target
        )

    def _is_valid_demolition_session(self, session: DemolitionSession) -> bool:
        target = session.target
        if target is None or not getattr(target, 'alive', False):
            return False
        kind = session.kind
        resolved = self.get_demolition_target(
            kind, session.metadata.get('tx', getattr(target, 'tx', 0)),
            session.metadata.get('ty', getattr(target, 'ty', 0)),
        )
        return resolved is target

    def _sync_demolition_view(self):
        session = self.demolition.get(self._local_demolition_key)
        if session is None:
            self._demolish_target = None
            self._demolish_progress = 0.0
            self._demolish_total = 0.0
            return
        self._demolish_target = session.target
        self._demolish_progress = session.progress
        self._demolish_total = session.total

    def _start_demolish(self, target):
        """Join/start a shared dismantling session without resetting progress."""
        worker_id = self._local_demolition_worker_id()
        key = self._demolition_key(target)
        if self._local_demolition_key and self._local_demolition_key != key:
            self._cancel_demolish()
        metadata = self._demolition_metadata(target)
        self.demolition.begin(worker_id, key, target, self._demolition_total(target),
                              kind=metadata['kind'], metadata=metadata)
        self._local_demolition_key = key
        self._demolition_heartbeat_timer = 0.0
        self._demolition_network_started = False
        self.player.set_active_tool(
            'axe' if metadata['kind'] in ('colony', 'colony_structure', 'larva')
            else 'pickaxe'
        )
        self._sync_demolition_view()
        if self.network_client and self.network_client.connected:
            self.network_client.send_demolish_start(key, metadata['kind'],
                                                    metadata['tx'], metadata['ty'])
            self._demolition_network_started = True

    def _cancel_demolish(self):
        """Leave only the local worker; all other workers keep their progress."""
        key = self._local_demolition_key
        if key:
            worker_id = self._local_demolition_worker_id()
            self.demolition.stop_worker(worker_id, key)
            if self.network_client and self.network_client.connected:
                self.network_client.send_demolish_stop(key)
        self._local_demolition_key = None
        self._demolition_heartbeat_timer = 0.0
        self._demolition_network_started = False
        self._demolish_target = None
        self._demolish_progress = 0.0
        self._demolish_total = 0.0
        if self.player:
            self.player.clear_active_tool()

    def _reset_demolition_state(self):
        self.demolition.clear()
        self._local_demolition_key = None
        self._demolition_heartbeat_timer = 0.0
        self._demolition_network_started = False
        self._demolition_events.clear()
        self._demolish_target = None
        self._demolish_progress = 0.0
        self._demolish_total = 0.0
        if self.player:
            self.player.clear_active_tool()

    def _update_demolish(self, dt):
        """Advance a session at N× speed, or heartbeat it to the host."""
        key = self._local_demolition_key
        session = self.demolition.get(key)
        if session is not None:
            target = session.target
            required_tool = ('axe' if session.kind in
                             ('colony', 'colony_structure', 'larva')
                             else 'pickaxe')
            if (not self.input.mouse_right or
                    not self.player.has_tool(required_tool) or
                    not self._is_valid_demolition_session(session) or
                    not self._in_demolition_range(target)):
                self._cancel_demolish()
                session = None
            else:
                self.demolition.touch(self._local_demolition_worker_id(), key)
                if self.network_client and self.network_client.connected:
                    if not self._demolition_network_started:
                        metadata = self._demolition_metadata(target)
                        self.network_client.send_demolish_start(
                            key, metadata['kind'], metadata['tx'], metadata['ty']
                        )
                        self._demolition_network_started = True
                    self._demolition_heartbeat_timer += dt
                    if self._demolition_heartbeat_timer >= 0.18:
                        self._demolition_heartbeat_timer = 0.0
                        self.network_client.send_demolish_heartbeat(key)

        # A joining client only presents server-authoritative state, including
        # while reconnecting. Only a host/single-player game advances work.
        if self.network_client:
            self._sync_demolition_view()
            return

        for completed in self.demolition.update(dt, self._is_valid_demolition_session):
            self._finish_demolish(completed.target, completed)
        self._sync_demolition_view()

    # ---- Host-side multiplayer entry points ---------------------------------
    def register_remote_demolition(self, worker_id: str, kind: str, tx: int, ty: int):
        target = self.get_demolition_target(kind, tx, ty)
        if target is None:
            return None
        metadata = self._demolition_metadata(target)
        return self.demolition.begin(worker_id, self._demolition_key(target), target,
                                     self._demolition_total(target), kind=kind,
                                     metadata=metadata)

    def touch_remote_demolition(self, worker_id: str, key: str) -> bool:
        return self.demolition.touch(worker_id, key)

    def stop_remote_demolition(self, worker_id: str, key: str | None = None):
        self.demolition.stop_worker(worker_id, key)

    def get_demolition_sync(self) -> list[dict]:
        return self.demolition.snapshot()

    def consume_demolition_events(self) -> list[dict]:
        events = self._demolition_events[:]
        self._demolition_events.clear()
        return events

    def apply_demolition_sync(self, sessions: list[dict]):
        self.demolition.apply_snapshot(
            sessions,
            resolver=lambda data: self.get_demolition_target(
                data.get('kind', 'building'), data.get('tx', 0), data.get('ty', 0),
            ),
        )
        self._sync_demolition_view()

    def _remove_building_from_systems(self, removed):
        if self.pollution:
            self.pollution.unregister_source(removed)
        if isinstance(removed, (SmallPowerPole, BigPowerPole, Substation)) and self.power_grid:
            self.power_grid.remove_pole(removed)
        if isinstance(removed, Pipe) and self.fluid_system:
            self.fluid_system.mark_dirty()
        if removed is self.rocket_silo:
            self.rocket_silo = None
        self._invalidate_neighbors(removed.tx, removed.ty)
        if self._building_ui and self._building_ui.target_building is removed:
            self._building_ui.close()

    def _finish_demolish(self, target, session: DemolitionSession | None = None):
        """Destroy one target and publish a completion event for clients."""
        kind = self._target_kind(target)
        event = {
            'kind': kind,
            'tx': int(target.tx),
            'ty': int(target.ty),
            'key': self._demolition_key(target),
        }
        if kind in ('colony', 'colony_structure', 'larva'):
            if (not self.biters or
                    not self.biters.destroy_parasite_structure(target)):
                return
            self.sound.play('build_demolish')
        else:
            drops = building_dismantle_contents(target)
            drop_position = self._building_drop_position(target)
            removed = self.grid.remove_building(target.tx, target.ty)
            if not removed:
                return
            self._remove_building_from_systems(removed)
            self._spawn_building_drop_contents(drops, drop_position)
            event['item'] = removed.item_type
            event['drops'] = [
                {'type': item_type, 'count': count}
                for item_type, count in drops
            ]
            event['drop_position'] = [round(drop_position[0], 1),
                                     round(drop_position[1], 1)]
            reward_to = session.reward_worker if session else self._local_demolition_worker_id()
            event['reward_to'] = reward_to
            if reward_to == self._local_demolition_worker_id():
                overflow = self.player.inventory.add_item(removed.item_type, 1)
                if overflow:
                    self._spawn_world_drop(removed.item_type, overflow)
            self.sound.play('build_demolish')

        self.last_demolished_tile = None
        if self._local_demolition_key == event['key']:
            self._local_demolition_key = None
            self._demolition_network_started = False
            self._demolish_target = None
            self._demolish_progress = self._demolish_total = 0.0
            self.player.clear_active_tool()
        if self.network_server:
            self._demolition_events.append(event)

    def apply_remote_demolition_complete(self, data: dict):
        """Apply the host's finished demolition on a connected client.

        A colony-state sync can reach a client just before its completion
        event.  In that valid ordering the target has already vanished
        locally, but the held tool/session must still be cleared.
        """
        kind = data.get('kind', 'building')
        tx, ty = int(data.get('tx', 0)), int(data.get('ty', 0))
        target = self.get_demolition_target(kind, tx, ty)
        client_id = self.network_client.player_id if self.network_client else None
        rewarded = False
        if target is not None:
            if kind in ('colony', 'colony_structure', 'larva'):
                self.biters.destroy_parasite_structure(target)
            else:
                removed = self.grid.remove_building(tx, ty)
                if removed:
                    self._remove_building_from_systems(removed)
                    rewarded = True
        # A building can have been removed by a preceding authoritative world
        # update. The completion packet is still the single source of its
        # refund, so credit its designated worker exactly once on receipt.
        if (kind == 'building' and data.get('reward_to') == client_id and
                data.get('item') and (target is None or rewarded)):
            overflow = self.player.inventory.add_item(data['item'], 1)
            if overflow:
                self._spawn_world_drop(data['item'], overflow)

        if kind == 'building':
            contents = []
            for entry in data.get('drops', []):
                if not isinstance(entry, dict):
                    continue
                item_type = entry.get('type')
                try:
                    count = max(0, int(entry.get('count', 0)))
                except (TypeError, ValueError):
                    continue
                if item_type and count:
                    contents.append((item_type, count))
            position = data.get('drop_position')
            if (not isinstance(position, (list, tuple)) or len(position) != 2):
                position = (target.get_center_world() if target else
                            ((tx + 0.5) * TILE_SIZE, (ty + 0.5) * TILE_SIZE))
            self._spawn_building_drop_contents(contents, position)

        self.demolition.stop_worker(self._local_demolition_worker_id(), data.get('key'))
        if self._local_demolition_key == data.get('key'):
            self._local_demolition_key = None
            self._demolition_network_started = False
            self._demolish_target = None
            self._demolish_progress = self._demolish_total = 0.0
            self.player.clear_active_tool()

    def _invalidate_neighbors(self, tx, ty):
        """Сбросить кэши соседних зданий после постройки/сноса."""
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                b = self.grid.get_building_at(tx + dx, ty + dy)
                if b and hasattr(b, 'invalidate_cache'):
                    b.invalidate_cache()

    # ================================================================
    # ЗАПУСК / ЗАГРУЗКА МИРА
    # ================================================================
    def start_new_game(self):
        """Начать новую игру. Генерация в отдельном потоке чтобы не зависало."""
        import threading

        logger.info("Starting a new world generation in the background.")
        self.state = GameState.LOADING
        self._loading_progress = 0.0
        self._loading_message = "Инициализация..."
        self._loading_done = False
        self._loading_error = None

        def _generate():
            """Генерация мира в фоновом потоке."""
            try:
                self.multiplayer_inventories = {}
                self.grid = Grid(self.settings)
                self.dropped_items = DroppedItemManager()
                gen = WorldGenerator()

                def progress_cb(p, msg):
                    self._loading_progress = p
                    self._loading_message = msg

                self.world_meta = gen.generate(self.grid, progress_cb)

                spawn = gen.get_spawn_point()
                nickname = self.settings.get('nickname', 'Engineer')
                self.player = Player(spawn[0], spawn[1], nickname)

                progress_cb(0.85, "Инициализация деревьев...")
                self.tree_manager = TreeManager(self.grid)
                self.tree_manager.create_trees_from_data(
                    self.world_meta.get('trees', [])
                )

                progress_cb(0.90, "Инициализация систем...")
                self.pollution = PollutionSystem(self.grid)
                self.power_grid = PowerGrid(self.grid)
                self.fluid_system = FluidSystem(self.grid)
                self.combat = CombatSystem()
                self.biters = ParasiteManager(self.grid, self.pollution)
                self.biters.create_colonies_from_data(
                    self.world_meta.get('colonies', self.world_meta.get('nests', []))
                )
                self.biters.max_biters_rendered = self.settings.get(
                    'max_biters_rendered', 200
                )
                self.research = ResearchSystem()
                self.crafting = CraftingSystem(self.research)
                self.vehicles = VehicleManager()
                self.rocket_silo = None

                progress_cb(0.95, "Финализация...")
                self._world_renderer = None
                self._hud = None
                self._inventory_ui = None
                self._building_ui = None
                self._minimap = None
                self._reset_demolition_state()
                self.reset_cheats_state()
                self.last_built_tile = None
                self.last_demolished_tile = None

                self.camera.snap_to(spawn[0], spawn[1])

                progress_cb(1.0, "Готово!")
                self._loading_done = True

            except Exception as e:
                logger.exception("World generation worker failed.")
                self._loading_error = str(e)
                self._loading_done = True

        # Запускаем генерацию в отдельном потоке
        thread = threading.Thread(
            target=_generate, daemon=True, name="gearworks-world-generator"
        )
        thread.start()

    def _generate_world_sync(self, seed=None):
        """Синхронная генерация мира (для multiplayer join по seed хоста)."""
        logger.info("Generating the host-synchronized world (seed=%s).", seed)
        from world.grid import Grid
        from world.world_gen import WorldGenerator
        from world.trees import TreeManager
        from world.pollution import PollutionSystem
        from systems.power_grid import PowerGrid
        from systems.fluid_system import FluidSystem
        from systems.combat import CombatSystem
        from systems.biters import ParasiteManager
        from systems.research import ResearchSystem
        from systems.crafting import CraftingSystem
        from entities.player import Player
        from entities.vehicles import VehicleManager
        from config import TILE_SIZE

        self.multiplayer_inventories = {}
        self.grid = Grid(self.settings)
        self.dropped_items = DroppedItemManager()
        gen = WorldGenerator(seed=seed)
        self.world_meta = gen.generate(self.grid)

        spawn = gen.get_spawn_point()
        nickname = self.settings.get('nickname', 'Engineer')
        self.player = Player(spawn[0], spawn[1], nickname)

        self.tree_manager = TreeManager(self.grid)
        self.tree_manager.create_trees_from_data(self.world_meta.get('trees', []))

        self.pollution = PollutionSystem(self.grid)
        self.power_grid = PowerGrid(self.grid)
        self.fluid_system = FluidSystem(self.grid)
        self.combat = CombatSystem()
        self.biters = ParasiteManager(self.grid, self.pollution)
        self.biters.create_colonies_from_data(
            self.world_meta.get('colonies', self.world_meta.get('nests', []))
        )
        self.biters.max_biters_rendered = self.settings.get('max_biters_rendered', 200)
        self.research = ResearchSystem()
        self.crafting = CraftingSystem(self.research)
        self.vehicles = VehicleManager()
        self.rocket_silo = None

        # Сбрасываем UI
        self._world_renderer = None
        self._hud = None
        self._inventory_ui = None
        self._building_ui = None
        self._minimap = None
        self._reset_demolition_state()
        self.reset_cheats_state()
        self.last_built_tile = None
        self.last_demolished_tile = None

        self.camera.snap_to(spawn[0], spawn[1])

    def save_game(self, filename: str = "savegame.json"):
        """Сохранить игру."""
        from save.save_system import SaveSystem
        logger.info("Saving game to '%s'...", filename)
        saver = SaveSystem()
        saver.save(filename, self)

    def load_game(self, filename: str = "savegame.json"):
        """Загрузить игру."""
        from save.save_system import SaveSystem
        logger.info("Loading game save '%s'...", filename)
        saver = SaveSystem()
        if saver.load(filename, self):
            # Сбрасываем UI
            self._world_renderer = None
            self._hud = None
            self._inventory_ui = None
            self._building_ui = None
            self._minimap = None
            self._reset_demolition_state()
            self.last_built_tile = None
            self.last_demolished_tile = None
            self.state = GameState.PLAYING

    # ================================================================
    # МУЛЬТИПЛЕЕР
    # ================================================================
    def start_server(self, port=7777):
        """Запустить сервер (хост)."""
        from network.server import GameServer
        self.network_server = GameServer(self, port=port)
        self.network_server.start()

    def connect_to_server(self, host: str, port: int = 7777):
        """Подключиться к серверу."""
        from network.client import GameClient
        self.network_client = GameClient(self)
        self.network_client.connect(host, port)

    def disconnect_network(self):
        """Отключиться от сети."""
        if self.network_client:
            self.network_client.disconnect()
            self.network_client = None
        if self.network_server:
            self.network_server.stop()
            self.network_server = None

    def _apply_pending_multiplayer(self):
        """Применить отложенное действие мультиплеера после загрузки мира."""
        pending = self._pending_multiplayer
        self._pending_multiplayer = None
        if not pending:
            return

        mode = pending[0]
        try:
            if mode == 'host':
                port = int(pending[1])
                self.disconnect_network()
                self.start_server(port=port)
                logger.info("Hosting a multiplayer game on port %d.", port)
            elif mode == 'join':
                host = str(pending[1])
                port = int(pending[2])
                self.disconnect_network()
                self.connect_to_server(host, port)
                logger.info("Joining the multiplayer server at %s:%d.", host, port)
        except Exception:
            logger.exception("Could not start the requested multiplayer session.")

    # ================================================================
    # ОБНОВЛЕНИЕ
    # ================================================================
    def update(self, dt: float):
        """Главное обновление каждый кадр."""
        if self.state == GameState.MENU:
            self.menu.update(dt)
            return

        # 5-секундная плашка читов отсчитывается в реальном времени.
        if self.cheats_banner_timer > 0:
            self.cheats_banner_timer = max(0.0, self.cheats_banner_timer - dt)
        if self.state != GameState.LOADING:
            self.session_time += dt

        if self.state == GameState.LOADING:
            # Проверяем, завершилась ли генерация
            if self._loading_done:
                if self._loading_error:
                    logger.error(
                        "World generation failed: %s. Returning to the main menu.",
                        self._loading_error,
                    )
                    self._pending_multiplayer = None
                    self.state = GameState.MENU
                else:
                    logger.info("World is ready; entering gameplay.")
                    self.sound.play_music('game_ambient')
                    self.state = GameState.PLAYING
                    self._apply_pending_multiplayer()
            return

        if self.state in (GameState.PAUSED, GameState.VICTORY):
            return

        if self.state == GameState.INVENTORY:
            self.crafting.update(dt, self.player.inventory)
            self._sync_hotbar_selection()
            return

        if self.state != GameState.PLAYING:
            return

        # ---- Игровой цикл (оставить весь остальной код без изменений) ----
        # Игрок
        self.player.update(
            dt, self.input.keys, self.input.mouse_world, self.grid
        )
        if self.dropped_items:
            self.dropped_items.update(dt, self.player)
        self._sync_hotbar_selection()

        # Медленный снос зданий (добыча зданий)
        self._update_demolish(dt)

        # Камера
        if self.player.in_vehicle:
            self.camera.set_target(self.player.in_vehicle.x,
                                    self.player.in_vehicle.y)
        else:
            self.camera.set_target(self.player.x, self.player.y)
        self.camera.update(dt)

        # Сеть (мультиплеер)
        if self.network_client:
            self.network_client.update(dt)

        # Транспорт (если игрок внутри)
        if self.player.in_vehicle:
            v = self.player.in_vehicle
            v.update(dt, self.input.keys, self.grid, self.input.mouse_world)
            # Давление мицелидов/деревьев
            enemies = self.biters.get_all_enemies()
            v.check_crush(enemies, dt)
            # Давление деревьев
            if self.tree_manager:
                trees_nearby = self.tree_manager.get_trees_in_radius(
                    v.x, v.y, v.collision_radius * 1.5
                )
                for tree in trees_nearby:
                    if abs(v.velocity) > 50:
                        wood = tree.take_damage(abs(v.velocity) * dt * 0.5)
                        if wood > 0:
                            self.player.inventory.add_item(ItemType.WOOD, int(max(1, wood)))
                        v.velocity *= 0.95  # Замедление
                        v.take_damage(1 * dt)

        # Сетка мира (активные чанки)
        ptx, pty = self.player.get_tile_pos()
        self.grid.update(dt, ptx, pty)

        # Деревья
        self.tree_manager.update(dt, self.grid.active_chunks)

        # Загрязнение
        self.pollution.update(dt)

        # Здания (с прореживанием для производительности)
        self._building_update_timer += dt
        if self._building_update_timer >= self._building_update_interval:
            self._building_update_timer = 0.0
            self._update_buildings(self._building_update_interval)

        # Энергосеть
        self.power_grid.update(dt)

        # Жидкости
        self.fluid_system.update(dt)

        # Мицелиды и развивающиеся колонии
        self.biters.update(dt, self.player)

        # Турели — сканирование и стрельба
        self._update_turrets(dt)

        # Боёвка (пули, лазеры, взрывы)
        enemies = self.biters.get_all_enemies()
        self.combat.update(
            dt, enemies, self.grid.all_buildings,
            self.grid, self.tree_manager, self.pollution
        )

        # Ручной крафт
        self.crafting.update(dt, self.player.inventory)

        # Транспорт (все)
        self.vehicles.update(dt, self.grid)

        # Ракетная шахта
        self._update_rocket_silo(dt)

        # Мультиплеер
        if self.network_client:
            self.network_client.update(dt)

        # Мини-карта
        self.minimap.update(dt)

        # Чат
        self.chat.update(dt)

        # Респавн
        if not self.player.alive:
            self.player.respawn(
                self.world_meta.get('spawn_tx', 512) * TILE_SIZE,
                self.world_meta.get('spawn_ty', 512) * TILE_SIZE,
            )

        if hasattr(self, 'world_renderer') and self.world_renderer:
            if hasattr(self.world_renderer, 'building_renderer'):
                self.world_renderer.building_renderer.update_animations(dt)

    def _update_buildings(self, dt):
        """Update buildings and remove destroyed solids from collision maps."""
        # Combat can set alive=False between building ticks. Removing such a
        # building here clears every occupied tile, so no invisible collision
        # remains after it was destroyed by a player, turret or parasite.
        for building in self.grid.all_buildings[:]:
            if not building.alive:
                removed = self.grid.remove_building(building.tx, building.ty)
                if removed:
                    self._drop_building_contents(removed)
                    self._remove_building_from_systems(removed)

        for chunk in self.grid.active_chunks:
            for building in chunk.buildings[:]:
                if not building.alive:
                    continue
                building.update(dt, self.grid, self.power_grid)

                # Лаборатории — синхронизируем с исследованием
                if isinstance(building, Lab):
                    current = self.research.get_current_research()
                    if current:
                        # Назначаем исследование, не сбрасывая прогресс цикла,
                        # если это то же самое исследование.
                        if (building.current_research or {}).get('key') != current.get('key'):
                            building.set_research(current)
                        else:
                            building.current_research = current

                        # Определяем, какие типы колб ещё нужны (чтобы не
                        # тратить пакеты, которые уже набраны).
                        state = self.research.research_state.get(
                            self.research.current_research, {}
                        )
                        consumed_packs = state.get('packs_consumed', {})
                        needed_types = [
                            p for p, needed in current['cost'].items()
                            if consumed_packs.get(p, 0) < needed
                        ]
                        building._needed_pack_types = set(needed_types)

                        # Потребляем колбы только когда лаборатория реально
                        # завершила цикл (таймер внутри Lab.consume_packs).
                        # Доп. проверка: исследование могло завершиться другой
                        # лабораторией в этом же тике.
                        if (building.is_researching
                                and self.research.current_research is not None
                                and needed_types
                                and building.consume_packs(needed_types)):
                            for pack_type in needed_types:
                                self.research.consume_pack(pack_type)
                    else:
                        if building.current_research is not None:
                            building.set_research(None)
                        building.is_researching = False
                        building._needed_pack_types = None

    def _update_turrets(self, dt):
        """Обновление турелей: поиск целей и стрельба."""
        # Сканирование целей реже, чем стрельба (экономия CPU).
        do_scan = False
        self._turret_scan_timer += dt
        if self._turret_scan_timer >= self._turret_scan_interval:
            self._turret_scan_timer = 0.0
            do_scan = True

        for building in self.grid.all_buildings:
            if not building.alive:
                continue

            if isinstance(building, (GunTurret, LaserTurret, FlameTurret)):
                # Поиск целей в радиусе
                if do_scan:
                    cx, cy = building.get_center_world()
                    nearby = self.biters.get_biters_in_range(
                        cx, cy, building.turret_range
                    )
                    if nearby:
                        building.find_target(nearby)
                    else:
                        building.find_target([])

                # Стрельба (каждый кадр; кулдаун внутри самой турели)
                shot = building.try_fire()
                if shot:
                    shot_type = shot.get('type', 'bullet')
                    if shot_type == 'laser':
                        self.combat.fire_laser(shot)
                        # Мгновенный урон по цели
                        if building.target and building.target.alive:
                            building.target.take_damage(shot['damage'])
                        self.sound.play('laser_shot')
                    elif shot_type == 'flame':
                        self.combat.fire_flame(shot)
                        # Огненный урон по цели (масштабируем dt)
                        if building.target and building.target.alive:
                            building.target.take_damage(
                                shot.get('damage', 0) * dt
                            )
                    else:
                        self.combat.fire_bullet(shot)

    def _update_rocket_silo(self, dt):
        """Обновление ракетной шахты и режима осады."""
        if self.rocket_silo is None:
            return
        if not self.rocket_silo.alive:
            self.biters.deactivate_siege()
            self.rocket_silo = None
            return

        silo = self.rocket_silo

        # Активация осады при обратном отсчёте
        if silo.is_countdown_active() and not self.biters.siege_mode:
            self.biters.activate_siege(silo)

        # Победа!
        if silo.is_launched():
            self.biters.deactivate_siege()
            self.state = GameState.VICTORY
            self.sound.play('research_complete')

        # Если шахта уничтожена во время отсчёта
        if not silo.alive and self.biters.siege_mode:
            self.biters.deactivate_siege()

    # ================================================================
    # РЕНДЕР
    # ================================================================
    def render(self):
        """Главный рендер каждый кадр."""
        self.screen.fill(Colors.UI_BG)

        if self.state == GameState.MENU:
            self.menu.render(self.screen)
            return

        if self.state == GameState.LOADING:
            self._render_loading()
            return

        # Игровой мир (через централизованный рендерер)
        self._render_world()

        # UI поверх мира
        if self.state == GameState.PLAYING:
            self.hud.render(self.screen)
            if self.show_minimap:
                self.minimap.render(self.screen)
            self.chat.render(self.screen)

            # UI здания
            if self.building_ui.visible:
                self.building_ui.render(self.screen)

            # Плашка читов над инвентарём (5 секунд после активации)
            self._render_cheats_banner()

        elif self.state == GameState.PAUSED:
            self._render_pause()

        elif self.state == GameState.INVENTORY:
            self.inventory_ui.render(self.screen, self.player)
            self._render_cheats_banner()

        elif self.state == GameState.VICTORY:
            self._render_victory()

        # Счётчик FPS
        if self.show_fps:
            draw_text(self.screen, f"FPS: {self.clock.get_fps():.0f}",
                      self.screen.get_width() - 10, 10,
                      self.font_small, Colors.UI_HIGHLIGHT, anchor="topright")

        # Дебаг оверлей
        if self.debug_mode:
            self._render_debug()

        # Игровая консоль — поверх всего
        if self._console is not None and self._console.visible:
            self._console.render(self.screen)

    def _render_world(self):
        """Отрисовка игрового мира через WorldRenderer."""
        self.world_renderer.render(self.screen, self.camera)

        # Полоски прогресса добычи/сноса
        self._render_mining_overlays()

    def _render_mining_overlays(self):
        """Полоски прогресса: снос зданий и ручная добыча (руды/деревья)."""
        # Снос здания. У ядра колонии вместо полоски прогресса убывает
        # реальное HP (его полоса уже рисуется над самим органическим ядром).
        b = self._demolish_target
        if b is not None and self._demolish_total > 0:
            cx, cy = b.get_center_world()
            is_organic = self._target_kind(b) != 'building'
            bar_y = cy - b.get_size()[1] * TILE_SIZE * 0.5 - 14
            if not is_organic:
                self._draw_mine_bar(
                    cx, bar_y,
                    self._demolish_progress / self._demolish_total,
                    Colors.ORANGE_GLOW
                )
            # Показываем общий множитель игроков и для ядра, где видна
            # напрямую убывающая полоска здоровья.
            session = self.demolition.get(self._local_demolition_key)
            if session and session.worker_count > 1:
                sx, sy = self.camera.world_to_screen(cx, bar_y - 13)
                draw_text(self.screen, f"×{session.worker_count}", int(sx), int(sy),
                          self.font_tiny, Colors.UI_HIGHLIGHT, anchor="center")

        # Ручная добыча ресурса или дерева
        target = self.player.mining_target
        if target is not None and self.player.mining_total > 0:
            if hasattr(target, 'wx'):
                cx, cy = target.wx, target.wy - 30
            else:
                cx = target.tx * TILE_SIZE + TILE_SIZE // 2
                cy = target.ty * TILE_SIZE - 8
            self._draw_mine_bar(
                cx, cy,
                self.player.mining_progress / self.player.mining_total,
                Colors.UI_HIGHLIGHT
            )

    def _draw_mine_bar(self, wx, wy, frac, color):
        sx, sy = self.camera.world_to_screen(wx, wy)
        w = max(30, scale_ui(64))
        h = max(3, scale_ui(6))
        x = int(sx - w / 2)
        y = int(sy)
        draw_progress_bar(self.screen, x, y, w, h, frac, color)

    def _render_cheats_banner(self):
        """
        5-секундная плашка «ЧИТЫ ВКЛЮЧЕНЫ» над инвентарём.
        Показывается в момент активации читов (у всех игроков в мультиплеере).
        """
        if self.cheats_banner_timer <= 0 or not self.cheats_enabled:
            return
        sw, sh = self.screen.get_size()
        text = t("cheats_banner")
        font = self.font_medium
        tw, th = font.size(text)
        pad_x, pad_y = scale_ui(20), scale_ui(8)

        # Над панелью быстрого доступа (инвентарём) внизу экрана.
        hotbar_top = sh - scale_ui(40) - 10 - 6
        rect = pygame.Rect(0, 0, tw + pad_x * 2, th + pad_y * 2)
        rect.centerx = sw // 2
        rect.bottom = hotbar_top - scale_ui(6)

        # Плавное затухание в последнюю секунду.
        alpha = 255
        if self.cheats_banner_timer < 1.0:
            alpha = max(0, min(255, int(255 * self.cheats_banner_timer)))

        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        surf.fill((24, 18, 12, min(225, alpha)))
        pygame.draw.rect(surf, (*Colors.YELLOW_WARN, alpha),
                         surf.get_rect(),
                         width=max(1, scale_ui(2)),
                         border_radius=scale_ui(8))
        self.screen.blit(surf, rect.topleft)

        text_surf = font.render(text, True, Colors.YELLOW_WARN)
        text_surf.set_alpha(alpha)
        self.screen.blit(text_surf, text_surf.get_rect(center=rect.center))

    def _render_pause(self):
        """Кликабельный экран паузы поверх игрового мира."""
        self._ensure_pause_ui()

        # Полупрозрачный оверлей
        overlay = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        self.screen.blit(overlay, (0, 0))

        # Индикатор читов в левом верхнем углу меню паузы.
        # В отличие от плашки над инвентарём — НЕ пропадает, пока читы включены.
        if self.cheats_enabled:
            badge_text = t("cheats_indicator")
            badge_font = self.font_small
            btw, bth = badge_font.size(badge_text)
            pad = scale_ui(9)
            badge = pygame.Rect(scale_ui(12), scale_ui(12),
                                btw + pad * 2, bth + pad * 2)
            pygame.draw.rect(self.screen, (30, 22, 18), badge,
                             border_radius=scale_ui(6))
            pygame.draw.rect(self.screen, Colors.YELLOW_WARN, badge,
                             width=max(1, scale_ui(2)),
                             border_radius=scale_ui(6))
            draw_text(self.screen, badge_text,
                      badge.centerx, badge.centery,
                      badge_font, Colors.YELLOW_WARN, anchor="center")

        sw, sh = self.screen.get_size()
        if self._pause_screen == 'settings':
            buttons = self._pause_settings_buttons
            first = self._pause_sliders[0].rect
            last = buttons[-1].rect
            panel = pygame.Rect(
                first.x - scale_ui(32), first.y - scale_ui(44),
                first.w + scale_ui(64),
                last.bottom - first.y + scale_ui(78),
            )
            self._draw_ui_panel(self.screen, panel)
            draw_text(self.screen, t("settings_title"), sw // 2,
                      panel.y + scale_ui(16), self.font_large,
                      Colors.UI_HIGHLIGHT, anchor="center")
            for slider in self._pause_sliders:
                slider.render(self.screen)
            for button in buttons:
                button.render(self.screen)
            return

        buttons = self._pause_buttons
        first = buttons[0].rect
        last = buttons[-1].rect
        panel = pygame.Rect(
            first.x - scale_ui(30), first.y - scale_ui(76),
            first.w + scale_ui(60),
            last.bottom - first.y + scale_ui(112),
        )
        self._draw_ui_panel(self.screen, panel)
        draw_text(self.screen, t("pause_title"), sw // 2,
                  panel.y + scale_ui(28), self.font_large,
                  Colors.UI_HIGHLIGHT, anchor="center")
        for button in buttons:
            button.render(self.screen)

        draw_text(self.screen, t("pause_hint"), sw // 2,
                  panel.bottom - scale_ui(18), self.font_small,
                  Colors.UI_TEXT_DIM, anchor="center")

        # Сетевой статус оставляем видимым, но не вмешиваем в кнопки.
        if self.network_server:
            status = f"HOST (port {self.network_server.port})"
        elif self.network_client:
            st = getattr(self.network_client, 'status', None)
            if st == 'connected':
                status = "CONNECTED"
            elif st == 'reconnecting':
                attempts = getattr(self.network_client, 'reconnect_attempts', 0)
                limit = getattr(self.network_client, 'max_reconnect_attempts', 0)
                status = f"RECONNECTING... ({attempts}/{limit})"
            elif st == 'error':
                status = "CONNECTION LOST"
            elif st == 'connecting':
                status = "CONNECTING..."
            else:
                status = "DISCONNECTED"
        else:
            status = None
        if status:
            draw_text(self.screen, status, sw // 2,
                      panel.bottom + scale_ui(18), self.font_small,
                      Colors.UI_HIGHLIGHT, anchor="center")

    def _draw_ui_panel(self, surface, rect):
        """Панель паузы в стиле MainMenu без зависимости от MainMenu."""
        radius = scale_ui(12)
        shadow = pygame.Rect(rect.x + scale_ui(3), rect.y + scale_ui(4),
                             rect.w, rect.h)
        pygame.draw.rect(surface, Colors.UI_SHADOW, shadow,
                         border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_PANEL, rect,
                         border_radius=radius)
        pygame.draw.rect(surface, Colors.UI_BORDER_DIM, rect,
                         width=max(1, scale_ui(2)), border_radius=radius)

    def _render_victory(self):
        """Экран победы."""
        overlay = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        self.screen.blit(overlay, (0, 0))

        sw, sh = self.screen.get_size()

        draw_text(self.screen, "ПОБЕДА!", sw // 2, sh // 2 - 100,
                  self.font_large, Colors.YELLOW_WARN, anchor="center")
        draw_text(self.screen, "Ракета успешно выведена на орбиту!",
                  sw // 2, sh // 2 - 50,
                  self.font_medium, Colors.UI_TEXT, anchor="center")

        # Статистика
        stats = self.combat.get_stats()
        game_time = self.pollution.game_time
        minutes = int(game_time // 60)
        hours = minutes // 60
        mins = minutes % 60

        y = sh // 2
        lines = [
            f"Время игры: {hours:02d}:{mins:02d}",
            f"Мицелидов уничтожено: {stats['total_kills']}",
            f"Зданий потеряно: {stats['buildings_lost']}",
            f"Эволюция: {self.pollution.get_evolution_display()}",
            f"Исследований: {len(self.research.get_completed_research())}",
        ]
        for i, line in enumerate(lines):
            draw_text(self.screen, line, sw // 2, y + i * 28,
                      self.font_medium, Colors.UI_TEXT_DIM, anchor="center")

        draw_text(self.screen, "ESC — продолжить в песочнице",
                  sw // 2, sh // 2 + 180,
                  self.font_small, Colors.UI_TEXT_DIM, anchor="center")

    def _render_loading(self):
        """Экран загрузки с прогрессом."""
        sw, sh = self.screen.get_size()
        self.screen.fill(Colors.UI_BG)

        draw_text(self.screen, "Генерация мира", sw // 2, sh // 2 - 60,
                  self.font_large, Colors.UI_HIGHLIGHT, anchor="center")

        # Сообщение
        msg = getattr(self, '_loading_message', 'Загрузка...')
        draw_text(self.screen, msg, sw // 2, sh // 2 - 15,
                  self.font_small, Colors.UI_TEXT_DIM, anchor="center")

        # Полоска прогресса
        progress = getattr(self, '_loading_progress', 0.0)
        bar_w = 400
        bar_h = 24
        bar_x = sw // 2 - bar_w // 2
        bar_y = sh // 2 + 15
        from utils import draw_progress_bar
        draw_progress_bar(self.screen, bar_x, bar_y, bar_w, bar_h,
                          progress, Colors.UI_HIGHLIGHT)

        # Процент
        pct = f"{int(progress * 100)}%"
        draw_text(self.screen, pct, sw // 2, bar_y + bar_h + 10,
                  self.font_medium, Colors.UI_TEXT, anchor="center")

        # Подсказка
        draw_text(self.screen, "Пожалуйста, подождите...",
                  sw // 2, sh // 2 + 80,
                  self.font_small, Colors.UI_TEXT_DIM, anchor="center")

        # Ошибка
        error = getattr(self, '_loading_error', None)
        if error:
            draw_text(self.screen, f"Ошибка: {error}",
                      sw // 2, sh // 2 + 110,
                      self.font_small, Colors.RED_WARN, anchor="center")

    def _render_debug(self):
        """Дебаг-информация (F3)."""
        fps = self.clock.get_fps()
        x, y = 10, 10
        line_h = 16

        # Фон для читаемости
        debug_h = 250
        debug_surf = pygame.Surface((260, debug_h), pygame.SRCALPHA)
        debug_surf.fill((0, 0, 0, 160))
        self.screen.blit(debug_surf, (x - 5, y - 5))

        infos = [
            f"FPS: {fps:.0f}",
            f"Pos: ({self.player.x:.0f}, {self.player.y:.0f})",
            f"Tile: {self.player.get_tile_pos()}",
            f"Zoom: {self.camera.zoom:.2f}",
            f"Buildings: {len(self.grid.all_buildings)}",
            f"Trees: {len(self.tree_manager.trees)}",
            f"Mycelids: {len(self.biters.parasites)}",
            f"Colonies: {len(self.biters.colonies)}",
            f"Evolution: {self.pollution.get_evolution_display()}",
            f"Pollution: {self.pollution.total_pollution:.0f}",
            f"Active chunks: {len(self.grid.active_chunks)}",
            f"Bullets: {len(self.combat.bullet_pool.get_active())}",
            f"Networks: {len(self.power_grid.networks)}",
        ]

        # Мультиплеер
        if self.network_client and self.network_client.connected:
            infos.append(f"Ping: {self.network_client.ping}ms")
            infos.append(f"Remote players: {len(self.network_client.remote_players)}")
        if self.network_server:
            infos.append(f"Server players: {self.network_server.get_player_count()}")

        for i, info in enumerate(infos):
            draw_text(self.screen, info, x, y + i * line_h,
                      self.font_tiny, Colors.UI_TEXT)

        # Статистика рендера
        if self._world_renderer:
            render_stats = self.world_renderer.get_stats_text()
            offset = len(infos)
            for j, line in enumerate(render_stats):
                draw_text(self.screen, line, x, y + (offset + j) * line_h,
                          self.font_tiny, Colors.UI_TEXT)
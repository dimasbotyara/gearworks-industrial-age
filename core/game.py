"""
core/game.py — Главный игровой цикл, управление состояниями.
Связывает все системы воедино.
"""
import logging
import math
import time

import pygame
from config import (
    TILE_SIZE, Direction, ItemType,
    PLACEABLE_SIZES, Colors, BUILDING_MINE_TIMES, PLAYER_BUILD_RANGE,
    PLAYER_MINING_RANGE, COLONY_MANUAL_MINE_SECONDS, HOTBAR_SLOTS,
    GAME_VERSION_LABEL, VEHICLE_FUEL_PER_COAL, VEHICLE_PICKUP_SECONDS
)
from core.system_info import collect_system_info, format_overlay_lines
from core.camera import Camera
from core.input_manager import InputManager
from core.sound_manager import SoundManager
from entities.player import Player
from entities.dropped_items import DroppedItemManager, PICKUP_RADIUS
from entities.building_inventory import building_dismantle_contents
from entities.vehicles import VEHICLE_CLASSES, VehicleManager, Tank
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
from buildings.chest import Chest
from buildings.sign import Sign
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
from renderer.lucide_icons import get_lucide_icon
from utils import draw_text, create_font, draw_progress_bar, scale_ui, distance_tile
from core.translations import research_name, t


logger = logging.getLogger("gearworks.game")


class GameState:
    MENU = "menu"
    PLAYING = "playing"
    PAUSED = "paused"
    INVENTORY = "inventory"
    RESEARCH = "research"
    VICTORY = "victory"
    LOADING = "loading"


# Сколько секунд экран генерации показывает готовый мир («11.5 с»),
# прежде чем передать управление игре.
LOADING_HOLD_TIME = 0.9
# Сколько этапов генерации показывать списком (старые уезжают вверх).
LOADING_STAGE_LINES = 5

# Цвет «бегущего» блика на полосе прогресса: gruvbox yellow (#fabd2f).
# Плотная альфа, чтобы блик читался и на оранжевой заливке, и на сером
# треке, но не выцветал в белую полоску.
LOADING_SHEEN_COLOR = (250, 189, 47, 190)

# ---- Защита от «замуровывания» игрока ----
# Сколько секунд игрок должен простоять не в силах сдвинуться, прежде чем
# его перенесёт на безопасную клетку.
UNSTICK_DELAY_SECONDS = 2.0
# Насколько далеко может «выбросить» спасение. Жёсткий предел: никаких
# телепортов на сотни клеток — только соседняя свободная земля.
UNSTICK_SEARCH_TILES = 6
# До борта машины не дальше стольких пикселей, чтобы сесть.
VEHICLE_REACH = 44
# Пауза после спасения, чтобы перенос нельзя было спамить.
UNSTICK_COOLDOWN_SECONDS = 3.0
# Если вокруг игрока есть хотя бы столько проходимых клеток подряд, он не
# заперт — это обычная стена, и телепорт не нужен.
UNSTICK_REGION_LIMIT = 24


def format_seconds(value) -> str:
    """Секунды с одним знаком после точки: 11.5, 0.4, 127.0.

    Один десятичный знак — чтобы таймер не «дёргался» и читался как
    в примере из интерфейса (11.5 с).
    """
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = 0.0
    if seconds != seconds or seconds < 0:  # NaN/отрицательное
        seconds = 0.0
    return f"{seconds:.1f}"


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
    ItemType.CHEST: lambda tx, ty, r: Chest(tx, ty, r),
    ItemType.SIGN: lambda tx, ty, r: Sign(tx, ty, r),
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
        # Сглаженное время кадра по частям — для дебаг-оверлея (F3). Помогает
        # понять, что именно проседает на конкретной машине: логика, рендер
        # или перестройка чанков, — вместо догадок.
        self._perf_update_ms = 0.0
        self._perf_render_ms = 0.0
        # Z: тап выбрасывает один предмет, удержание — весь слот целиком.
        # _drop_hold_target помнит, что именно было выброшено нажатием
        # ('slot' — слот быстрого доступа, 'cursor' — стопка на курсоре).
        self._drop_hold_time = 0.0
        self._drop_hold_done = False
        self._drop_hold_target = None
        self._drop_hold_slot = -1
        # Автовыход из застрявшего положения (здание поставили прямо на
        # игрока, его обнесли стенами и т.п.).
        self._stuck_time = 0.0
        self._stuck_watch_pos = None
        self._unstick_cooldown = 0.0

        # Внутриигровая консоль и читы.
        # Читы привязаны к миру/сохранению, а не к игре целиком.
        self._console = None
        self.cheats_enabled = False
        self.cheats_banner_timer = 0.0   # 5-секундная плашка над инвентарём
        self.session_time = 0.0
        self.show_fps = bool(settings.get('show_fps', False))
        self.show_minimap = bool(settings.get('show_minimap', True))
        self.muted = bool(settings.get('muted', False))
        self._mute_restore_volume = None

        # Автосохранение настроек: любое изменение помечает «грязным»,
        # а update() сохраняет их с небольшой задержкой (дебаунс).
        self._settings_save_pending = False
        self._settings_save_timer = 0.0

        # Короткое сообщение поверх мира: «нет снарядов», «изучено» и т.п.
        self.notice_text = ''
        self.notice_color = Colors.YELLOW_WARN
        self.notice_timer = 0.0
        # Пустая машина, которую игрок забирает правой кнопкой
        self._vehicle_pickup_target = None
        self._vehicle_sync_timer = 0.0
        self._vehicle_trigger_held = False

        # Ввод (привязки клавиш читаются из settings["keybinds"])
        self.input = InputManager(settings)

        # Звук
        self.sound = SoundManager(settings)

        # Камера
        self.camera = Camera(screen.get_width(), screen.get_height())
        self.camera.zoom_speed = float(settings.get('zoom_speed', 0.1))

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
        # Таймер генерации: старт по perf_counter, итог в секундах.
        self._loading_started_at = None
        self._loading_elapsed = 0.0
        self._loading_final_time = None
        self._loading_hold = 0.0
        self._loading_stages = []       # пройденные этапы (по сообщениям)
        # Кэш блика на полосе прогресса: спрайт, круглая маска и рабочая
        # поверхность пересобираются только при смене размера полосы.
        self._loading_sheen_cache = {}
        self._loading_anim = 0.0        # анимация шестерни/полосы
        self.last_world_gen_time = None  # время последней генерации, сек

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
        self._sign_ui = None
        self._minimap = None
        self._chat = None
        self._world_renderer = None

        # Пауза: отдельный кликабельный экран поверх игрового мира.
        # Меню паузы не зависит от горячих клавиш — мышью доступны
        # продолжение, настройки, главное меню и выход из приложения.
        # Настройки паузы использует тот же SettingsScreen, что и главное
        # меню (ui/settings_screen.py).
        self._pause_screen = 'main'
        self._pause_buttons = None
        self._pause_settings = None

        # Метаданные мира
        self.world_meta = None

        # Состояние строительства
        self.last_built_tile = None
        self.last_demolished_tile = None
        # Drag-to-build включается только «свежим» нажатием ЛКМ в мире.
        # Иначе выбор здания на хотбаре (клик мышью или цифра, пока кнопка
        # ещё зажата) мгновенно ставил постройку под курсором.
        self._build_drag_active = False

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

    @property
    def sign_ui(self):
        if self._sign_ui is None:
            from ui.sign_ui import SignUI
            self._sign_ui = SignUI(self)
        return self._sign_ui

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
                   self._sign_ui, self._minimap, self._chat, self._console):
            refresh = getattr(ui, 'refresh_fonts', None)
            if callable(refresh):
                refresh()
        if self._menu is not None:
            self._menu.refresh_fonts()
        if self._pause_settings is not None:
            self._pause_settings.refresh_fonts()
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
        Настройки паузы рисует отдельный SettingsScreen (см. pause_settings).
        """
        from ui.menu import Button

        if self._pause_buttons is None:
            self._pause_buttons = [
                Button(t("pause_continue"), 'continue', self.font_medium),
                Button(t("pause_settings"), 'settings', self.font_medium),
                Button(t("pause_main_menu"), 'main_menu', self.font_medium),
                Button(t("pause_quit"), 'quit', self.font_medium),
            ]

        sw, sh = self.screen.get_size()
        btn_w = max(scale_ui(300), min(scale_ui(440), int(sw * 0.30)))
        btn_h = scale_ui(50)
        gap = scale_ui(12)
        cx = sw // 2
        y = int(sh * 0.30)
        for button in self._pause_buttons:
            button.font = self.font_medium
            button.rect = pygame.Rect(cx - btn_w // 2, y, btn_w, btn_h)
            y += btn_h + gap

        # Переводим надписи при смене языка без пересоздания UI.
        self._pause_buttons[0].text = t("pause_continue")
        self._pause_buttons[1].text = t("pause_settings")
        self._pause_buttons[2].text = t("pause_main_menu")
        self._pause_buttons[3].text = t("pause_quit")

    @property
    def pause_settings(self):
        """Экран настроек, используемый поверх паузы."""
        if self._pause_settings is None:
            from ui.settings_screen import SettingsScreen
            self._pause_settings = SettingsScreen(self)
        return self._pause_settings

    # ================================================================
    # АВТОСОХРАНЕНИЕ НАСТРОЕК
    # ================================================================
    def mark_settings_dirty(self):
        """Пометить настройки изменёнными (сохранение — с дебаунсом)."""
        self._settings_save_pending = True
        self._settings_save_timer = 0.45

    def flush_settings_save(self):
        """Сохранить настройки немедленно (выход из экрана настроек)."""
        self._settings_save_pending = False
        self._settings_save_timer = 0.0
        try:
            self.settings_manager.save(self.settings)
        except Exception:
            logger.warning("Could not save user settings.", exc_info=True)

    def _settings_autosave_tick(self, dt: float):
        """Отложенное сохранение настроек (вызывается каждый кадр)."""
        if not self._settings_save_pending:
            return
        self._settings_save_timer -= dt
        if self._settings_save_timer <= 0:
            self.flush_settings_save()

    def _pause_settings_input(self):
        """Ввод экрана настроек в паузе. 'back' — возврат в меню паузы."""
        result = self.pause_settings.handle_input(self.input)
        if result == 'back':
            self.flush_settings_save()
            self._pause_screen = 'main'
            return 'back'
        return None

    def _handle_pause_input(self) -> str:
        """Обработать мышь/клавиатуру в меню паузы."""
        self._ensure_pause_ui()
        clicked = self.input.mouse_left_pressed
        mouse_pos = self.input.mouse_screen

        if self._pause_screen == 'settings':
            self._pause_settings_input()
            return None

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
                self.flush_settings_save()
                self.disconnect_network()
                self._pause_screen = 'main'
                self.menu.screen = 'main'
                self.state = GameState.MENU
                return None
            if result == 'quit':
                self.flush_settings_save()
                self.disconnect_network()
                return 'quit'
        return None

    # ================================================================
    # ОБРАБОТКА СОБЫТИЙ
    # ================================================================
    def handle_events(self, events) -> bool:
        """Обработка событий. Возвращает False для выхода."""
        console_open = self._console is not None and self._console.visible
        sign_open = self._sign_ui is not None and self._sign_ui.visible
        self.input.update(
            events,
            self.camera if (self.state == GameState.PLAYING
                            and not console_open
                            and not sign_open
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

        if self._sign_ui is not None and self._sign_ui.visible:
            self._sign_ui.handle_input(self.input)
            return True

        # Обработка по состояниям
        if self.state == GameState.MENU:
            result = self.menu.handle_input(self.input)
            if result == 'quit':
                return False
            elif result == 'start':
                self._pending_multiplayer = None
                self.disconnect_network()
                self.start_new_game(
                    seed=getattr(self.menu, 'new_world_seed', None),
                    world_name=getattr(self.menu, 'new_world_name', 'New World'),
                    cheats_enabled=getattr(self.menu, 'new_world_cheats', False),
                )
            elif result == 'load':
                self._pending_multiplayer = None
                self.disconnect_network()
                filename = getattr(self.menu, 'selected_save_filename', None)
                if filename:
                    self.load_game(filename)
            elif result == 'host_game':
                self.disconnect_network()
                port = int(getattr(self, '_mp_port', self.settings.get('mp_port', 7777)))
                self._pending_multiplayer = ('host', port)
                self.start_new_game()
            elif result == 'join_game':
                self.disconnect_network()
                host = str(getattr(self, '_mp_address', self.settings.get('mp_address', '127.0.0.1')))
                port = int(getattr(self, '_mp_port', self.settings.get('mp_port', 7777)))
                self._pending_multiplayer = ('join', host, port)
                self.start_new_game()

        elif self.state == GameState.PLAYING:
            self._handle_playing_input()

        elif self.state == GameState.PAUSED:
            if self.input.is_action('escape'):
                if self._pause_screen == 'settings':
                    # Закрывает открытый список/модалку либо возвращает
                    # обратно в меню паузы.
                    self._pause_settings_input()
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
            if (self.input.is_action('escape')
                    and self.inventory_ui.research.visible):
                self.inventory_ui.research.close()
            elif self.input.is_action('escape') or self.input.is_action('inventory'):
                self.inventory_ui.research.close()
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
        # Режим строительства всегда следует за выбранным стеком: опустевший
        # стек убирает призрак, а снова наполненный — возвращает его, без
        # повторного переключения слота (раньше выбор «залипал» без постройки).
        # Из машины не строят: иначе ЛКМ ставила бы здание вместо выстрела.
        self.input.sync_build_selection(
            None if self.player.in_vehicle else item_type)
        return item_type

    def _drop_cursor_item(self, player=None) -> bool:
        player = player or self.player
        cursor = getattr(player, 'cursor_stack', None) if player else None
        if cursor is None or cursor.is_empty():
            return False
        self._spawn_world_drop(cursor.item_type, cursor.count)
        cursor.clear()
        self._drop_hold_target = 'cursor'
        if self.sound:
            self.sound.play('ui_click')
        return True

    def _drop_selected_stack(self, index=None) -> bool:
        """Выбросить весь выбранный слот целиком (удержание клавиши Z)."""
        if not self.player:
            return False
        if index is None:
            index = getattr(self.player, 'selected_hotbar_slot', -1)
        if not 0 <= index < min(HOTBAR_SLOTS, self.player.inventory.size):
            return False
        slot = self.player.inventory.slots[index]
        if slot.is_empty():
            self._sync_hotbar_selection()
            return False
        item_type, count = slot.item_type, slot.count
        slot.clear()
        self._sync_hotbar_selection()
        self._spawn_world_drop(item_type, count)
        if self.sound:
            self.sound.play('ui_click')
        return True

    def _drop_hold_delay(self) -> float:
        """Сколько держать Z, чтобы сработал сброс всего слота."""
        return 0.3

    def _update_drop_hold(self, dt: float):
        """Удержание клавиши выброса: слот уходит целиком.

        Одиночное нажатие по-прежнему выбрасывает один предмет — так
        случайный тап не опустошает слот. Если клавишу держат, через
        короткую паузу выбрасывается всё, что осталось в слоте.
        """
        if not self.input.is_action_held('drop_item'):
            self._drop_hold_time = 0.0
            self._drop_hold_done = False
            self._drop_hold_target = None
            self._drop_hold_slot = -1
            return
        if self._drop_hold_done:
            return
        self._drop_hold_time += dt
        if self._drop_hold_time < self._drop_hold_delay():
            return
        self._drop_hold_done = True
        # Досыпаем только тот слот, из которого уже улетел предмет. Стопку
        # на курсоре нажатие выбрасывает целиком, повторять нечего.
        if self._drop_hold_target == 'slot':
            self._drop_selected_stack(self._drop_hold_slot)
        self._drop_hold_target = None

    def _drop_selected_item(self) -> bool:
        """Drop one item from the selected physical quickbar stack."""
        if not self.player:
            return False
        index = getattr(self.player, 'selected_hotbar_slot', -1)
        if not 0 <= index < min(HOTBAR_SLOTS, self.player.inventory.size):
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
        self._drop_hold_target = 'slot'
        self._drop_hold_slot = index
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

        # ESC — пауза (режим строительства Esc не закрывает: из него
        # выходят только выбором другого предмета).
        if inp.is_action('escape'):
            if self.building_ui.visible:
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
            self.state = GameState.INVENTORY
            return

        if inp.is_action('interact'):
            if self.player.in_vehicle:
                self._leave_vehicle()
            else:
                vehicle = self.vehicles.get_reachable(
                    self.player.x, self.player.y, VEHICLE_REACH
                )
                if vehicle:
                    self._enter_vehicle(vehicle)
                else:
                    tx, ty = inp.mouse_tile
                    building = self.grid.get_building_at(tx, ty)
                    if building:
                        if self._building_in_interaction_range(building):
                            if isinstance(building, Sign):
                                self.sign_ui.open(building)
                            else:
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
                    if isinstance(building, Sign):
                        self.sign_ui.open(building)
                    else:
                        self.building_ui.open(building)
                else:
                    self.sound.play('ui_error')
                return

        # Z drops one item from the selected real quickbar slot in the world.
        if inp.is_action('drop_item'):
            self._drop_selected_item()

        # Чат (Enter в мультиплеере)
        if inp.is_action('enter'):
            if self.network_server or (
                    self.network_client and self.network_client.connected):
                self.chat.open(inp)
                return

        # Поворот R (уже обработан в InputManager, просто для звука)
        if inp.is_action('rotate') and inp.build_item:
            pass

        # Пипетка Q selects a building only when it occupies a physical
        # quickbar slot, keeping all item selection tied to the first eight.
        if inp.is_action('pipette'):
            tx, ty = inp.mouse_tile
            building = self.grid.get_building_at(tx, ty)
            if building:
                slot = self.player.inventory.get_first_slot_with(
                    building.item_type
                )
                if 0 <= slot < HOTBAR_SLOTS:
                    self.player.selected_hotbar_slot = -1
                    self._handle_hotbar(slot)

        hotbar = inp.get_action('hotbar')
        if hotbar is not None:
            self._handle_hotbar(hotbar)

        selected = self.player.selected_item
        if self.player.in_vehicle:
            self._handle_vehicle_weapons(hotbar_clicked)
        elif (inp.is_action('shoot') and
                self.player.weapon in (ItemType.PISTOL, ItemType.RIFLE)):
            self._handle_shooting(temporary=True)
        elif inp.mouse_left and not inp.build_item and not hotbar_clicked:
            if selected in (ItemType.PISTOL, ItemType.RIFLE):
                # Pistols fire once per click; rifles keep firing while held.
                if inp.mouse_left_pressed or selected == ItemType.RIFLE:
                    self._handle_shooting()
            elif selected in (ItemType.AXE, ItemType.PICKAXE):
                self._handle_natural_mining(
                    is_drag=not inp.mouse_left_pressed
                )

        # ЛКМ — постройка (включая drag-to-build).
        # Сессия перетаскивания начинается только со свежего нажатия ЛКМ в
        # мире: выбор здания на хотбаре при уже зажатой кнопке не должен
        # ставить постройку под курсором в следующем кадре.
        if inp.mouse_left and inp.build_item and not hotbar_clicked:
            if inp.mouse_left_pressed:
                self._build_drag_active = True
            if self._build_drag_active:
                is_drag = not inp.mouse_left_pressed
                self._handle_build(is_drag=is_drag)
        elif not inp.mouse_left or hotbar_clicked:
            self.last_built_tile = None
            self._build_drag_active = False

        self._vehicle_pickup_target = None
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
            self._fire_vehicle_weapon()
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
                self._sync_shot(bullet_data, weapon or 'pistol')

    def _handle_vehicle_weapons(self, hotbar_clicked: bool):
        """ЛКМ — главное оружие машины, пробел — пулемёт. Можно удерживать."""
        inp = self.input
        if inp.mouse_left_pressed:
            # Зажатая на хотбаре кнопка не должна стрелять после увода мыши.
            self._vehicle_trigger_held = not hotbar_clicked
        elif not inp.mouse_left:
            self._vehicle_trigger_held = False
        if self._vehicle_trigger_held:
            self._fire_vehicle_weapon(warn=inp.mouse_left_pressed)
        if inp.is_action('shoot') or inp.is_action_held('shoot'):
            self._fire_vehicle_weapon(secondary=True,
                                      warn=inp.is_action('shoot'))

    def _fire_vehicle_weapon(self, secondary=False, warn=True):
        vehicle = self.player.in_vehicle
        cannon = isinstance(vehicle, Tank) and not secondary
        ammo = ItemType.TANK_SHELL if cannon else ItemType.AMMO_NORMAL
        if vehicle.count_supply(ammo) <= 0:
            if warn:
                self.show_notice(
                    t('vehicle_no_shells' if cannon else 'vehicle_no_ammo'),
                    Colors.RED_WARN)
                self.sound.play('ui_error')
            return
        fire = vehicle.shoot_secondary if secondary else vehicle.shoot
        bullet_data = fire(*self.input.mouse_world)
        if not bullet_data:
            return
        self.combat.fire_bullet(bullet_data)
        self.sound.play('tank_cannon' if cannon else 'pistol_shot')
        self._emit_shot_particles(bullet_data, bullet_data['angle'],
                                  rifle=cannon)
        self._sync_shot(bullet_data, 'tank_cannon' if cannon else 'vehicle')

    def show_notice(self, text: str, color=Colors.YELLOW_WARN,
                    duration: float = 2.5):
        """Показать короткое сообщение в верхней части экрана."""
        self.notice_text = text
        self.notice_color = color
        self.notice_timer = duration

    # ---- Транспорт ----
    def _enter_vehicle(self, vehicle):
        self.player.stop_mining()
        self.player.clear_active_tool()
        self.player.clear_temporary_weapon()
        self._cancel_demolish()
        self.input.cancel_building()
        self._vehicle_trigger_held = False
        self.player.enter_vehicle(vehicle)
        self._sync_vehicle(vehicle)
        if vehicle.fuel <= 0 and vehicle.count_supply(ItemType.COAL) <= 0:
            self.show_notice(t('vehicle_no_fuel'), Colors.RED_WARN)

    def _leave_vehicle(self):
        """Выйти рядом с бортом, но не в воду и не внутрь здания."""
        player = self.player
        vehicle = player.in_vehicle
        player.exit_vehicle()
        if (self.grid is not None and
                self._body_is_blocked(player.x, player.y, player.radius)):
            spot = self.find_safe_tile(vehicle.x, vehicle.y, player.radius,
                                       ignore=player)
            player.x, player.y = spot or (vehicle.x, vehicle.y)
        self._sync_vehicle(vehicle)

    def _place_vehicle(self, item_type, tx, ty, rotation):
        """Поставить машину из инвентаря носом по направлению призрака."""
        width, height = PLACEABLE_SIZES[item_type]
        vehicle = VEHICLE_CLASSES[item_type](
            (tx + width / 2) * TILE_SIZE, (ty + height / 2) * TILE_SIZE)
        vehicle.face(rotation)
        self.vehicles.add_vehicle(vehicle)
        self.player.inventory.remove_item(item_type, 1)
        self._sync_hotbar_selection()
        self.sound.play('build_place')
        self._sync_vehicle(vehicle)
        self.show_notice(t('vehicle_placed'), Colors.UI_HIGHLIGHT)

    def _find_vehicle_to_pick_up(self):
        """Пустая машина под курсором, до которой игрок дотягивается."""
        if self.player.in_vehicle or not self.vehicles:
            return None
        vehicle = self.vehicles.get_reachable(*self.input.mouse_world, 0)
        if vehicle is None or math.hypot(
                vehicle.x - self.player.x, vehicle.y - self.player.y) > (
                PLAYER_MINING_RANGE * TILE_SIZE + vehicle.collision_radius):
            return None
        return vehicle

    def _update_vehicle_pickup(self, dt):
        """Удерживаемая ПКМ складывает пустую машину обратно в инвентарь."""
        target = self._vehicle_pickup_target
        for vehicle in self.vehicles.vehicles:
            if vehicle is not target:
                vehicle.pickup_progress = 0.0
        if target is None:
            return
        target.pickup_progress += dt / VEHICLE_PICKUP_SECONDS
        if target.pickup_progress < 1.0:
            return
        self._vehicle_pickup_target = None
        self.vehicles.remove_vehicle(target)
        contents = [(target.item_type, 1),
                    (ItemType.COAL, int(target.fuel // VEHICLE_FUEL_PER_COAL))]
        contents += [(stack.item_type, stack.count)
                     for stack in target.inventory.slots
                     if not stack.is_empty()]
        for item_type, count in contents:
            overflow = (self.player.inventory.add_item(item_type, count)
                        if count > 0 else 0)
            if overflow:
                self._spawn_world_drop(item_type, overflow)
        self._sync_hotbar_selection()
        self._sync_vehicle(target, gone=True)

    def _sync_vehicle(self, vehicle, gone=False):
        """Рассказать остальным игрокам, где машина и кто за рулём."""
        if not (self.network_client or self.network_server):
            return
        driving = vehicle.driver is not None
        data = {'vehicle': vehicle.to_net(with_inventory=not driving),
                'driving': driving, 'gone': gone}
        if self.network_client:
            self.network_client.send_vehicle(data)
        else:
            from network.protocol import MessageType, encode
            self.network_server.queue_broadcast(
                encode(MessageType.VEHICLE_STATE, dict(data, id='host')))

    def _update_vehicle_sync(self, dt):
        vehicle = self.player.in_vehicle
        self._vehicle_sync_timer += dt
        if vehicle is None or self._vehicle_sync_timer < 0.1:
            return
        self._vehicle_sync_timer = 0.0
        self._sync_vehicle(vehicle)

    # ---- Исследования ----
    def choose_research(self, key) -> bool:
        """Начать исследование; None — поставить текущее на паузу."""
        if key is None:
            self.research.cancel_research()
        elif not self.research.select_research(key):
            return False
        if self.network_client:
            self.network_client.send_research(key)
        return True

    def _announce_research(self, key):
        self.sound.play('research_complete')
        self.show_notice(
            t('research_done').format(name=research_name(key)),
            Colors.UI_HIGHLIGHT, 5.0)

    def _sync_shot(self, bullet_data: dict, weapon: str):
        """Показать выстрел остальным игрокам (и с клиента, и с хоста)."""
        shot = (bullet_data['x'], bullet_data['y'],
                bullet_data['angle'], weapon)
        if self.network_client:
            self.network_client.send_shoot(*shot)
        elif self.network_server:
            from network.protocol import make_shoot
            self.network_server.queue_broadcast(make_shoot('host', *shot))

    def _handle_hotbar(self, slot: int):
        """Select or deselect one of the first eight physical inventory slots."""
        if not 0 <= slot < HOTBAR_SLOTS or not self.player:
            return False

        player = self.player
        player.clear_active_tool()
        player.clear_temporary_weapon()
        self.input.cancel_building()
        # Новый выбор слота — новая сессия строительства: зажатая ЛКМ,
        # которой кликнули по хотбару, не должна мгновенно строить.
        self._build_drag_active = False
        self.last_built_tile = None

        if player.selected_hotbar_slot == slot:
            player.selected_hotbar_slot = -1
            player.selected_item = None
            return False

        player.selected_hotbar_slot = slot
        stack = player.inventory.slots[slot]
        item_type = None if stack.is_empty() else stack.item_type
        player.selected_item = item_type
        if item_type in PLACEABLE_SIZES and not player.in_vehicle:
            self.input.select_building(item_type)
        return item_type is not None

    # ================================================================
    # «НЕ СТРОИТЬ НА ИГРОКЕ» И АВТОВЫХОД ИЗ ЗАСТРЯВШЕГО ПОЛОЖЕНИЯ
    # ================================================================
    def _player_bodies(self) -> list:
        """Круги (x, y, r) всех игроков: локального и удалённых."""
        bodies = []
        default_r = float(getattr(self.player, 'radius', 10) or 10)
        if self.player:
            bodies.append((float(self.player.x), float(self.player.y),
                           default_r))
        client = self.network_client
        remote = getattr(client, 'remote_players', None) if client else None
        if isinstance(remote, dict):
            for other in remote.values():
                if getattr(other, 'in_vehicle', False):
                    continue
                try:
                    bodies.append((float(other.x), float(other.y), default_r))
                except (TypeError, ValueError):
                    continue
        server = self.network_server
        states = getattr(server, 'player_states', None) if server else None
        if isinstance(states, dict):
            for state in states.values():
                if not isinstance(state, dict) or state.get('v'):
                    continue
                try:
                    bodies.append((float(state.get('x', 0.0)),
                                   float(state.get('y', 0.0)), default_r))
                except (TypeError, ValueError):
                    continue
        return bodies

    def _vehicle_bodies(self) -> list:
        """Круги (x, y, r) транспорта: под зданием он тоже застревает."""
        vehicles = (getattr(self.vehicles, 'vehicles', None)
                    if self.vehicles else None)
        bodies = []
        for vehicle in vehicles or ():
            if not getattr(vehicle, 'alive', False):
                continue
            radius = float(getattr(vehicle, 'collision_radius', 0.0) or 0.0) * 0.7
            if radius <= 0:
                continue
            try:
                bodies.append((float(vehicle.x), float(vehicle.y), radius))
            except (TypeError, ValueError):
                continue
        return bodies

    def _footprint_rect(self, tx, ty, item_type, rotation=0):
        """Прямоугольник здания в мировых пикселях."""
        w, h = PLACEABLE_SIZES.get(item_type, (1, 1))
        if rotation in (Direction.EAST, Direction.WEST):
            w, h = h, w
        left = tx * TILE_SIZE
        top = ty * TILE_SIZE
        return left, top, left + w * TILE_SIZE, top + h * TILE_SIZE

    @staticmethod
    def _rect_overlaps_bodies(rect, bodies) -> bool:
        left, top, right, bottom = rect
        for bx, by, br in bodies:
            nx = min(max(bx, left), right)
            ny = min(max(by, top), bottom)
            if math.hypot(bx - nx, by - ny) < br:
                return True
        return False

    def building_body_blocker(self, tx, ty, item_type, rotation=0):
        """Кто мешает постройке (ключ перевода) — или None, если место чистое."""
        rect = self._footprint_rect(tx, ty, item_type, rotation)
        if self._rect_overlaps_bodies(rect, self._player_bodies()):
            return 'build_on_player'
        if self._rect_overlaps_bodies(rect, self._vehicle_bodies()):
            return 'build_on_vehicle'
        return None

    # ---- Автовыход из застрявшего положения ----
    def _unstick_entity(self):
        """Кого спасаем: игрока или транспорт, в котором он сидит."""
        player = self.player
        if player is None:
            return None
        return player.in_vehicle or player

    @staticmethod
    def _entity_radius(entity) -> float:
        if hasattr(entity, 'collision_radius'):
            return max(2.0, float(entity.collision_radius) * 0.7)
        return max(2.0, float(getattr(entity, 'radius', 10) or 10))

    @staticmethod
    def _entity_wants_move(inp) -> bool:
        keys = getattr(inp, 'keys', None) or {}
        return any(keys.get(direction) for direction in
                   ('up', 'down', 'left', 'right'))

    def _body_is_blocked(self, x, y, radius, grid=None) -> bool:
        """Перекрывает ли тело непроходимые клетки (то есть замуровано)."""
        grid = grid if grid is not None else self.grid
        if grid is None:
            return False
        tx1 = int((x - radius) // TILE_SIZE)
        tx2 = int((x + radius) // TILE_SIZE)
        ty1 = int((y - radius) // TILE_SIZE)
        ty2 = int((y + radius) // TILE_SIZE)
        for ty in range(ty1, ty2 + 1):
            for tx in range(tx1, tx2 + 1):
                if not grid.is_passable(tx, ty):
                    return True
        return False

    def _reachable_tiles(self, tx, ty, limit=UNSTICK_REGION_LIMIT) -> int:
        """Сколько проходимых клеток связано с этой (не больше limit)."""
        grid = self.grid
        if grid is None or not grid.is_passable(tx, ty):
            return 0
        seen = {(tx, ty)}
        queue = [(tx, ty)]
        index = 0
        while index < len(queue) and len(seen) < limit:
            cx, cy = queue[index]
            index += 1
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = cx + dx, cy + dy
                if (nx, ny) in seen or not grid.is_passable(nx, ny):
                    continue
                seen.add((nx, ny))
                queue.append((nx, ny))
                if len(seen) >= limit:
                    break
        return len(seen)

    def _spot_is_safe(self, x, y, radius, ignore=None) -> bool:
        """Можно ли поставить тело в эту точку, ничего не задев."""
        if self.grid is None:
            return False
        if self._body_is_blocked(x, y, radius):
            return False
        if hasattr(self.grid, 'get_trees_near'):
            for tree in self.grid.get_trees_near(x, y, radius):
                if hasattr(tree, 'is_collidable'):
                    if not tree.is_collidable():
                        continue
                    tree_r = tree.get_collision_radius()
                else:
                    if not getattr(tree, 'alive', False):
                        continue
                    tree_r = max(4, tree.radius * 0.4)
                if tree_r <= 0:
                    continue
                if math.hypot(x - tree.wx, y - tree.wy) < radius + tree_r:
                    return False
        ignored = None
        if ignore is not None:
            ignored = (float(ignore.x), float(ignore.y))
        for bx, by, br in self._player_bodies() + self._vehicle_bodies():
            if ignored is not None and (bx, by) == ignored:
                continue
            if math.hypot(x - bx, y - by) < radius + br:
                return False
        return True

    def find_safe_tile(self, x, y, radius, max_tiles=UNSTICK_SEARCH_TILES,
                       ignore=None, min_region=UNSTICK_REGION_LIMIT):
        """Ближайшая безопасная точка в пределах max_tiles клеток или None.

        Радиус поиска ограничен жёстко: «спасательный» перенос не может
        утащить игрока на другой конец карты.
        """
        grid = self.grid
        if grid is None:
            return None
        ptx = int(x // TILE_SIZE)
        pty = int(y // TILE_SIZE)
        for ring in range(1, max_tiles + 1):
            candidates = []
            for dy in range(-ring, ring + 1):
                for dx in range(-ring, ring + 1):
                    if max(abs(dx), abs(dy)) != ring:
                        continue
                    candidates.append((ptx + dx, pty + dy))
            candidates.sort(key=lambda item: (item[0] - ptx) ** 2 +
                                              (item[1] - pty) ** 2)
            for tx, ty in candidates:
                if not grid.is_valid_tile(tx, ty):
                    continue
                if self._reachable_tiles(tx, ty) < min_region:
                    continue
                cx = tx * TILE_SIZE + TILE_SIZE / 2
                cy = ty * TILE_SIZE + TILE_SIZE / 2
                if self._spot_is_safe(cx, cy, radius, ignore=ignore):
                    return cx, cy
        return None

    def is_entity_stuck(self, entity=None) -> bool:
        """Заперто ли тело: замуровано или зажато в крошечной клетке."""
        entity = entity if entity is not None else self._unstick_entity()
        if entity is None or self.grid is None:
            return False
        radius = self._entity_radius(entity)
        if self._body_is_blocked(entity.x, entity.y, radius):
            return True
        region = self._reachable_tiles(int(entity.x // TILE_SIZE),
                                      int(entity.y // TILE_SIZE))
        return region < UNSTICK_REGION_LIMIT

    def rescue_stuck_entity(self, entity=None) -> bool:
        """Перенести застрявшее тело на безопасное место неподалёку."""
        entity = entity if entity is not None else self._unstick_entity()
        if entity is None or self.grid is None:
            return False
        if not self.is_entity_stuck(entity):
            return False
        radius = self._entity_radius(entity)
        current = self._reachable_tiles(int(entity.x // TILE_SIZE),
                                        int(entity.y // TILE_SIZE))
        min_region = min(UNSTICK_REGION_LIMIT, max(current + 1, 6))
        spot = self.find_safe_tile(entity.x, entity.y, radius,
                                   ignore=entity, min_region=min_region)
        if spot is None:
            return False
        # Страховка от «телепорта на сотни блоков».
        if math.hypot(spot[0] - entity.x, spot[1] - entity.y) > (
                UNSTICK_SEARCH_TILES * TILE_SIZE * 1.5):
            return False
        entity.x, entity.y = spot
        for attr in ('vx', 'vy'):
            if hasattr(entity, attr):
                setattr(entity, attr, 0.0)
        player = self.player
        if player is not None:
            player.stop_mining()
            player.clear_active_tool()
            if entity is player:
                player.add_floating_text(t('stuck_rescued'), player.x,
                                         player.y - 28, (255, 220, 120))
        camera = self.camera
        if camera is not None and hasattr(camera, 'snap_to'):
            camera.snap_to(spot[0], spot[1])
        self._unstick_cooldown = UNSTICK_COOLDOWN_SECONDS
        self._stuck_time = 0.0
        self._stuck_watch_pos = (entity.x, entity.y)
        logger.info("Unstick: moved stuck body to (%.1f, %.1f)",
                    spot[0], spot[1])
        return True

    def _update_unstick(self, dt: float):
        """Спасти игрока, который 2 секунды не может сдвинуться."""
        if self._unstick_cooldown > 0.0:
            self._unstick_cooldown = max(0.0, self._unstick_cooldown - dt)
        entity = self._unstick_entity()
        player = self.player
        if (entity is None or player is None
                or getattr(player, 'noclip', False)
                or not getattr(player, 'alive', True)):
            self._stuck_time = 0.0
            self._stuck_watch_pos = None
            return
        pos = (float(entity.x), float(entity.y))
        last = self._stuck_watch_pos
        self._stuck_watch_pos = pos
        if self._unstick_cooldown > 0.0:
            self._stuck_time = 0.0
            return
        radius = self._entity_radius(entity)
        if self._body_is_blocked(pos[0], pos[1], radius):
            # Замурован: сдвинуться нельзя в принципе, клавиши можно и не жать.
            self._stuck_time += dt
        else:
            moved = (math.hypot(pos[0] - last[0], pos[1] - last[1])
                     if last else 0.0)
            speed = moved / dt if dt > 0 else moved
            if speed > 8.0:
                self._stuck_time = 0.0
                return
            if not self._entity_wants_move(self.input):
                self._stuck_time = 0.0
                return
            self._stuck_time += dt
        if self._stuck_time < UNSTICK_DELAY_SECONDS:
            return
        self._stuck_time = 0.0
        self.rescue_stuck_entity(entity)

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

        if item_type not in PLACEABLE_SIZES:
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

        # Нельзя строить на игроке (в том числе под собой) или на транспорте:
        # такое здание замуровывает тело насмерть.
        if self.building_body_blocker(tx, ty, item_type, rotation):
            if not is_drag:
                self.sound.play('ui_error')
            return

        if item_type in VEHICLE_CLASSES:
            # Протянутая мышь не должна выставить колонну машин.
            if not is_drag:
                self._place_vehicle(item_type, tx, ty, rotation)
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
                if isinstance(building, Chest):
                    building._authority_client = True
                self.network_client.send_build(item_type, tx, ty, rotation)
            elif self.network_server:
                from network.protocol import make_build
                self.network_server.queue_broadcast(
                    make_build('host', item_type, tx, ty, rotation))

            # После установки таблички сразу открываем окно ввода текста
            if isinstance(building, Sign) and not is_drag:
                self.sign_ui.open(building)

    def _handle_right_click(self, is_drag=False):
        """RMB: use the required equipped tool on buildings or natural targets."""
        tx, ty = self.input.mouse_tile

        vehicle = self._find_vehicle_to_pick_up()
        if vehicle is not None:
            self._cancel_demolish()
            self.player.stop_mining()
            self.player.clear_active_tool()
            self._vehicle_pickup_target = vehicle
            return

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
        w, h = PLACEABLE_SIZES.get(item_type, (1, 1)) if item_type else (1, 1)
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
            if self.biters and self.biters.siege_mode:
                self.biters.deactivate_siege()
            self.rocket_silo = None
        self._invalidate_neighbors(removed.tx, removed.ty)
        if self._building_ui and self._building_ui.target_building is removed:
            self._building_ui.close()
        if self._sign_ui and self._sign_ui.target_sign is removed:
            self._sign_ui.close(save=False)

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
    def start_new_game(self, seed=None, world_name=None, cheats_enabled=False):
        """Начать новую игру; генерация работает в отдельном потоке."""
        import threading

        self.world_name = str(world_name or 'New World').strip() or 'New World'
        safe_name = ''.join(
            char for char in self.world_name
            if char.isalnum() or char in (' ', '-', '_')
        ).strip().replace(' ', '_')[:48]
        base_name = safe_name or 'world'
        self.world_save_filename = base_name + '.json'
        from paths import saves_path
        suffix = 2
        while (saves_path() / self.world_save_filename).exists():
            self.world_save_filename = f'{base_name}_{suffix}.json'
            suffix += 1
        logger.info(
            "Starting world '%s' generation in the background (seed=%s).",
            self.world_name, seed if seed is not None else 'random',
        )
        self.state = GameState.LOADING
        self._loading_progress = 0.0
        self._loading_message = "Инициализация..."
        self._loading_done = False
        self._loading_error = None
        # Таймер экрана генерации: считаем реальное время по часам.
        self._loading_started_at = time.perf_counter()
        self._loading_elapsed = 0.0
        self._loading_final_time = None
        self._loading_hold = 0.0
        self._loading_stages = []
        self._loading_anim = 0.0

        def _generate():
            """Генерация мира в фоновом потоке."""
            try:
                self.multiplayer_inventories = {}
                self.grid = Grid(self.settings)
                self.dropped_items = DroppedItemManager()
                gen = WorldGenerator(seed=seed) if seed is not None else WorldGenerator()

                def progress_cb(p, msg):
                    self._loading_progress = p
                    if msg and msg != self._loading_message:
                        previous = self._loading_message
                        if previous:
                            self._loading_stages.append(previous)
                            del self._loading_stages[:-6]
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
                self._sign_ui = None
                self._minimap = None
                self._reset_demolition_state()
                self.reset_cheats_state()
                if cheats_enabled:
                    self.set_cheats_state(True, show_banner=True)
                self.last_built_tile = None
                self.last_demolished_tile = None
                self._build_drag_active = False

                self.camera.snap_to(spawn[0], spawn[1])

                progress_cb(1.0, "Готово!")
                self._loading_final_time = self._loading_duration()
                self._loading_elapsed = self._loading_final_time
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

    def _loading_duration(self):
        """Сколько секунд уже длится (или длилась) генерация мира."""
        if self._loading_final_time is not None:
            return float(self._loading_final_time)
        started = self._loading_started_at
        if started is None:
            return float(self._loading_elapsed)
        return max(0.0, time.perf_counter() - started)

    def _update_loading(self, dt):
        """Тикать таймер генерации и перейти в игру, когда мир готов."""
        self._loading_anim += max(0.0, float(dt))
        # Фон загрузки — та же живая сцена, что и в главном меню.
        menu = getattr(self, "menu", None)
        if menu is not None and hasattr(menu, "advance_background"):
            menu.advance_background(dt)
        self._loading_elapsed = self._loading_duration()

        if not self._loading_done:
            return

        if self._loading_error:
            logger.error(
                "World generation failed: %s. Returning to the main menu.",
                self._loading_error,
            )
            self._pending_multiplayer = None
            self.state = GameState.MENU
            return

        # Даём экрану показать «11.5 с» прежде чем уйти в игру.
        self._loading_hold += max(0.0, float(dt))
        if self._loading_hold < LOADING_HOLD_TIME:
            return

        logger.info("World is ready; entering gameplay (%.1f s).",
                    self._loading_elapsed)
        self.last_world_gen_time = self._loading_elapsed
        self.sound.play_music('game_ambient')
        self.state = GameState.PLAYING
        self._apply_pending_multiplayer()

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
        self._sign_ui = None
        self._minimap = None
        self._reset_demolition_state()
        self.reset_cheats_state()
        self.last_built_tile = None
        self.last_demolished_tile = None
        self._build_drag_active = False

        self.camera.snap_to(spawn[0], spawn[1])

    def save_game(self, filename: str = None):
        """Сохранить игру в выбранный файл мира или quicksave."""
        from save.save_system import SaveSystem
        filename = filename or getattr(self, 'world_save_filename', 'savegame.json')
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
            self._sign_ui = None
            self._minimap = None
            self._reset_demolition_state()
            self.last_built_tile = None
            self.last_demolished_tile = None
            self._build_drag_active = False
            self.state = GameState.PLAYING
            return True
        return False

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
        _started = time.perf_counter()
        self._update_frame(dt)
        elapsed = (time.perf_counter() - _started) * 1000.0
        # Экспоненциальное сглаживание, чтобы цифра в оверлее не дрожала.
        self._perf_update_ms += (elapsed - self._perf_update_ms) * 0.1

    def _update_frame(self, dt: float):
        # Отложенное автосохранение настроек работает во всех режимах.
        self._settings_autosave_tick(dt)
        if self._pause_settings is not None:
            self._pause_settings.update(dt)

        if self.state == GameState.MENU:
            self.menu.update(dt)
            return

        # 5-секундная плашка читов отсчитывается в реальном времени.
        if self.cheats_banner_timer > 0:
            self.cheats_banner_timer = max(0.0, self.cheats_banner_timer - dt)
        if self.state != GameState.LOADING:
            self.session_time += dt

        if self.state == GameState.LOADING:
            self._update_loading(dt)
            return

        # Сеть (мультиплеер). Обслуживается и на паузе, и в инвентаре: иначе
        # сообщения копятся, а хост и остальные игроки видят «зависшего» клиента.
        if self.network_client:
            self.network_client.update(dt)

        if self.state in (GameState.PAUSED, GameState.VICTORY):
            return

        # Z: тап выбрасывает один предмет, удержание — весь слот.
        if self.state in (GameState.PLAYING, GameState.INVENTORY):
            self._update_drop_hold(dt)

        self.notice_timer = max(0.0, self.notice_timer - dt)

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
        # Спасательная сеть: если игрока замуровали, через 2 секунды его
        # перенесёт на ближайшую безопасную клетку.
        self._update_unstick(dt)
        if self.dropped_items:
            self.dropped_items.update(dt, self.player)
        self._sync_hotbar_selection()

        # Медленный снос зданий (добыча зданий)
        self._update_demolish(dt)
        self._update_vehicle_pickup(dt)

        # Камера
        if self.player.in_vehicle:
            self.camera.set_target(self.player.in_vehicle.x,
                                    self.player.in_vehicle.y)
        else:
            self.camera.set_target(self.player.x, self.player.y)
        self.camera.update(dt)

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
                            amount = int(max(1, wood))
                            overflow = self.player.inventory.add_item(ItemType.WOOD, amount)
                            if overflow > 0 and self.dropped_items:
                                self.dropped_items.drop(ItemType.WOOD, overflow, v.x, v.y)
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
        # Остаток переносим на следующий кадр: при обнулении таймера заводы
        # отставали от реального времени (около 15% при 60 FPS).
        while self._building_update_timer >= self._building_update_interval:
            self._building_update_timer -= self._building_update_interval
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

        # Транспорт (все — кроме того, которым уже управляет игрок в этом кадре)
        for wreck in self.vehicles.update(dt, self.grid,
                                          skip=self.player.in_vehicle):
            self._sync_vehicle(wreck, gone=True)
        self._update_vehicle_sync(dt)

        # Ракетная шахта
        self._update_rocket_silo(dt)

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

        is_mp_client = self.network_client is not None
        for chunk in self.grid.active_chunks:
            for building in chunk.buildings[:]:
                if not building.alive:
                    continue
                if isinstance(building, Chest):
                    building._authority_client = is_mp_client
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
                                and building.consume_packs(needed_types)
                                # Общий прогресс считает хост и рассылает его
                                and not is_mp_client):
                            for pack_type in needed_types:
                                self.research.consume_pack(pack_type)
                            if self.research.current_research is None:
                                self._announce_research(current['key'])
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
                            if not building.target.alive:
                                self.combat.total_kills += 1
                        self.sound.play('laser_shot')
                    elif shot_type == 'flame':
                        # AoE урон и поджог обрабатывает CombatSystem (FlameZone)
                        self.combat.fire_flame(shot)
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

        # У новой шахты pollution_rate == 0, поэтому при постройке она не
        # попадает в источники; регистрируем на время отсчёта.
        if silo.is_countdown_active() and self.pollution:
            self.pollution.register_source(silo)

        # Победа! Один раз — после неё Esc продолжает игру в песочнице.
        if silo.is_launched() and not silo.victory_shown:
            silo.victory_shown = True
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
        _started = time.perf_counter()
        self._render_frame()
        elapsed = (time.perf_counter() - _started) * 1000.0
        self._perf_render_ms += (elapsed - self._perf_render_ms) * 0.1

    def _render_frame(self):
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

            # Оверлей ввода текста таблички
            if self._sign_ui is not None and self._sign_ui.visible:
                self._sign_ui.render(self.screen)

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
            # Общий экран настроек (как в главном меню) поверх мира.
            self.pause_settings.render(self.screen)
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

    # ---- Блик на полосе прогресса (в духе gruvbox) ----
    def _loading_sheen_capsule(self, width: int, height: int):
        """Жёлтая «капсула» ровно по форме полосы (кэшируется).

        Блик вырезается из неё горизонтальным окном: внутри он остаётся
        плоским прямоугольником, как раньше, а на торцах полосы получает
        её же закругления и не вылезает углами наружу.
        """
        key = ('sheen', width, height)
        capsule = self._loading_sheen_cache.get(key)
        if capsule is None:
            if len(self._loading_sheen_cache) > 12:
                self._loading_sheen_cache.clear()
            capsule = pygame.Surface((max(1, width), max(1, height)),
                                     pygame.SRCALPHA)
            pygame.draw.rect(capsule, LOADING_SHEEN_COLOR,
                             capsule.get_rect(),
                             border_radius=max(1, height // 2))
            self._loading_sheen_cache[key] = capsule
        return capsule

    def _blit_loading_sheen(self, bar, sheen_x: int, sheen_w: int):
        """Плоский блик: окно жёлтой капсулы, обрезанное формой полосы."""
        left = max(bar.x, sheen_x)
        right = min(bar.right, sheen_x + sheen_w)
        if right <= left:
            return
        capsule = self._loading_sheen_capsule(bar.w, bar.h)
        self.screen.blit(capsule, (left, bar.y),
                         pygame.Rect(left - bar.x, 0, right - left, bar.h))

    def _render_loading(self):
        """Экран генерации мира: таймер, прогресс и пройденные этапы."""
        sw, sh = self.screen.get_size()
        progress = max(0.0, min(1.0, float(self._loading_progress)))
        elapsed = format_seconds(self._loading_elapsed)
        done = bool(self._loading_done) and not self._loading_error

        self._draw_loading_backdrop(sw, sh)

        # ---- Панель по центру ----
        panel_w = min(scale_ui(880), sw - scale_ui(80))
        panel_h = min(scale_ui(372), sh - scale_ui(80))
        panel = pygame.Rect(0, 0, max(scale_ui(520), panel_w),
                            max(scale_ui(300), panel_h))
        panel.center = (sw // 2, sh // 2)
        radius = scale_ui(16)
        shadow = pygame.Rect(panel.x + 4, panel.y + 6, panel.w, panel.h)
        pygame.draw.rect(self.screen, Colors.UI_SHADOW, shadow,
                         border_radius=radius)
        pygame.draw.rect(self.screen, Colors.UI_PANEL, panel,
                         border_radius=radius)
        pygame.draw.rect(self.screen, Colors.UI_BORDER_DIM, panel,
                         width=max(1, scale_ui(2)), border_radius=radius)
        accent = pygame.Rect(panel.x + radius, panel.y,
                             panel.w - radius * 2, max(2, scale_ui(3)))
        pygame.draw.rect(self.screen, Colors.UI_ACCENT, accent,
                         border_radius=1)

        pad = scale_ui(26)
        left = panel.x + pad
        right = panel.right - pad

        # ---- Шапка: вращающаяся шестерня + заголовок ----
        icon_size = scale_ui(44)
        self._draw_loading_gear(left, panel.y + pad, icon_size)
        draw_text(self.screen, t("load_title"), left + icon_size + scale_ui(16),
                  panel.y + pad + scale_ui(2), self.font_large,
                  Colors.UI_HIGHLIGHT)
        message = self._loading_message or ""

        # ---- Таймер справа: «11.5 с» ----
        timer_font = create_font(40, bold=True)
        draw_text(self.screen, t("load_time"), right, panel.y + pad + scale_ui(4),
                  self.font_small, Colors.UI_TEXT_DIM, anchor="topright")
        timer = f"{elapsed} {t('load_seconds')}"
        draw_text(self.screen, timer, right, panel.y + pad + scale_ui(20),
                  timer_font,
                  Colors.UI_GREEN if done else Colors.UI_HIGHLIGHT,
                  anchor="topright")

        # ---- Текущий этап ----
        stage_y = panel.y + pad + icon_size + scale_ui(12)
        draw_text(self.screen, message, left, stage_y, self.font_medium,
                  Colors.UI_GREEN if done else Colors.UI_TEXT)

        # ---- Полоса прогресса с «бегущим» бликом ----
        bar = pygame.Rect(left, stage_y + scale_ui(26),
                          right - left, scale_ui(22))
        pygame.draw.rect(self.screen, Colors.UI_BG_LIGHT, bar,
                         border_radius=bar.h // 2)
        fill_w = int(bar.w * progress)
        if fill_w > 2:
            fill = pygame.Rect(bar.x, bar.y, fill_w, bar.h)
            pygame.draw.rect(self.screen, Colors.UI_ACCENT, fill,
                             border_radius=bar.h // 2)
        # «Бегущий» блик: тёплый gruvbox-градиент по всей полосе,
        # обрезанный её формой — на торцах те же закругления, и он
        # виден с первого кадра, а не приезжает откуда-то слева.
        sheen_w = max(scale_ui(60), bar.w // 6)
        span = bar.w + sheen_w
        offset = sheen_w + (self._loading_anim * scale_ui(220)) % span
        self._blit_loading_sheen(bar, bar.x + offset - sheen_w, sheen_w)
        pygame.draw.rect(self.screen, Colors.UI_BORDER_DIM, bar,
                         width=1, border_radius=bar.h // 2)

        percent = f"{int(round(progress * 100))}%"
        draw_text(self.screen, percent, bar.right, bar.bottom + scale_ui(6),
                  self.font_small, Colors.UI_TEXT_DIM, anchor="topright")

        # ---- Пройденные этапы ----
        list_y = bar.bottom + scale_ui(30)
        lines = self._loading_stage_lines()
        line_h = scale_ui(21)
        for offset, (text, is_current) in enumerate(lines):
            y = list_y + offset * line_h
            color = Colors.UI_TEXT if is_current else Colors.UI_TEXT_DIM
            if is_current:
                # Текущий этап — треугольник (символа ▸ в шрифте нет).
                size = max(4, scale_ui(5))
                cy = y + self.font_small.get_height() // 2
                pygame.draw.polygon(
                    self.screen, Colors.UI_HIGHLIGHT,
                    [(left + scale_ui(2), cy - size),
                     (left + scale_ui(2), cy + size),
                     (left + scale_ui(2) + size * 2, cy)])
            else:
                draw_text(self.screen, "✓", left, y, self.font_small,
                          Colors.UI_GREEN)
            draw_text(self.screen, text, left + scale_ui(18), y,
                      self.font_small, color)

        # ---- Версия в левом нижнем углу панели ----
        draw_text(self.screen, GAME_VERSION_LABEL, left,
                  panel.bottom - pad - scale_ui(6), self.font_small,
                  Colors.UI_TEXT_DIM, anchor="bottomleft")

        # ---- Нижняя подсказка ----
        hint = t("load_entering") if done else t("load_waiting")
        draw_text(self.screen, hint, panel.centerx,
                  panel.bottom - pad - scale_ui(6), self.font_small,
                  Colors.UI_GREEN if done else Colors.UI_TEXT_DIM,
                  anchor="midbottom")

        error = getattr(self, "_loading_error", None)
        if error:
            draw_text(self.screen, f"Ошибка: {error}", panel.centerx,
                      panel.bottom - pad + scale_ui(4), self.font_small,
                      Colors.RED_WARN, anchor="topcenter")

    def _loading_stage_lines(self):
        """Последние этапы генерации: пройденные и текущий (снизу вверх)."""
        stages = list(self._loading_stages)
        lines = [(text, False) for text in stages]
        # Готовое состояние показывает «Мир готов!» отдельной подсказкой,
        # поэтому текущий этап в списке уже не нужен.
        done = self._loading_done and not self._loading_error
        if self._loading_message and not done:
            lines.append((self._loading_message, True))
        return lines[-LOADING_STAGE_LINES:]

    def _draw_loading_gear(self, x, y, size):
        """Медленно вращающаяся шестерня рядом с заголовком."""
        icon = get_lucide_icon("settings", int(size), Colors.UI_ACCENT)
        if icon is None:
            pygame.draw.circle(self.screen, Colors.UI_ACCENT,
                               (x + size // 2, y + size // 2), size // 2, 2)
            return
        angle = (self._loading_anim * 40.0) % 360.0
        rotated = pygame.transform.rotozoom(icon, angle, 1.0)
        rect = rotated.get_rect(center=(x + size // 2, y + size // 2))
        self.screen.blit(rotated, rect.topleft)

    def _loading_background_scene(self):
        """Сцена фона главного меню для экрана генерации (или None)."""
        menu = getattr(self, "menu", None)
        if menu is None or not hasattr(menu, "current_background"):
            return None
        return menu.current_background()

    def _loading_overlay(self, sw, sh):
        """Кэш «чертёжной» сетки и затемнения поверх фона загрузки."""
        size = (sw, sh)
        if getattr(self, "_loading_overlay_size", None) != size:
            overlay = pygame.Surface(size, pygame.SRCALPHA)
            step = max(28, scale_ui(40))
            line_color = (14, 12, 10, 105)
            for gx in range(0, sw, step):
                pygame.draw.line(overlay, line_color, (gx, 0), (gx, sh))
            for gy in range(0, sh, step):
                pygame.draw.line(overlay, line_color, (0, gy), (sw, gy))
            shade = pygame.Surface(size, pygame.SRCALPHA)
            shade.fill((0, 0, 0, 135))
            overlay.blit(shade, (0, 0))
            self._loading_overlay_surface = overlay
            self._loading_overlay_size = size
        return self._loading_overlay_surface

    def _draw_loading_backdrop(self, sw, sh):
        """Фон экрана генерации: сцена меню (или градиент) и сетка."""
        size = (sw, sh)
        scene = self._loading_background_scene()
        if scene is not None:
            from ui.menu_backgrounds import draw_background
            index, scene_time = scene
            draw_background(self.screen, index, scene_time, sw, sh)
            self.screen.blit(self._loading_overlay(sw, sh), (0, 0))
            return

        if getattr(self, "_loading_bg_size", None) != size:
            self._loading_bg_size = size
            backdrop = pygame.Surface(size)
            top = (26, 24, 22)
            bottom = Colors.UI_BG
            for row in range(sh):
                mix = row / max(1, sh - 1)
                color = (int(top[0] + (bottom[0] - top[0]) * mix),
                         int(top[1] + (bottom[1] - top[1]) * mix),
                         int(top[2] + (bottom[2] - top[2]) * mix))
                pygame.draw.line(backdrop, color, (0, row), (sw, row))
            step = max(28, scale_ui(40))
            line_color = (52, 49, 45)
            for gx in range(0, sw, step):
                pygame.draw.line(backdrop, line_color, (gx, 0), (gx, sh))
            for gy in range(0, sh, step):
                pygame.draw.line(backdrop, line_color, (0, gy), (sw, gy))
            shade = pygame.Surface(size, pygame.SRCALPHA)
            shade.fill((0, 0, 0, 120))
            backdrop.blit(shade, (0, 0))
            self._loading_backdrop = backdrop
        self.screen.blit(self._loading_backdrop, (0, 0))

    def _debug_system_lines(self):
        """Строки «версия / ОС / CPU / GPU» для F3 (считаются один раз)."""
        lines = getattr(self, "_debug_system_cache", None)
        if lines is None:
            lines = format_overlay_lines(collect_system_info())
            self._debug_system_cache = lines
        return lines

    def _render_debug(self):
        """Дебаг-информация (F3)."""
        fps = self.clock.get_fps()
        x, y = 10, 10
        line_h = 16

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
            f"Frame: upd {self._perf_update_ms:.1f} ms | "
            f"draw {self._perf_render_ms:.1f} ms",
            f"Chunks: {self.grid.last_rebuilds} rebuild | "
            f"{self.grid.last_composites} tint | "
            f"{self.grid.last_prefetched} preload",
        ]

        # Мультиплеер
        if self.network_client and self.network_client.connected:
            infos.append(f"Ping: {self.network_client.ping}ms")
            infos.append(f"Remote players: {len(self.network_client.remote_players)}")
        if self.network_server:
            infos.append(f"Server players: {self.network_server.get_player_count()}")

        # Системная информация (версия, ОС, CPU, GPU) и статистика рендера.
        infos.append("")
        infos.extend(self._debug_system_lines())
        if self._world_renderer:
            render_stats = self.world_renderer.get_stats_text()
            if render_stats:
                infos.append("")
                infos.extend(render_stats)

        # Панель по фактическому размеру текста: строк стало больше, и
        # фиксированная высота обрезала бы системную информацию.
        text_w = max((self.font_tiny.size(line)[0] for line in infos),
                     default=180)
        debug_h = len(infos) * line_h + 12
        debug_surf = pygame.Surface((text_w + 20, debug_h), pygame.SRCALPHA)
        debug_surf.fill((0, 0, 0, 160))
        self.screen.blit(debug_surf, (x - 5, y - 5))

        for i, info in enumerate(infos):
            draw_text(self.screen, info, x, y + i * line_h,
                      self.font_tiny, Colors.UI_TEXT)

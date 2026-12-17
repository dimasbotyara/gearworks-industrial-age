"""
core/game.py — Главный игровой цикл, управление состояниями.
Связывает все системы воедино.
"""
import logging
import pygame
from config import (
    TILE_SIZE, Direction, ItemType,
    BUILDING_SIZES, Colors, BUILDING_MINE_TIMES, PLAYER_BUILD_RANGE
)
from core.camera import Camera
from core.input_manager import InputManager
from core.sound_manager import SoundManager
from entities.player import Player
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
from systems.biters import BiterManager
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

        # Состояние медленного сноса зданий (добыча зданий)
        self._demolish_target = None
        self._demolish_progress = 0.0
        self._demolish_total = 0.0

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
                   self._minimap, self._chat):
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
        self.input.update(events, self.camera if self.state == GameState.PLAYING and not (self._building_ui and self._building_ui.visible) else None)

        # Переключение полноэкранного режима
        if self.input.is_action('fullscreen'):
            if not self.settings.get('fullscreen', False):
                self._windowed_size = self.screen.get_size()
            self.settings['fullscreen'] = not self.settings.get('fullscreen', False)
            self._apply_display_mode()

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
            if self.input.is_action('escape') or self.input.is_action('inventory'):
                self.state = GameState.PLAYING
            else:
                self.inventory_ui.handle_input(self.input, self.player)

        elif self.state == GameState.VICTORY:
            if self.input.is_action('escape'):
                self.state = GameState.PLAYING  # Песочница

        return True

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
            self.building_ui.handle_input(inp)
            return
        if inp.is_action('escape'):
            return

        # Инвентарь (I) или взаимодействие (E)
        if inp.is_action('inventory'):
            if not self.player.in_vehicle:
                self.state = GameState.INVENTORY

        if inp.is_action('interact'):
            if self.player.in_vehicle:
                self.player.exit_vehicle()
            else:
                # Сначала проверяем транспорт рядом
                vehicle = self.vehicles.get_vehicle_at(
                    self.player.x, self.player.y, 50
                )
                if vehicle:
                    self.player.enter_vehicle(vehicle)
                else:
                    # Потом проверяем здание под курсором
                    tx, ty = inp.mouse_tile
                    building = self.grid.get_building_at(tx, ty)
                    if building:
                        self.building_ui.open(building)
                    else:
                        # Ничего нет рядом — открываем инвентарь
                        self.state = GameState.INVENTORY

        # Чат (Enter в мультиплеере)
        if inp.is_action('enter'):
            if self.network_client and self.network_client.connected:
                self.chat.open(inp)

        # Поворот R (уже обработан в InputManager, просто для звука)
        if inp.is_action('rotate') and inp.build_item:
            pass

        # Пипетка Q
        if inp.is_action('pipette'):
            tx, ty = inp.mouse_tile
            building = self.grid.get_building_at(tx, ty)
            if building and self.player.inventory.has_item(building.item_type):
                inp.select_building(building.item_type)

        # Стрельба (пробел или ЛКМ без строительства)
        if inp.is_action('shoot'):
            self._handle_shooting()
        elif inp.mouse_left and not inp.build_item and not inp.mouse_left_pressed:
            # Зажатие ЛКМ = непрерывная стрельба (для автомата)
            if self.player.weapon == ItemType.RIFLE:
                self._handle_shooting()

        # Горячие клавиши 1-9
        hotbar = inp.get_action('hotbar')
        if hotbar is not None:
            self._handle_hotbar(hotbar)

        # ЛКМ — постройка (включая drag-to-build)
        if inp.mouse_left and inp.build_item:
            is_drag = not inp.mouse_left_pressed
            self._handle_build(is_drag=is_drag)
        else:
            self.last_built_tile = None

        # ПКМ в режиме строительства — отмена выбора здания
        if inp.build_item and inp.mouse_right_pressed:
            inp.cancel_building()
            self.sound.play('ui_click')
            return

        # ПКМ — снос (с добычей) / ручная добыча
        if inp.mouse_right:
            is_drag = not inp.mouse_right_pressed
            self._handle_right_click(is_drag=is_drag)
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

    def _handle_shooting(self):
        """Обработка стрельбы."""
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
        """Горячая панель."""
        if slot < 3:
            # Слоты 0-2: оружие
            self.player.equip_weapon(slot)
        else:
            # Слоты 3-8: быстрый выбор здания
            hotbar_buildings = [
                ItemType.CONVEYOR, ItemType.INSERTER,
                ItemType.DRILL_BURNER, ItemType.FURNACE_STONE,
                ItemType.PIPE, ItemType.POWER_POLE_SMALL,
                ItemType.WALL, ItemType.TURRET_GUN,
                ItemType.STORAGE,
            ]
            idx = slot - 3
            if idx < len(hotbar_buildings):
                item = hotbar_buildings[idx]
                if self.input.build_item == item:
                    # Повторное нажатие — отмена
                    self.input.cancel_building()
                elif self.player.inventory.has_item(item):
                    self.input.select_building(item)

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
        """ПКМ — снос здания (с добычей) или ручная добыча ресурсов."""
        tx, ty = self.input.mouse_tile

        # Защита от спама при перетаскивании (снос)
        if getattr(self, 'last_demolished_tile', None) == (tx, ty):
            return

        # Попытка сноса здания (занимает время — как добыча руды)
        building = self.grid.get_building_at(tx, ty)
        if building:
            if self.player.mining_target:
                self.player.stop_mining()
            if self._demolish_target is not building:
                if not self._in_build_range(building.tx, building.ty,
                                            building.item_type,
                                            building.rotation):
                    if not is_drag:
                        self.sound.play('ui_error')
                    return
                self._start_demolish(building)
            self.last_demolished_tile = (tx, ty)
            return

        self._cancel_demolish()

        # Рубка дерева (дерево приоритетнее тайла под ним)
        wx, wy = self.input.mouse_world
        tree = self.tree_manager.get_tree_at(wx, wy, 24)
        if tree:
            if not is_drag or self.player.mining_target != tree:
                self.player.start_mining(tree)
            return

        # Ручная добыча ресурса с тайла
        tile = self.grid.get_tile(tx, ty)
        if tile and tile.is_resource() and tile.resource_amount > 0:
            if not is_drag or self.player.mining_target != tile:
                self.player.start_mining(tile)
        else:
            if self.player.mining_target:
                self.player.stop_mining()

    def _in_build_range(self, tx, ty, item_type=None, rotation=0) -> bool:
        """Дистанция от игрока до ближайшего тайла здания <= PLAYER_BUILD_RANGE."""
        ptx, pty = self.player.get_tile_pos()
        w, h = BUILDING_SIZES.get(item_type, (1, 1)) if item_type else (1, 1)
        if rotation in (Direction.EAST, Direction.WEST):
            w, h = h, w
        # Ближайший тайл здания к игроку
        nx = max(tx, min(ptx, tx + w - 1))
        ny = max(ty, min(pty, ty + h - 1))
        return distance_tile(ptx, pty, nx, ny) <= PLAYER_BUILD_RANGE

    def _start_demolish(self, building):
        """Начать медленный снос здания (добычу)."""
        self._demolish_target = building
        self._demolish_progress = 0.0
        self._demolish_total = BUILDING_MINE_TIMES.get(building.item_type, 1.0)

    def _cancel_demolish(self):
        """Отменить текущий снос."""
        self._demolish_target = None
        self._demolish_progress = 0.0
        self._demolish_total = 0.0

    def _update_demolish(self, dt):
        """Прогресс сноса здания, пока зажата ПКМ."""
        building = self._demolish_target
        if building is None:
            return
        if not self.input.mouse_right:
            self._cancel_demolish()
            return
        if not building.alive or self.grid.get_building_at(
                building.tx, building.ty) is not building:
            self._cancel_demolish()
            return
        if not self._in_build_range(building.tx, building.ty,
                                    building.item_type, building.rotation):
            self._cancel_demolish()
            return

        self._demolish_progress += dt
        if self._demolish_progress >= self._demolish_total:
            self._finish_demolish(building)

    def _finish_demolish(self, building):
        """Завершить снос: убрать здание и вернуть предмет игроку."""
        tx, ty = building.tx, building.ty
        removed = self.grid.remove_building(tx, ty)
        self._cancel_demolish()
        self.last_demolished_tile = None
        if not removed:
            return

        # Возвращаем предмет в инвентарь
        self.player.inventory.add_item(removed.item_type, 1)
        self.sound.play('build_demolish')

        # Убираем из подсистем
        self.pollution.unregister_source(removed)

        if isinstance(removed, (SmallPowerPole, BigPowerPole, Substation)):
            self.power_grid.remove_pole(removed)
        if isinstance(removed, Pipe):
            self.fluid_system.mark_dirty()
        if removed is self.rocket_silo:
            self.rocket_silo = None

        self._invalidate_neighbors(tx, ty)

        # Закрываем UI здания если оно было открыто
        if self.building_ui.target_building is removed:
            self.building_ui.close()

        # Синхронизация
        if self.network_client:
            self.network_client.send_demolish(tx, ty)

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
                self.biters = BiterManager(self.grid, self.pollution)
                self.biters.create_nests_from_data(
                    self.world_meta.get('nests', [])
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
                self._cancel_demolish()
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
        from systems.biters import BiterManager
        from systems.research import ResearchSystem
        from systems.crafting import CraftingSystem
        from entities.player import Player
        from entities.vehicles import VehicleManager
        from config import TILE_SIZE

        self.multiplayer_inventories = {}
        self.grid = Grid(self.settings)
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
        self.biters = BiterManager(self.grid, self.pollution)
        self.biters.create_nests_from_data(self.world_meta.get('nests', []))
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
        self._cancel_demolish()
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
            self._cancel_demolish()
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
            return

        if self.state != GameState.PLAYING:
            return

        # ---- Игровой цикл (оставить весь остальной код без изменений) ----
        # Игрок
        self.player.update(
            dt, self.input.keys, self.input.mouse_world, self.grid
        )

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
            # Давление кусак/деревьев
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

        # Кусаки
        self.biters.update(dt)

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
        """Обновление логики зданий в активных чанках."""
        for chunk in self.grid.active_chunks:
            for building in chunk.buildings:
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
            self.minimap.render(self.screen)
            self.chat.render(self.screen)

            # UI здания
            if self.building_ui.visible:
                self.building_ui.render(self.screen)

        elif self.state == GameState.PAUSED:
            self._render_pause()

        elif self.state == GameState.INVENTORY:
            self.inventory_ui.render(self.screen, self.player)

        elif self.state == GameState.VICTORY:
            self._render_victory()

        # Дебаг оверлей
        if self.debug_mode:
            self._render_debug()

    def _render_world(self):
        """Отрисовка игрового мира через WorldRenderer."""
        self.world_renderer.render(self.screen, self.camera)

        # Полоски прогресса добычи/сноса
        self._render_mining_overlays()

    def _render_mining_overlays(self):
        """Полоски прогресса: снос зданий и ручная добыча (руды/деревья)."""
        # Снос здания
        b = self._demolish_target
        if b is not None and self._demolish_total > 0:
            cx, cy = b.get_center_world()
            self._draw_mine_bar(
                cx, cy - b.get_size()[1] * TILE_SIZE * 0.5 - 14,
                self._demolish_progress / self._demolish_total,
                Colors.ORANGE_GLOW
            )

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

    def _render_pause(self):
        """Кликабельный экран паузы поверх игрового мира."""
        self._ensure_pause_ui()

        # Полупрозрачный оверлей
        overlay = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        self.screen.blit(overlay, (0, 0))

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
            f"Кусак уничтожено: {stats['total_kills']}",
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
            f"Biters: {len(self.biters.biters)}",
            f"Nests: {len(self.biters.nests)}",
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
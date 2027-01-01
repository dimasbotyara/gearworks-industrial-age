"""
config.py — Все константы, цветовая палитра, настройки по умолчанию.
Полная версия со всеми 6 научными пакетами, компонентами ракеты и деревом исследований.
"""
import pygame

# ============================================================
# ЭКРАН И ПРОИЗВОДИТЕЛЬНОСТЬ
# ============================================================
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 720
FPS_TARGET = 60
WINDOW_TITLE = "Gearworks: Industrial Age"

# ============================================================
# ВЕРСИЯ
# ============================================================
# Единственный источник версии: её видят стартовый лог, меню, экран
# настроек и консольная команда ``version``.
GAME_VERSION = "0.2.1"
GAME_VERSION_LABEL = f"v{GAME_VERSION}"

# ============================================================
# ТАЙЛЫ И СЕТКА
# ============================================================
TILE_SIZE = 32
CHUNK_SIZE = 16
CHUNK_PIXEL_SIZE = CHUNK_SIZE * TILE_SIZE

WORLD_SIZE_CHUNKS = 64
WORLD_SIZE_TILES = WORLD_SIZE_CHUNKS * CHUNK_SIZE

# ============================================================
# ЦВЕТОВАЯ ПАЛИТРА — Индустриальная
# ============================================================
class Colors:
    # Градиенты и дополнительные оттенки
    RUST_MID = (135, 65, 35)
    STEEL_MID = (115, 120, 125)
    IRON_DARK = (110, 105, 100)

    # Жидкости (расширенные)
    WATER_DARK = (20, 60, 120)
    STEAM_LIGHT = (220, 220, 230)
    OIL_HEAVY = (40, 10, 50)

    # Индикаторы
    LED_GREEN = (50, 255, 50)
    LED_RED = (255, 50, 50)
    LED_YELLOW = (255, 255, 50)
    LED_OFF = (40, 40, 40)

    # Фон и земля
    GROUND = (58, 46, 35)
    GROUND_LIGHT = (68, 56, 42)
    GROUND_DARK = (48, 38, 28)
    GRID_LINE = (52, 42, 32)

    # Ресурсы
    COAL = (25, 25, 30)
    COAL_SHINE = (45, 45, 55)
    IRON_ORE = (140, 135, 130)
    IRON_SHINE = (170, 165, 160)
    COPPER_ORE = (140, 85, 45)
    COPPER_SHINE = (165, 105, 55)
    STONE_ORE = (150, 137, 104)
    STONE_SHINE = (196, 184, 150)
    WATER = (36, 88, 122)
    WATER_LIGHT = (70, 140, 165)
    WATER_POLLUTED = (45, 95, 80)
    OIL = (60, 20, 80)
    OIL_SHINE = (80, 35, 100)

    # Здания — Металлическая палитра
    RUST = (150, 70, 40)
    RUST_DARK = (120, 55, 30)
    RUST_LIGHT = (180, 95, 55)
    STEEL = (130, 135, 140)
    STEEL_DARK = (95, 100, 105)
    STEEL_LIGHT = (160, 165, 170)
    COPPER_METAL = (150, 95, 50)
    DARK_GREEN = (35, 75, 45)
    DARK_GREEN_LIGHT = (50, 95, 60)
    YELLOW_WARN = (220, 190, 40)
    RED_WARN = (200, 50, 40)
    ORANGE_GLOW = (240, 150, 30)

    # Конвейеры
    CONVEYOR_FRAME = (100, 100, 105)
    CONVEYOR_BELT = (75, 75, 80)
    CONVEYOR_FAST_FRAME = (160, 50, 40)
    CONVEYOR_FAST_BELT = (130, 40, 35)

    # Энергосеть
    WIRE_COLOR = (60, 60, 65)
    WIRE_ACTIVE = (100, 180, 220)
    POWER_POLE_WOOD = (110, 80, 45)
    POWER_POLE_STEEL = (120, 125, 130)
    SUBSTATION = (70, 130, 180)
    ELECTRICITY_SPARK = (150, 220, 255)

    # Жидкости
    STEAM = (200, 200, 210)
    CRUDE_OIL = (50, 15, 65)
    HEAVY_OIL = (80, 30, 20)
    LIGHT_OIL = (180, 160, 40)
    PETRO_GAS = (120, 200, 120)

    # Природа
    TREE_GREEN = (40, 120, 50)
    TREE_GREEN_LIGHT = (55, 150, 65)
    TREE_SICK = (100, 110, 60)
    TREE_DEAD = (90, 80, 65)
    TREE_TRUNK = (80, 55, 30)
    FIRE = (240, 140, 30)
    FIRE_TIP = (255, 220, 60)

    # Мицелиды и их органические поселения.  Это не «кусаки»: у каждого
    # вида собственный силуэт, палитра и роль в развитии колонии.
    PARASITE_SCOUT = (105, 178, 104)
    PARASITE_STALKER = (185, 142, 62)
    PARASITE_MAULER = (184, 72, 91)
    PARASITE_GUARDIAN = (103, 74, 130)
    COLONY_FLESH = (122, 46, 82)
    COLONY_FLESH_DARK = (76, 31, 57)
    COLONY_FLESH_LIGHT = (196, 78, 129)
    BIOMASS_GROUND = (151, 61, 105)
    BIOMASS_VEIN = (218, 111, 158)

    # Backward-compatible palette aliases for old saves/mods which still
    # import the historical BITER_* names.
    BITER_SMALL = PARASITE_SCOUT
    BITER_MEDIUM = PARASITE_STALKER
    BITER_BIG = PARASITE_MAULER
    BITER_BEHEMOTH = PARASITE_GUARDIAN
    BITER_NEST = COLONY_FLESH
    BITER_NEST_GLOW = COLONY_FLESH_LIGHT

    # Загрязнение
    POLLUTION_CLOUD = (80, 60, 50, 80)

    # UI — палитра Gruvbox (тёплый ретро-индустриал)
    UI_BG = (40, 40, 40)            # #282828 — gruvbox bg0
    UI_BG_LIGHT = (60, 56, 54)      # #3c3836 — gruvbox bg1
    UI_BG_SOFT = (50, 48, 47)       # #32302f — gruvbox bg0_s
    UI_PANEL = (50, 48, 47)         # панели меню
    UI_BORDER = (146, 131, 116)     # #928374 — gruvbox gray
    UI_BORDER_DIM = (80, 73, 66)    # приглушённая рамка
    UI_TEXT = (235, 219, 178)       # #ebdbb2 — gruvbox fg
    UI_TEXT_DIM = (168, 153, 132)   # #a89984 — gruvbox fg4
    UI_HIGHLIGHT = (250, 189, 47)   # #fabd2f — gruvbox yellow
    UI_BUTTON = (60, 56, 54)        # #3c3836
    UI_BUTTON_HOVER = (80, 73, 69)  # подсветка
    UI_BUTTON_PRESS = (45, 42, 41)  # нажатие
    UI_ACCENT = (254, 128, 25)      # #fe8019 — gruvbox orange (акценты)
    UI_GREEN = (184, 187, 38)       # #b8bb26 — gruvbox green
    UI_RED = (251, 73, 52)          # #fb4934 — gruvbox red
    UI_BLUE = (131, 165, 152)       # #83a598 — gruvbox blue
    UI_PURPLE = (211, 134, 155)     # #d3869b — gruvbox purple
    UI_AQUA = (142, 192, 124)       # #8ec07c — gruvbox aqua
    UI_SHADOW = (28, 27, 26)        # тени панелей
    UI_HEALTH_GREEN = (142, 192, 124)
    UI_HEALTH_RED = (251, 73, 52)
    UI_ENERGY_YELLOW = (250, 189, 47)
    UI_SLOT_EMPTY = (50, 48, 47)
    UI_SLOT_FILLED = (68, 63, 60)

    # Трассеры и эффекты
    BULLET_TRACER = (255, 240, 150)
    LASER_BEAM = (255, 50, 50)
    LASER_GLOW = (255, 100, 100, 100)
    MUZZLE_FLASH = (255, 255, 200)
    SMOKE = (80, 75, 70, 120)
    TANK_SHELL_TRAIL = (200, 180, 100)

    # Мини-карта
    MINIMAP_BG = (20, 18, 15)
    MINIMAP_PLAYER = (255, 255, 255)
    MINIMAP_BUILDING = (150, 150, 155)
    MINIMAP_BITER = (200, 50, 40)  # legacy enemy marker
    MINIMAP_BIOMASS = (166, 67, 116)
    MINIMAP_COLONY = (228, 105, 158)


# ============================================================
# ТИПЫ ТАЙЛОВ
# ============================================================
class TileType:
    GROUND = 0
    WATER = 1
    COAL = 2
    IRON = 3
    COPPER = 4
    OIL = 5
    TREE = 6
    STONE = 7


class BiomeType:
    """Типы природных зон. NORMAL — обычная индустриальная земля."""
    NORMAL = 0
    GREEN = 1


# ============================================================
# ТИПЫ ПРЕДМЕТОВ
# ============================================================
class ItemType:
    # Сырьё
    COAL = "coal"
    IRON_ORE = "iron_ore"
    COPPER_ORE = "copper_ore"
    WOOD = "wood"
    STONE = "stone"
    CRUDE_OIL = "crude_oil"

    # Промежуточные — базовые
    IRON_PLATE = "iron_plate"
    COPPER_PLATE = "copper_plate"
    STEEL_PLATE = "steel_plate"
    COPPER_WIRE = "copper_wire"
    IRON_GEAR = "iron_gear"
    CIRCUIT_GREEN = "circuit_green"
    CIRCUIT_RED = "circuit_red"
    PLASTIC = "plastic"
    SULFURIC_ACID = "sulfuric_acid"
    LUBRICANT = "lubricant"

    # Промежуточные — продвинутые
    ENGINE_UNIT = "engine_unit"
    ELECTRIC_ENGINE = "electric_engine"
    PROCESSING_UNIT = "processing_unit"
    LOW_DENSITY_STRUCTURE = "low_density_structure"
    ROCKET_CONTROL_UNIT = "rocket_control_unit"
    SPEED_MODULE = "speed_module"
    PRODUCTIVITY_MODULE = "productivity_module"
    FLYING_ROBOT_FRAME = "flying_robot_frame"

    # Научные пакеты — все 6 цветов
    SCIENCE_PACK_RED = "science_red"
    SCIENCE_PACK_GREEN = "science_green"
    SCIENCE_PACK_BLUE = "science_blue"
    SCIENCE_PACK_GRAY = "science_gray"
    SCIENCE_PACK_PURPLE = "science_purple"
    SCIENCE_PACK_YELLOW = "science_yellow"

    # Боеприпасы
    AMMO_NORMAL = "ammo_normal"
    AMMO_AP = "ammo_ap"
    PIERCING_AMMO = "piercing_ammo"
    TANK_SHELL = "tank_shell"
    GRENADE = "grenade"

    # Здания (как предметы в инвентаре)
    CONVEYOR = "conveyor"
    CONVEYOR_FAST = "conveyor_fast"
    SPLITTER = "splitter"
    INSERTER = "inserter"
    FILTER_INSERTER = "filter_inserter"
    DRILL_BURNER = "drill_burner"
    DRILL_ELECTRIC = "drill_electric"
    FURNACE_STONE = "furnace_stone"
    FURNACE_ELECTRIC = "furnace_electric"
    ASSEMBLER = "assembler"
    STORAGE = "storage"
    CHEST = "chest"
    SIGN = "sign"
    PIPE = "pipe"
    WATER_PUMP = "water_pump"
    BOILER = "boiler"
    STEAM_TURBINE = "steam_turbine"
    PUMPJACK = "pumpjack"
    REFINERY = "refinery"
    CHEMICAL_PLANT = "chemical_plant"
    LAB = "lab"
    WALL = "wall"
    TURRET_GUN = "turret_gun"
    TURRET_LASER = "turret_laser"
    TURRET_FLAME = "turret_flame"
    POWER_POLE_SMALL = "pole_small"
    POWER_POLE_BIG = "pole_big"
    SUBSTATION = "substation"
    RAIL = "rail"
    TRAIN_STATION = "train_station"
    LOCOMOTIVE = "locomotive"
    CARGO_WAGON = "cargo_wagon"
    CAR = "car"
    TANK = "tank"

    # Компоненты ракеты
    ROCKET_FUEL = "rocket_fuel"
    LIGHTWEIGHT_STRUCTURE = "lightweight_structure"
    ROCKET_CONTROL = "rocket_control"
    ROCKET_SILO = "rocket_silo"

    # Снаряжение
    PISTOL = "pistol"
    RIFLE = "rifle"
    ARMOR_LIGHT = "armor_light"
    ARMOR_HEAVY = "armor_heavy"
    AXE = "axe"
    PICKAXE = "pickaxe"


# ============================================================
# ТВЁРДЫЕ РУДЫ: тайл → предмет, который даёт кирка или бур
# ============================================================
ORE_ITEMS = {
    TileType.COAL: ItemType.COAL,
    TileType.IRON: ItemType.IRON_ORE,
    TileType.COPPER: ItemType.COPPER_ORE,
    TileType.STONE: ItemType.STONE,
}
SOLID_ORES = tuple(ORE_ITEMS)

# ============================================================
# РАЗМЕРЫ ЗДАНИЙ (в тайлах: (ширина, высота))
# ============================================================
BUILDING_SIZES = {
    ItemType.CONVEYOR: (1, 1),
    ItemType.CONVEYOR_FAST: (1, 1),
    ItemType.SPLITTER: (2, 1),
    ItemType.INSERTER: (1, 1),
    ItemType.FILTER_INSERTER: (1, 1),
    ItemType.DRILL_BURNER: (1, 1),
    ItemType.DRILL_ELECTRIC: (2, 2),
    ItemType.FURNACE_STONE: (2, 2),
    ItemType.FURNACE_ELECTRIC: (3, 3),
    ItemType.ASSEMBLER: (2, 2),
    ItemType.STORAGE: (2, 2),
    ItemType.CHEST: (1, 1),
    ItemType.SIGN: (1, 1),
    ItemType.PIPE: (1, 1),
    ItemType.WATER_PUMP: (1, 1),
    ItemType.BOILER: (3, 2),
    ItemType.STEAM_TURBINE: (3, 3),
    ItemType.PUMPJACK: (2, 2),
    ItemType.REFINERY: (3, 3),
    ItemType.CHEMICAL_PLANT: (2, 2),
    ItemType.LAB: (2, 2),
    ItemType.WALL: (1, 1),
    ItemType.TURRET_GUN: (2, 2),
    ItemType.TURRET_LASER: (2, 2),
    ItemType.TURRET_FLAME: (3, 2),
    ItemType.POWER_POLE_SMALL: (1, 1),
    ItemType.POWER_POLE_BIG: (1, 1),
    ItemType.SUBSTATION: (2, 2),
    ItemType.RAIL: (1, 1),
    ItemType.TRAIN_STATION: (3, 2),
    ItemType.ROCKET_SILO: (5, 5),
}

# Транспорт ставится как здание, но в сетку не попадает: после установки
# это свободно движущееся тело.
VEHICLE_SIZES = {
    ItemType.CAR: (2, 2),
    ItemType.TANK: (3, 3),
}
PLACEABLE_SIZES = {**BUILDING_SIZES, **VEHICLE_SIZES}

# ============================================================
# ПАРАМЕТРЫ ЭНЕРГОСЕТИ
# ============================================================
POWER_POLE_SMALL_SUPPLY_RADIUS = 3
POWER_POLE_SMALL_WIRE_REACH = 7
POWER_POLE_BIG_SUPPLY_RADIUS = 1
POWER_POLE_BIG_WIRE_REACH = 30
SUBSTATION_SUPPLY_RADIUS = 10
SUBSTATION_WIRE_REACH = 16

# ============================================================
# ПАРАМЕТРЫ ЗАГРЯЗНЕНИЯ
# ============================================================
POLLUTION_DIFFUSION_RATE = 0.02
POLLUTION_DECAY_RATE = 0.001
TREE_POLLUTION_ABSORB = 0.05
TREE_DEATH_THRESHOLD = 500
TREE_FIRE_SPREAD_CHANCE = 0.3

# Жизненный цикл деревьев/пней
TREE_WORLD_STUMP_CHANCE = 0.05
TREE_MANUAL_STUMP_CHANCE = 0.30
TREE_BURN_STUMP_CHANCE = 0.20
TREE_BURN_STUMP_IGNITE_CHANCE = 0.70
TREE_STUMP_NO_WOOD_CHANCE = 0.20
TREE_STUMP_BURN_DURATION = 2.0
TREE_ROOTS_DURATION = 30.0

# ============================================================
# МИЦЕЛИДЫ, КОЛОНИИ И БИОМАССА
# ============================================================
# Global evolution remains useful as a measure of factory pressure, but enemy
# composition is now driven primarily by the level of each individual colony.
EVOLUTION_TIME_FACTOR = 0.000005
EVOLUTION_POLLUTION_FACTOR = 0.000001
EVOLUTION_KILL_FACTOR = 0.00002

PARASITE_SPAWN_COOLDOWN = 8.0
PARASITE_MAX_PER_COLONY = 18
COLONY_GROWTH_BASE = 1.0
COLONY_GROWTH_FROM_POLLUTION = 0.035
COLONY_TERRITORY_GROW_INTERVAL = 0.75
# Sequential cell recovery updates at intervals of 0.5 seconds or less,
# completing a colony's reclaimed territory in roughly 36 seconds at any size.
COLONY_BIOMASS_RECLAIM_INTERVAL = 0.5
COLONY_BIOMASS_RECLAIM_FADE_SECONDS = 36.0
COLONY_MANUAL_MINE_SECONDS = 60.0
COLONY_STARTING_DEFENDERS_MIN = 2
COLONY_STARTING_DEFENDERS_MAX = 4

# ``growth_required`` is cumulative colony growth.  Territory radius is in
# tiles and stays deliberately compact: a settlement is a physical landmark,
# not a red radar circle covering an arbitrary chunk.
COLONY_LEVELS = {
    1: {
        "growth_required": 0.0, "territory_radius": 3.5,
        "spawn_cooldown": 9.0, "manual_mine_time": 3.0,
        "species": (("sporeling", 1.0),),
    },
    2: {
        "growth_required": 55.0, "territory_radius": 5.5,
        "spawn_cooldown": 7.5, "manual_mine_time": 4.2,
        "species": (("sporeling", 0.45), ("stalker", 0.55)),
    },
    3: {
        "growth_required": 150.0, "territory_radius": 8.0,
        "spawn_cooldown": 6.2, "manual_mine_time": 5.8,
        "species": (("stalker", 0.45), ("mauler", 0.55)),
    },
    4: {
        "growth_required": 310.0, "territory_radius": 10.5,
        "spawn_cooldown": 5.2, "manual_mine_time": 7.5,
        "species": (("stalker", 0.18), ("mauler", 0.52), ("guardian", 0.30)),
    },
}

PARASITE_STATS = {
    # Mycelids are deliberately much more fragile than their old prototypes;
    # a sporeling can also die outright from a direct shot (30% chance).
    "sporeling": {"hp": 10, "speed": 66, "damage": 5, "radius": 6},
    "stalker":   {"hp": 31, "speed": 73, "damage": 12, "radius": 9},
    "mauler":    {"hp": 85, "speed": 62, "damage": 28, "radius": 13},
    "guardian":  {"hp": 220, "speed": 48, "damage": 48, "radius": 18},
}

# Legacy aliases keep older saved data and external code loading cleanly.
BITER_SPAWN_COOLDOWN = PARASITE_SPAWN_COOLDOWN
NEST_POLLUTION_THRESHOLD = 0
BITER_STATS = PARASITE_STATS

# ============================================================
# ПАРАМЕТРЫ ИГРОКА
# ============================================================
PLAYER_SPEED = 150
PLAYER_HEALTH = 200
PLAYER_INVENTORY_SIZE = 40
MAX_STACK_SIZE = 100

# Сколько первых слотов инвентаря показаны в панели быстрого доступа и
# привязаны к клавишам 1–8. Девятой клавиши в хотбаре больше нет.
HOTBAR_SLOTS = 8

PLAYER_MINING_SPEED = 0.5
PLAYER_MINING_RANGE = 2

# Максимальная дистанция установки/сноса зданий (в тайлах от игрока)
PLAYER_BUILD_RANGE = 7

# Время ручного сноса зданий (секунды, разные здания — разное время)
BUILDING_MINE_TIMES = {
    ItemType.CONVEYOR: 0.35,
    ItemType.CONVEYOR_FAST: 0.35,
    ItemType.SPLITTER: 0.6,
    ItemType.INSERTER: 0.5,
    ItemType.FILTER_INSERTER: 0.5,
    ItemType.DRILL_BURNER: 1.0,
    ItemType.DRILL_ELECTRIC: 1.6,
    ItemType.FURNACE_STONE: 1.2,
    ItemType.FURNACE_ELECTRIC: 2.2,
    ItemType.ASSEMBLER: 1.8,
    ItemType.STORAGE: 1.0,
    ItemType.CHEST: 0.6,
    ItemType.SIGN: 0.3,
    ItemType.PIPE: 0.25,
    ItemType.WATER_PUMP: 0.8,
    ItemType.BOILER: 1.8,
    ItemType.STEAM_TURBINE: 2.5,
    ItemType.PUMPJACK: 2.0,
    ItemType.REFINERY: 3.0,
    ItemType.CHEMICAL_PLANT: 2.2,
    ItemType.LAB: 1.8,
    ItemType.WALL: 0.7,
    ItemType.TURRET_GUN: 1.5,
    ItemType.TURRET_LASER: 2.5,
    ItemType.TURRET_FLAME: 2.0,
    ItemType.POWER_POLE_SMALL: 0.4,
    ItemType.POWER_POLE_BIG: 0.8,
    ItemType.SUBSTATION: 1.2,
    ItemType.RAIL: 0.25,
    ItemType.TRAIN_STATION: 2.0,
    ItemType.ROCKET_SILO: 6.0,
}

# Ручной разбор органического ядра колонии. Топор режет мягкую биомассу,
# а не пытается добывать её как металлическое здание.
COLONY_MINE_TIMES = {
    level: values["manual_mine_time"]
    for level, values in COLONY_LEVELS.items()
}

# ============================================================
# ТРАНСПОРТ
# ============================================================
CAR_SPEED = 400
CAR_HEALTH = 300
CAR_FUEL_CONSUMPTION = 0.5

TANK_SPEED = 250
TANK_HEALTH = 1000
TANK_FUEL_CONSUMPTION = 1.0
TANK_CANNON_DAMAGE = 100
TANK_CRUSH_DAMAGE = 30
TANK_SHELL_SPEED = 500
TANK_SHELL_RADIUS = 3 * TILE_SIZE

# Сколько единиц топлива даёт один уголь.
VEHICLE_FUEL_PER_COAL = 5.0
# Сколько секунд держать ПКМ, чтобы забрать пустой транспорт в инвентарь.
VEHICLE_PICKUP_SECONDS = 1.0

TRAIN_SPEED = 300
TRAIN_HEALTH = 500

# ============================================================
# ПАРАМЕТРЫ ЗДАНИЙ
# ============================================================
DRILL_BURNER_SPEED = 0.5
DRILL_ELECTRIC_SPEED = 1.0
DRILL_POWER_CONSUMPTION = 90

FURNACE_STONE_SPEED = 1.0
FURNACE_ELECTRIC_SPEED = 0.8
FURNACE_ELECTRIC_POWER = 180

ASSEMBLER_SPEED = 2.0
ASSEMBLER_POWER = 150

BOILER_WATER_CONSUMPTION = 1.0
BOILER_COAL_CONSUMPTION = 0.2
BOILER_STEAM_OUTPUT = 1.0

TURBINE_STEAM_CONSUMPTION = 1.0
TURBINE_POWER_OUTPUT = 1800

LASER_TURRET_POWER = 800
GUN_TURRET_POWER = 20
TURRET_RANGE = 8

WATER_PUMP_OUTPUT = 2.0
PUMPJACK_OUTPUT = 0.5

LAB_SPEED = 1.0
LAB_POWER = 60

CONVEYOR_SPEED = 60
CONVEYOR_FAST_SPEED = 120

WALL_HEALTH = 500

# ============================================================
# НАПРАВЛЕНИЯ
# ============================================================
class Direction:
    NORTH = 0
    EAST = 1
    SOUTH = 2
    WEST = 3

    DELTA = {
        0: (0, -1),
        1: (1, 0),
        2: (0, 1),
        3: (-1, 0),
    }

    @staticmethod
    def rotate_cw(d):
        return (d + 1) % 4

    @staticmethod
    def rotate_ccw(d):
        return (d - 1) % 4


# ============================================================
# КЛАВИШИ ПО УМОЛЧАНИЮ (переназначаются в настройках)
# ============================================================
# action -> физический скан-код. Хранится в настройках как "keybinds";
# SettingsManager при загрузке дополняет отсутствующие действия этими
# значениями, поэтому старые файлы настроек продолжают работать.
DEFAULT_KEYBINDS = {
    "move_up": pygame.KSCAN_W,
    "move_down": pygame.KSCAN_S,
    "move_left": pygame.KSCAN_A,
    "move_right": pygame.KSCAN_D,
    "interact": pygame.KSCAN_E,
    "inventory": pygame.KSCAN_I,
    "drop_item": pygame.KSCAN_Z,
    "rotate": pygame.KSCAN_R,
    "pipette": pygame.KSCAN_Q,
    "shoot": pygame.KSCAN_SPACE,
    "console_toggle": pygame.KSCAN_GRAVE,
    "quicksave": pygame.KSCAN_F5,
    "quickload": pygame.KSCAN_F9,
    "debug": pygame.KSCAN_F3,
    "fullscreen": pygame.KSCAN_F11,
}

# Порядок строк в списке переназначения клавиш (вкладка «Управление»).
KEYBIND_ORDER = (
    "move_up", "move_down", "move_left", "move_right",
    "interact", "inventory", "drop_item", "rotate", "pipette",
    "shoot", "console_toggle", "quicksave", "quickload",
    "debug", "fullscreen",
)

# ============================================================
# ПРЕСЕТЫ КАЧЕСТВА ГРАФИКИ
# ============================================================
# Выпадающий список «Качество графики» в настройках применяет сразу
# группу значений; индивидуальная правка любой из них переключает
# отображение пресета в «Своё».
QUALITY_PRESETS = {
    "low": {
        "low_quality_mode": True,
        "particle_density": 0.35,
        "render_distance": 2,
        "show_pollution": False,
        "max_biters_rendered": 100,
    },
    "medium": {
        "low_quality_mode": False,
        "particle_density": 0.5,
        "render_distance": 3,
        "show_pollution": True,
        "max_biters_rendered": 150,
    },
    "high": {
        "low_quality_mode": False,
        "particle_density": 1.0,
        "render_distance": 3,
        "show_pollution": True,
        "max_biters_rendered": 200,
    },
    "ultra": {
        "low_quality_mode": False,
        "particle_density": 1.5,
        "render_distance": 5,
        "show_pollution": True,
        "max_biters_rendered": 300,
    },
}

# Пресеты плотности частиц (выпадающий список вместо процентов).
PARTICLE_PRESETS = (
    (0.0, "particles_off"),
    (0.35, "particles_low"),
    (0.5, "particles_medium"),
    (1.0, "particles_high"),
    (1.5, "particles_ultra"),
)

# ============================================================
# НАСТРОЙКИ ПО УМОЛЧАНИЮ
# ============================================================
DEFAULT_SETTINGS = {
    "nickname": "Engineer",
    "master_volume": 0.7,
    "music_volume": 0.5,
    "sfx_volume": 0.8,
    "ambient_volume": 0.4,
    "muted": False,
    "ui_sounds": True,
    "fullscreen": False,
    "vsync": True,
    # "auto" берёт масштаб из разрешения; числа — явный множитель.
    "ui_scale_pref": "auto",
    # Клеточная сетка отключена по умолчанию: природные зоны и жилы
    # выглядят цельными, а не собранными из квадратов.
    "show_grid": False,
    "show_pollution": True,
    "show_power_areas": False,
    "show_minimap": True,
    "show_fps": False,
    "render_distance": 3,
    "particle_density": 1.0,
    "max_biters_rendered": 200,
    "target_fps": 60,
    "low_quality_mode": False,
    # Скорость колеса масштабирования камеры (за один щелчок).
    "zoom_speed": 0.1,
    # ---- Фоны главного меню (Настройки → Графика → «Фоны меню») ----
    # "random" — случайная ротация, "single" — всегда один выбранный фон.
    "menu_bg_mode": "random",
    # Сцена для режима "single".
    "menu_bg_scene": 0,
    # Сцены, участвующие в рандоме: None — все, [] — чёрный фон.
    "menu_bg_scenes": None,
    # Интервал смены фона в рандоме, секунды.
    "menu_bg_interval": 7.0,
    # Пусто = дополнить DEFAULT_KEYBINDS при загрузке (см. save/settings.py).
    "keybinds": {},
    "language": "en",
    "first_launch": True,
}

# ============================================================
# ЗВУКОВЫЕ ПУТИ
# ============================================================
SOUND_PATHS = {
    "ui_click": "assets/sounds/ui/click.wav",
    "ui_hover": "assets/sounds/ui/hover.wav",
    "ui_craft": "assets/sounds/ui/craft.wav",
    "ui_error": "assets/sounds/ui/error.wav",
    "build_place": "assets/sounds/buildings/place.wav",
    "build_demolish": "assets/sounds/buildings/demolish.wav",
    "drill_loop": "assets/sounds/buildings/drill_loop.ogg",
    "furnace_loop": "assets/sounds/buildings/furnace_loop.ogg",
    "pistol_shot": "assets/sounds/combat/pistol_shot.wav",
    "rifle_shot": "assets/sounds/combat/rifle_shot.wav",
    "laser_shot": "assets/sounds/combat/laser_shot.wav",
    "explosion": "assets/sounds/combat/explosion.wav",
    "biter_bite": "assets/sounds/biters/bite.wav",
    "biter_death": "assets/sounds/biters/death.wav",
    "car_engine": "assets/sounds/vehicles/car_engine.ogg",
    "tank_engine": "assets/sounds/vehicles/tank_engine.ogg",
    "tank_cannon": "assets/sounds/vehicles/tank_cannon.wav",
    "train_move": "assets/sounds/vehicles/train_move.ogg",
    "tree_chop": "assets/sounds/environment/tree_chop.wav",
    "fire_loop": "assets/sounds/environment/fire_loop.ogg",
    "menu_theme": "assets/sounds/music/menu_theme.ogg",
    "game_ambient": "assets/sounds/music/game_ambient_1.ogg",
    "research_complete": "assets/sounds/ui/research_complete.wav",
}

# ============================================================
# РЕЦЕПТЫ КРАФТА
# ============================================================
RECIPES = {
    # ---- Переплавка (печи) ----
    ItemType.IRON_PLATE: {
        "ingredients": {ItemType.IRON_ORE: 1},
        "result_count": 1,
        "time": 1.0,
        "building": "furnace",
    },
    ItemType.COPPER_PLATE: {
        "ingredients": {ItemType.COPPER_ORE: 1},
        "result_count": 1,
        "time": 1.0,
        "building": "furnace",
    },
    ItemType.STEEL_PLATE: {
        "ingredients": {ItemType.IRON_PLATE: 5},
        "result_count": 1,
        "time": 5.0,
        "building": "furnace",
    },

    # ---- Базовые промежуточные (сборщик) ----
    ItemType.COPPER_WIRE: {
        "hand_craftable": True,
        "ingredients": {ItemType.COPPER_PLATE: 1},
        "result_count": 2,
        "time": 0.5,
        "building": "assembler",
    },
    ItemType.IRON_GEAR: {
        "hand_craftable": True,
        "ingredients": {ItemType.IRON_PLATE: 2},
        "result_count": 1,
        "time": 0.5,
        "building": "assembler",
    },
    ItemType.CIRCUIT_GREEN: {
        "hand_craftable": True,
        "ingredients": {ItemType.IRON_PLATE: 1, ItemType.COPPER_WIRE: 3},
        "result_count": 1,
        "time": 0.5,
        "building": "assembler",
    },
    ItemType.CIRCUIT_RED: {
        "ingredients": {ItemType.CIRCUIT_GREEN: 2, ItemType.COPPER_WIRE: 4, ItemType.PLASTIC: 2},
        "result_count": 1,
        "time": 6.0,
        "building": "assembler",
    },

    # ---- Продвинутые промежуточные ----
    ItemType.ENGINE_UNIT: {
        "ingredients": {ItemType.IRON_GEAR: 1, ItemType.IRON_PLATE: 1, ItemType.PIPE: 2},
        "result_count": 1,
        "time": 10.0,
        "building": "assembler",
    },
    ItemType.ELECTRIC_ENGINE: {
        "ingredients": {ItemType.ENGINE_UNIT: 1, ItemType.CIRCUIT_GREEN: 2, ItemType.LUBRICANT: 1},
        "result_count": 1,
        "time": 10.0,
        "building": "assembler",
    },
    ItemType.PROCESSING_UNIT: {
        "ingredients": {ItemType.CIRCUIT_RED: 2, ItemType.CIRCUIT_GREEN: 20, ItemType.SULFURIC_ACID: 1},
        "result_count": 1,
        "time": 10.0,
        "building": "assembler",
    },
    ItemType.LOW_DENSITY_STRUCTURE: {
        "ingredients": {ItemType.COPPER_PLATE: 20, ItemType.STEEL_PLATE: 2, ItemType.PLASTIC: 5},
        "result_count": 1,
        "time": 20.0,
        "building": "assembler",
    },
    ItemType.ROCKET_CONTROL_UNIT: {
        "ingredients": {ItemType.PROCESSING_UNIT: 1, ItemType.SPEED_MODULE: 1},
        "result_count": 1,
        "time": 30.0,
        "building": "assembler",
    },
    ItemType.SPEED_MODULE: {
        "ingredients": {ItemType.CIRCUIT_RED: 5, ItemType.CIRCUIT_GREEN: 5},
        "result_count": 1,
        "time": 15.0,
        "building": "assembler",
    },
    ItemType.PRODUCTIVITY_MODULE: {
        "ingredients": {ItemType.CIRCUIT_RED: 5, ItemType.CIRCUIT_GREEN: 5},
        "result_count": 1,
        "time": 15.0,
        "building": "assembler",
    },
    ItemType.FLYING_ROBOT_FRAME: {
        "ingredients": {ItemType.ELECTRIC_ENGINE: 1, ItemType.STEEL_PLATE: 1, ItemType.CIRCUIT_GREEN: 3},
        "result_count": 1,
        "time": 20.0,
        "building": "assembler",
    },

    # ---- Химзавод ----
    ItemType.PLASTIC: {
        "ingredients": {ItemType.CRUDE_OIL: 1, ItemType.COAL: 1},
        "result_count": 2,
        "time": 1.0,
        "building": "chemical_plant",
    },

    # ---- Боеприпасы ----
    ItemType.AMMO_NORMAL: {
        "ingredients": {ItemType.IRON_PLATE: 2},
        "result_count": 10,
        "time": 1.0,
        "building": "assembler",
    },
    ItemType.PIERCING_AMMO: {
        "ingredients": {ItemType.AMMO_NORMAL: 1, ItemType.COPPER_PLATE: 5, ItemType.STEEL_PLATE: 1},
        "result_count": 1,
        "time": 3.0,
        "building": "assembler",
    },
    ItemType.GRENADE: {
        "ingredients": {ItemType.IRON_PLATE: 5, ItemType.COAL: 10},
        "result_count": 1,
        "time": 8.0,
        "building": "assembler",
    },
    ItemType.TANK_SHELL: {
        "ingredients": {ItemType.STEEL_PLATE: 2, ItemType.IRON_PLATE: 2, ItemType.PLASTIC: 1},
        "result_count": 1,
        "time": 3.0,
        "building": "assembler",
    },

    # ---- 6 научных пакетов ----
    ItemType.SCIENCE_PACK_RED: {
        "ingredients": {ItemType.IRON_GEAR: 1, ItemType.COPPER_PLATE: 1},
        "result_count": 1,
        "time": 5.0,
        "building": "assembler",
    },
    ItemType.SCIENCE_PACK_GREEN: {
        "ingredients": {ItemType.INSERTER: 1, ItemType.CONVEYOR: 1},
        "result_count": 1,
        "time": 6.0,
        "building": "assembler",
    },
    ItemType.SCIENCE_PACK_BLUE: {
        "ingredients": {ItemType.CIRCUIT_RED: 1, ItemType.ENGINE_UNIT: 1, ItemType.SULFURIC_ACID: 1},
        "result_count": 1,
        "time": 12.0,
        "building": "assembler",
    },
    ItemType.SCIENCE_PACK_GRAY: {
        "ingredients": {ItemType.PIERCING_AMMO: 1, ItemType.GRENADE: 1, ItemType.WALL: 2},
        "result_count": 2,
        "time": 10.0,
        "building": "assembler",
    },
    ItemType.SCIENCE_PACK_PURPLE: {
        "ingredients": {ItemType.PRODUCTIVITY_MODULE: 1, ItemType.FURNACE_ELECTRIC: 1, ItemType.RAIL: 30},
        "result_count": 3,
        "time": 21.0,
        "building": "assembler",
    },
    ItemType.SCIENCE_PACK_YELLOW: {
        "ingredients": {ItemType.PROCESSING_UNIT: 1, ItemType.FLYING_ROBOT_FRAME: 1, ItemType.LOW_DENSITY_STRUCTURE: 1},
        "result_count": 3,
        "time": 21.0,
        "building": "assembler",
    },

    # ---- Компоненты ракеты ----
    ItemType.ROCKET_FUEL: {
        "ingredients": {ItemType.CRUDE_OIL: 5, ItemType.COAL: 2},
        "result_count": 1,
        "time": 5.0,
        "building": "assembler",
    },
    ItemType.LIGHTWEIGHT_STRUCTURE: {
        "ingredients": {ItemType.LOW_DENSITY_STRUCTURE: 2, ItemType.STEEL_PLATE: 5},
        "result_count": 1,
        "time": 8.0,
        "building": "assembler",
    },
    ItemType.ROCKET_CONTROL: {
        "ingredients": {ItemType.ROCKET_CONTROL_UNIT: 2, ItemType.PROCESSING_UNIT: 1},
        "result_count": 1,
        "time": 10.0,
        "building": "assembler",
    },
    # ---- Здания (ручной крафт) ----
    ItemType.CONVEYOR: {
        "ingredients": {ItemType.IRON_GEAR: 1, ItemType.IRON_PLATE: 1},
        "result_count": 2,
        "time": 0.5,
        "building": "hand",
    },
    ItemType.CONVEYOR_FAST: {
        "ingredients": {ItemType.IRON_GEAR: 5, ItemType.CONVEYOR: 1},
        "result_count": 1,
        "time": 1.0,
        "building": "hand",
    },
    ItemType.INSERTER: {
        "ingredients": {ItemType.IRON_GEAR: 1, ItemType.IRON_PLATE: 1, ItemType.CIRCUIT_GREEN: 1},
        "result_count": 1,
        "time": 0.5,
        "building": "hand",
    },
    ItemType.FILTER_INSERTER: {
        "ingredients": {ItemType.INSERTER: 1, ItemType.CIRCUIT_GREEN: 4},
        "result_count": 1,
        "time": 1.0,
        "building": "hand",
    },
    ItemType.SPLITTER: {
        "ingredients": {ItemType.CONVEYOR: 2, ItemType.IRON_PLATE: 5, ItemType.CIRCUIT_GREEN: 2},
        "result_count": 1,
        "time": 1.0,
        "building": "hand",
    },
    ItemType.DRILL_BURNER: {
        "ingredients": {ItemType.IRON_GEAR: 3, ItemType.IRON_PLATE: 3, ItemType.FURNACE_STONE: 1},
        "result_count": 1,
        "time": 2.0,
        "building": "hand",
    },
    ItemType.DRILL_ELECTRIC: {
        "ingredients": {ItemType.IRON_GEAR: 5, ItemType.IRON_PLATE: 10, ItemType.CIRCUIT_GREEN: 3},
        "result_count": 1,
        "time": 3.0,
        "building": "hand",
    },
    ItemType.FURNACE_STONE: {
        "ingredients": {ItemType.STONE: 5},
        "result_count": 1,
        "time": 1.0,
        "building": "hand",
    },
    ItemType.FURNACE_ELECTRIC: {
        "ingredients": {ItemType.STEEL_PLATE: 10, ItemType.CIRCUIT_RED: 5, ItemType.STONE: 10},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
    ItemType.ASSEMBLER: {
        "ingredients": {ItemType.IRON_GEAR: 5, ItemType.IRON_PLATE: 10, ItemType.CIRCUIT_GREEN: 3},
        "result_count": 1,
        "time": 3.0,
        "building": "hand",
    },
    ItemType.STORAGE: {
        "ingredients": {ItemType.IRON_PLATE: 8, ItemType.WOOD: 4},
        "result_count": 1,
        "time": 1.0,
        "building": "hand",
    },
    ItemType.CHEST: {
        "ingredients": {ItemType.IRON_PLATE: 8},
        "result_count": 1,
        "time": 0.5,
        "building": "hand",
    },
    ItemType.SIGN: {
        "ingredients": {ItemType.WOOD: 3},
        "result_count": 1,
        "time": 0.5,
        "building": "hand",
    },
    ItemType.PIPE: {
        "ingredients": {ItemType.IRON_PLATE: 1},
        "result_count": 1,
        "time": 0.5,
        "building": "hand",
    },
    ItemType.WATER_PUMP: {
        "ingredients": {ItemType.IRON_PLATE: 5, ItemType.PIPE: 2, ItemType.IRON_GEAR: 1},
        "result_count": 1,
        "time": 1.0,
        "building": "hand",
    },
    ItemType.BOILER: {
        "ingredients": {ItemType.IRON_PLATE: 5, ItemType.PIPE: 4, ItemType.FURNACE_STONE: 1},
        "result_count": 1,
        "time": 2.0,
        "building": "hand",
    },
    ItemType.STEAM_TURBINE: {
        "ingredients": {ItemType.IRON_GEAR: 10, ItemType.IRON_PLATE: 10, ItemType.PIPE: 5, ItemType.COPPER_WIRE: 5},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
    ItemType.PUMPJACK: {
        "ingredients": {ItemType.STEEL_PLATE: 5, ItemType.IRON_GEAR: 10, ItemType.PIPE: 10, ItemType.CIRCUIT_GREEN: 5},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
    ItemType.REFINERY: {
        "ingredients": {ItemType.STEEL_PLATE: 15, ItemType.IRON_GEAR: 10, ItemType.PIPE: 10, ItemType.CIRCUIT_GREEN: 10, ItemType.STONE: 10},
        "result_count": 1,
        "time": 8.0,
        "building": "hand",
    },
    ItemType.CHEMICAL_PLANT: {
        "ingredients": {ItemType.STEEL_PLATE: 5, ItemType.IRON_GEAR: 5, ItemType.PIPE: 5, ItemType.CIRCUIT_GREEN: 5},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
    ItemType.LAB: {
        "ingredients": {ItemType.IRON_GEAR: 10, ItemType.CIRCUIT_GREEN: 10, ItemType.COPPER_PLATE: 5},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
    ItemType.WALL: {
        "ingredients": {ItemType.STONE: 5},
        "result_count": 1,
        "time": 0.5,
        "building": "hand",
    },
    ItemType.TURRET_GUN: {
        "ingredients": {ItemType.IRON_GEAR: 10, ItemType.IRON_PLATE: 15, ItemType.COPPER_PLATE: 5},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
    ItemType.TURRET_LASER: {
        "ingredients": {ItemType.STEEL_PLATE: 20, ItemType.CIRCUIT_RED: 10, ItemType.CIRCUIT_GREEN: 20},
        "result_count": 1,
        "time": 10.0,
        "building": "hand",
    },
    ItemType.TURRET_FLAME: {
        "ingredients": {ItemType.STEEL_PLATE: 15, ItemType.IRON_GEAR: 10, ItemType.PIPE: 10},
        "result_count": 1,
        "time": 8.0,
        "building": "hand",
    },
    ItemType.POWER_POLE_SMALL: {
        "ingredients": {ItemType.WOOD: 2, ItemType.COPPER_WIRE: 2},
        "result_count": 1,
        "time": 0.5,
        "building": "hand",
    },
    ItemType.POWER_POLE_BIG: {
        "ingredients": {ItemType.STEEL_PLATE: 5, ItemType.COPPER_WIRE: 5},
        "result_count": 1,
        "time": 1.0,
        "building": "hand",
    },
    ItemType.SUBSTATION: {
        "ingredients": {ItemType.STEEL_PLATE: 10, ItemType.COPPER_WIRE: 10, ItemType.CIRCUIT_RED: 2},
        "result_count": 1,
        "time": 3.0,
        "building": "hand",
    },
    ItemType.RAIL: {
        "ingredients": {ItemType.IRON_PLATE: 1, ItemType.STONE: 1, ItemType.STEEL_PLATE: 1},
        "result_count": 2,
        "time": 0.5,
        "building": "hand",
    },
    ItemType.TRAIN_STATION: {
        "ingredients": {ItemType.IRON_PLATE: 10, ItemType.CIRCUIT_GREEN: 5, ItemType.STEEL_PLATE: 5},
        "result_count": 1,
        "time": 3.0,
        "building": "hand",
    },
    ItemType.LOCOMOTIVE: {
        "ingredients": {ItemType.STEEL_PLATE: 30, ItemType.IRON_GEAR: 20, ItemType.CIRCUIT_GREEN: 10},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
    ItemType.CARGO_WAGON: {
        "ingredients": {ItemType.STEEL_PLATE: 20, ItemType.IRON_GEAR: 10, ItemType.IRON_PLATE: 20},
        "result_count": 1,
        "time": 3.0,
        "building": "hand",
    },
    ItemType.CAR: {
        "ingredients": {ItemType.IRON_PLATE: 20, ItemType.IRON_GEAR: 5, ItemType.STEEL_PLATE: 5, ItemType.ENGINE_UNIT: 1},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
    ItemType.TANK: {
        "ingredients": {ItemType.STEEL_PLATE: 50, ItemType.IRON_GEAR: 15, ItemType.CIRCUIT_RED: 5, ItemType.ENGINE_UNIT: 5},
        "result_count": 1,
        "time": 10.0,
        "building": "hand",
    },
    ItemType.ROCKET_SILO: {
        "ingredients": {
            ItemType.STEEL_PLATE: 200,
            ItemType.PROCESSING_UNIT: 50,
            ItemType.CIRCUIT_RED: 100,
            ItemType.CIRCUIT_GREEN: 200,
            ItemType.IRON_GEAR: 100,
        },
        "result_count": 1,
        "time": 30.0,
        "building": "hand",
    },

    # ---- Снаряжение ----
    ItemType.PISTOL: {
        "ingredients": {ItemType.IRON_PLATE: 5, ItemType.COPPER_PLATE: 3},
        "result_count": 1,
        "time": 2.0,
        "building": "hand",
    },
    ItemType.RIFLE: {
        "ingredients": {ItemType.IRON_PLATE: 10, ItemType.IRON_GEAR: 5, ItemType.COPPER_PLATE: 5},
        "result_count": 1,
        "time": 4.0,
        "building": "hand",
    },
    ItemType.ARMOR_LIGHT: {
        "ingredients": {ItemType.IRON_PLATE: 20},
        "result_count": 1,
        "time": 3.0,
        "building": "hand",
    },
    ItemType.ARMOR_HEAVY: {
        "ingredients": {ItemType.STEEL_PLATE: 30, ItemType.COPPER_PLATE: 10},
        "result_count": 1,
        "time": 5.0,
        "building": "hand",
    },
}

# ============================================================
# ДЕРЕВО ИССЛЕДОВАНИЙ — 6 тиров, 6 цветов колб
# ============================================================
RESEARCH_TREE = {
    # === КРАСНЫЕ (Tier 1) ===
    "automation": {
        "name": "Автоматизация",
        "cost": {ItemType.SCIENCE_PACK_RED: 10},
        "time": 30,
        "unlocks": [ItemType.ASSEMBLER, ItemType.INSERTER],
        "prerequisites": [],
        "tier": 1,
    },
    "logistics_1": {
        "name": "Логистика",
        "cost": {ItemType.SCIENCE_PACK_RED: 10},
        "time": 30,
        "unlocks": [ItemType.SPLITTER, ItemType.FILTER_INSERTER],
        "prerequisites": [],
        "tier": 1,
    },
    "military_1": {
        "name": "Стрелковое оружие",
        "cost": {ItemType.SCIENCE_PACK_RED: 10},
        "time": 30,
        "unlocks": [ItemType.RIFLE, ItemType.TURRET_GUN],
        "prerequisites": [],
        "tier": 1,
    },
    "armor_1": {
        "name": "Лёгкая броня",
        "cost": {ItemType.SCIENCE_PACK_RED: 15},
        "time": 30,
        "unlocks": [ItemType.ARMOR_LIGHT],
        "prerequisites": [],
        "tier": 1,
    },
    "stone_walls": {
        "name": "Каменные стены",
        "cost": {ItemType.SCIENCE_PACK_RED: 10},
        "time": 20,
        "unlocks": [ItemType.WALL],
        "prerequisites": [],
        "tier": 1,
    },

    # === КРАСНЫЕ + ЗЕЛЁНЫЕ (Tier 2) ===
    "logistics_2": {
        "name": "Скоростные конвейеры",
        "cost": {ItemType.SCIENCE_PACK_RED: 20, ItemType.SCIENCE_PACK_GREEN: 20},
        "time": 60,
        "unlocks": [ItemType.CONVEYOR_FAST],
        "prerequisites": ["automation", "logistics_1"],
        "tier": 2,
    },
    "electric_energy": {
        "name": "Электроэнергия",
        "cost": {ItemType.SCIENCE_PACK_RED: 20, ItemType.SCIENCE_PACK_GREEN: 15},
        "time": 60,
        "unlocks": [ItemType.DRILL_ELECTRIC, ItemType.POWER_POLE_BIG],
        "prerequisites": ["automation"],
        "tier": 2,
    },
    "advanced_smelting": {
        "name": "Продвинутая плавка",
        "cost": {ItemType.SCIENCE_PACK_RED: 30, ItemType.SCIENCE_PACK_GREEN: 20},
        "time": 90,
        "unlocks": [ItemType.FURNACE_ELECTRIC],
        "prerequisites": ["electric_energy"],
        "tier": 2,
    },
    "automobiles": {
        "name": "Автомобилестроение",
        "cost": {ItemType.SCIENCE_PACK_RED: 25, ItemType.SCIENCE_PACK_GREEN: 25},
        "time": 60,
        "unlocks": [ItemType.CAR],
        "prerequisites": ["logistics_1"],
        "tier": 2,
    },
    "engine_tech": {
        "name": "Двигатели",
        "cost": {ItemType.SCIENCE_PACK_RED: 20, ItemType.SCIENCE_PACK_GREEN: 20},
        "time": 60,
        "unlocks": [ItemType.ENGINE_UNIT],
        "prerequisites": ["automation"],
        "tier": 2,
    },

    # === + СИНИЕ (Tier 3 — нефть и химия) ===
    "oil_processing": {
        "name": "Нефтепереработка",
        "cost": {ItemType.SCIENCE_PACK_RED: 30, ItemType.SCIENCE_PACK_GREEN: 30, ItemType.SCIENCE_PACK_BLUE: 20},
        "time": 120,
        "unlocks": [ItemType.PUMPJACK, ItemType.REFINERY, ItemType.CHEMICAL_PLANT],
        "prerequisites": ["electric_energy", "engine_tech"],
        "tier": 3,
    },
    "plastics": {
        "name": "Пластмассы",
        "cost": {ItemType.SCIENCE_PACK_RED: 30, ItemType.SCIENCE_PACK_GREEN: 30, ItemType.SCIENCE_PACK_BLUE: 20},
        "time": 90,
        "unlocks": [ItemType.PLASTIC],
        "prerequisites": ["oil_processing"],
        "tier": 3,
    },
    "advanced_circuits": {
        "name": "Красные платы",
        "cost": {ItemType.SCIENCE_PACK_RED: 30, ItemType.SCIENCE_PACK_GREEN: 30, ItemType.SCIENCE_PACK_BLUE: 30},
        "time": 120,
        "unlocks": [ItemType.CIRCUIT_RED],
        "prerequisites": ["plastics"],
        "tier": 3,
    },
    "substation_tech": {
        "name": "Подстанции",
        "cost": {ItemType.SCIENCE_PACK_RED: 30, ItemType.SCIENCE_PACK_GREEN: 30, ItemType.SCIENCE_PACK_BLUE: 20},
        "time": 90,
        "unlocks": [ItemType.SUBSTATION],
        "prerequisites": ["electric_energy", "advanced_circuits"],
        "tier": 3,
    },
    "electric_engines": {
        "name": "Электродвигатели",
        "cost": {ItemType.SCIENCE_PACK_RED: 30, ItemType.SCIENCE_PACK_GREEN: 30, ItemType.SCIENCE_PACK_BLUE: 20},
        "time": 90,
        "unlocks": [ItemType.ELECTRIC_ENGINE],
        "prerequisites": ["oil_processing", "engine_tech"],
        "tier": 3,
    },

    # === + СЕРЫЕ (Tier 3-4 — военка) ===
    "military_2": {
        "name": "Бронебойные патроны",
        "cost": {ItemType.SCIENCE_PACK_RED: 20, ItemType.SCIENCE_PACK_GREEN: 20, ItemType.SCIENCE_PACK_GRAY: 20},
        "time": 90,
        "unlocks": [ItemType.PIERCING_AMMO, ItemType.AMMO_AP],
        "prerequisites": ["military_1"],
        "tier": 3,
    },
    "grenades": {
        "name": "Гранаты",
        "cost": {ItemType.SCIENCE_PACK_RED: 15, ItemType.SCIENCE_PACK_GRAY: 15},
        "time": 60,
        "unlocks": [ItemType.GRENADE],
        "prerequisites": ["military_1"],
        "tier": 3,
    },
    "armor_2": {
        "name": "Тяжёлая броня",
        "cost": {ItemType.SCIENCE_PACK_RED: 30, ItemType.SCIENCE_PACK_GREEN: 30, ItemType.SCIENCE_PACK_GRAY: 20},
        "time": 90,
        "unlocks": [ItemType.ARMOR_HEAVY],
        "prerequisites": ["armor_1", "military_2"],
        "tier": 3,
    },
    "tank_tech": {
        "name": "Танки",
        "cost": {
            ItemType.SCIENCE_PACK_RED: 50, ItemType.SCIENCE_PACK_GREEN: 50,
            ItemType.SCIENCE_PACK_GRAY: 40, ItemType.SCIENCE_PACK_BLUE: 20,
        },
        "time": 180,
        "unlocks": [ItemType.TANK, ItemType.TANK_SHELL],
        "prerequisites": ["automobiles", "military_2", "advanced_circuits"],
        "tier": 4,
    },
    "flamethrower_tech": {
        "name": "Огнемёт",
        "cost": {ItemType.SCIENCE_PACK_RED: 30, ItemType.SCIENCE_PACK_GREEN: 20, ItemType.SCIENCE_PACK_GRAY: 30},
        "time": 120,
        "unlocks": [ItemType.TURRET_FLAME],
        "prerequisites": ["military_2", "oil_processing"],
        "tier": 3,
    },

    # === + ФИОЛЕТОВЫЕ (Tier 4 — тяжёлая индустрия) ===
    "railway": {
        "name": "Железные дороги",
        "cost": {ItemType.SCIENCE_PACK_RED: 40, ItemType.SCIENCE_PACK_GREEN: 40, ItemType.SCIENCE_PACK_PURPLE: 30},
        "time": 120,
        "unlocks": [ItemType.RAIL, ItemType.TRAIN_STATION, ItemType.LOCOMOTIVE, ItemType.CARGO_WAGON],
        "prerequisites": ["logistics_2", "engine_tech"],
        "tier": 4,
    },
    "modules": {
        "name": "Модули",
        "cost": {
            ItemType.SCIENCE_PACK_RED: 40, ItemType.SCIENCE_PACK_GREEN: 40,
            ItemType.SCIENCE_PACK_BLUE: 30, ItemType.SCIENCE_PACK_PURPLE: 30,
        },
        "time": 150,
        "unlocks": [ItemType.SPEED_MODULE, ItemType.PRODUCTIVITY_MODULE],
        "prerequisites": ["advanced_circuits"],
        "tier": 4,
    },
    "advanced_material": {
        "name": "Продвинутые материалы",
        "cost": {
            ItemType.SCIENCE_PACK_RED: 50, ItemType.SCIENCE_PACK_GREEN: 50,
            ItemType.SCIENCE_PACK_BLUE: 40, ItemType.SCIENCE_PACK_PURPLE: 40,
        },
        "time": 180,
        "unlocks": [ItemType.LOW_DENSITY_STRUCTURE],
        "prerequisites": ["advanced_circuits", "plastics"],
        "tier": 4,
    },
    "processing_units": {
        "name": "Синие платы",
        "cost": {
            ItemType.SCIENCE_PACK_RED: 50, ItemType.SCIENCE_PACK_GREEN: 50,
            ItemType.SCIENCE_PACK_BLUE: 50, ItemType.SCIENCE_PACK_PURPLE: 30,
        },
        "time": 200,
        "unlocks": [ItemType.PROCESSING_UNIT],
        "prerequisites": ["advanced_circuits", "oil_processing"],
        "tier": 4,
    },

    # === + ЖЁЛТЫЕ (Tier 5 — хай-тек и финал) ===
    "laser_defense": {
        "name": "Лазерная оборона",
        "cost": {
            ItemType.SCIENCE_PACK_RED: 50, ItemType.SCIENCE_PACK_GREEN: 50,
            ItemType.SCIENCE_PACK_BLUE: 50, ItemType.SCIENCE_PACK_GRAY: 30,
            ItemType.SCIENCE_PACK_YELLOW: 20,
        },
        "time": 240,
        "unlocks": [ItemType.TURRET_LASER],
        "prerequisites": ["military_2", "processing_units"],
        "tier": 5,
    },
    "robotics": {
        "name": "Робототехника",
        "cost": {
            ItemType.SCIENCE_PACK_RED: 50, ItemType.SCIENCE_PACK_GREEN: 50,
            ItemType.SCIENCE_PACK_BLUE: 40, ItemType.SCIENCE_PACK_YELLOW: 30,
        },
        "time": 200,
        "unlocks": [ItemType.FLYING_ROBOT_FRAME],
        "prerequisites": ["electric_engines", "processing_units"],
        "tier": 5,
    },
    "rocket_control_tech": {
        "name": "Управление ракетой",
        "cost": {
            ItemType.SCIENCE_PACK_RED: 60, ItemType.SCIENCE_PACK_GREEN: 60,
            ItemType.SCIENCE_PACK_BLUE: 60, ItemType.SCIENCE_PACK_PURPLE: 40,
            ItemType.SCIENCE_PACK_YELLOW: 40,
        },
        "time": 300,
        "unlocks": [ItemType.ROCKET_CONTROL_UNIT],
        "prerequisites": ["modules", "processing_units"],
        "tier": 5,
    },
    "rocket_silo_tech": {
        "name": "Ракетная шахта",
        "cost": {
            ItemType.SCIENCE_PACK_RED: 100, ItemType.SCIENCE_PACK_GREEN: 100,
            ItemType.SCIENCE_PACK_BLUE: 100, ItemType.SCIENCE_PACK_GRAY: 50,
            ItemType.SCIENCE_PACK_PURPLE: 100, ItemType.SCIENCE_PACK_YELLOW: 100,
        },
        "time": 600,
        "unlocks": [ItemType.ROCKET_SILO],
        "prerequisites": ["rocket_control_tech", "advanced_material", "laser_defense"],
        "tier": 5,
    },
}

# ============================================================
# СТАРТОВЫЕ ПРЕДМЕТЫ
# ============================================================
STARTING_ITEMS = {
    ItemType.IRON_PLATE: 50,
    ItemType.COPPER_PLATE: 30,
    ItemType.WOOD: 20,
    ItemType.STONE: 30,
    ItemType.COAL: 30,
    ItemType.DRILL_BURNER: 2,
    ItemType.FURNACE_STONE: 2,
    ItemType.PISTOL: 1,
    ItemType.AMMO_NORMAL: 20,
}

# ============================================================
# ГЕНЕРАЦИЯ МИРА
# ============================================================
WORLD_GEN = {
    "coal_clusters": 30,
    "iron_clusters": 35,
    "copper_clusters": 25,
    "oil_clusters": 8,
    "stone_clusters": 24,
    # Вода теперь заметно реже; отдельные зелёные биомы получают
    # собственный более низкий порог и остаются «влажными».
    "water_lakes": 10,
    "water_threshold": 0.72,
    "green_biome_water_threshold": 0.50,
    "forest_density": 0.3,
    "green_biome_radius_min": 34,
    "green_biome_radius_max": 52,
    # Historical keys are retained for reproducible legacy seeds. They now
    # describe parasite colony sites, not Factorio-style nests.
    "biter_nests": 20,
    "biter_nest_min_distance": 200,
    "parasite_colonies": 20,
    "parasite_colony_min_distance": 200,
    "resource_min_amount": 1000,
    "resource_max_amount": 5000,
    "cluster_min_radius": 3,
    "cluster_max_radius": 8,
}

# ============================================================
# UI МАСШТАБИРОВАНИЕ
# ============================================================
def _positive_dimension(value, fallback):
    """Положительное конечное число или ``fallback`` (для размеров экрана)."""
    if isinstance(value, bool):
        return float(fallback)
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(fallback)
    # NaN не проходит ``number > 0``; inf отсекаем сравнением с inf.
    return number if 0 < number < float('inf') else float(fallback)


def calculate_ui_scale(screen_width, screen_height):
    """
    Автоматический расчёт UI scale от разрешения экрана.
    1080p (1920x1080) = 1.0 (базовое)
    720p  (1280x720)  = 0.67
    1440p (2560x1440) = 1.33
    4K    (3840x2160) = 2.0

    Битые размеры из файла настроек (строка, 0, inf) дают масштаб
    базового разрешения вместо падения на старте.
    """
    # Базовое разрешение
    base_w, base_h = 1920, 1080
    width = _positive_dimension(screen_width, base_w)
    height = _positive_dimension(screen_height, base_h)
    # Используем минимум из двух осей для консервативного скейла
    scale_w = width / base_w
    scale_h = height / base_h
    scale = min(scale_w, scale_h)
    multiplier = _positive_dimension(UI_SCALE_MULT, 1.0)
    # Ограничиваем разумными пределами, затем применяем пользовательский
    # множитель из настроек (ui_scale_pref).
    scale = max(0.5, min(3.0, scale)) * multiplier
    return max(0.4, min(4.0, scale))

# Глобальная переменная (будет установлена в main.py)
UI_SCALE = 1.0

# Явный множитель масштаба интерфейса из настроек ("ui_scale_pref").
# calculate_ui_scale учитывает его автоматически, поэтому все места,
# пересчитывающие UI_SCALE при старте/смене окна, работают единообразно.
UI_SCALE_MULT = 1.0


def ui_scale_multiplier(pref) -> float:
    """Множитель масштаба из значения настройки ui_scale_pref.

    "auto" и любые некорректные значения дают 1.0 (базовый масштаб
    зависит только от разрешения экрана).
    """
    return max(0.5, min(2.0, _positive_dimension(pref, 1.0)))
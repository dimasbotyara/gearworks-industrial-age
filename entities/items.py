"""
entities/items.py — Определения всех предметов, их свойства и отрисовка иконок.
"""
import pygame
from config import ItemType, Colors, TILE_SIZE, RECIPES


# Человекочитаемые имена предметов
ITEM_NAMES = {
    # Сырьё
    ItemType.COAL: "Уголь",
    ItemType.IRON_ORE: "Железная руда",
    ItemType.COPPER_ORE: "Медная руда",
    ItemType.WOOD: "Древесина",
    ItemType.STONE: "Камень",
    ItemType.CRUDE_OIL: "Сырая нефть",

    # Промежуточные
    ItemType.IRON_PLATE: "Железная пластина",
    ItemType.COPPER_PLATE: "Медная пластина",
    ItemType.STEEL_PLATE: "Стальная пластина",
    ItemType.COPPER_WIRE: "Медный провод",
    ItemType.IRON_GEAR: "Шестерня",
    ItemType.CIRCUIT_GREEN: "Зелёная плата",
    ItemType.CIRCUIT_RED: "Красная плата",
    ItemType.PLASTIC: "Пластик",
    ItemType.SULFURIC_ACID: "Серная кислота",
    ItemType.LUBRICANT: "Смазка",
    ItemType.SCIENCE_PACK_RED: "Красная колба",
    ItemType.SCIENCE_PACK_GREEN: "Зелёная колба",
    ItemType.SCIENCE_PACK_BLUE: "Синяя колба",
    ItemType.SCIENCE_PACK_GRAY: "Военная колба",
    ItemType.SCIENCE_PACK_PURPLE: "Фиолетовая колба",
    ItemType.SCIENCE_PACK_YELLOW: "Жёлтая колба",
    ItemType.ENGINE_UNIT: "Двигатель",
    ItemType.ELECTRIC_ENGINE: "Электродвигатель",
    ItemType.PROCESSING_UNIT: "Синяя плата",
    ItemType.GRENADE: "Граната",
    ItemType.PIERCING_AMMO: "Бронебойные патроны",
    ItemType.LOW_DENSITY_STRUCTURE: "Лёгкие конструкции",
    ItemType.ROCKET_CONTROL_UNIT: "Блок управления ракетой",
    ItemType.SPEED_MODULE: "Модуль скорости",
    ItemType.PRODUCTIVITY_MODULE: "Модуль продуктивности",
    ItemType.FLYING_ROBOT_FRAME: "Рама дрона",
    ItemType.ROCKET_FUEL: "Ракетное топливо",
    ItemType.LIGHTWEIGHT_STRUCTURE: "Конструкции ракеты",
    ItemType.ROCKET_CONTROL: "Процессор ракеты",
    ItemType.ROCKET_SILO: "Ракетная шахта",
    ItemType.AMMO_NORMAL: "Патроны",
    ItemType.AMMO_AP: "Бронебойные патроны",
    ItemType.TANK_SHELL: "Танковый снаряд",

    # Здания
    ItemType.CONVEYOR: "Конвейер",
    ItemType.CONVEYOR_FAST: "Скоростной конвейер",
    ItemType.SPLITTER: "Разделитель",
    ItemType.INSERTER: "Манипулятор",
    ItemType.FILTER_INSERTER: "Фильтрующий манипулятор",
    ItemType.DRILL_BURNER: "Твердотоп. бур",
    ItemType.DRILL_ELECTRIC: "Электрический бур",
    ItemType.FURNACE_STONE: "Каменная печь",
    ItemType.FURNACE_ELECTRIC: "Электропечь",
    ItemType.ASSEMBLER: "Сборочный автомат",
    ItemType.STORAGE: "Склад",
    ItemType.CHEST: "Железный сундук",
    ItemType.SIGN: "Табличка",
    ItemType.PIPE: "Труба",
    ItemType.WATER_PUMP: "Водяной насос",
    ItemType.BOILER: "Бойлер",
    ItemType.STEAM_TURBINE: "Паровая турбина",
    ItemType.PUMPJACK: "Нефтевышка",
    ItemType.REFINERY: "НПЗ",
    ItemType.CHEMICAL_PLANT: "Химзавод",
    ItemType.LAB: "Лаборатория",
    ItemType.WALL: "Стена",
    ItemType.TURRET_GUN: "Пулемётная турель",
    ItemType.TURRET_LASER: "Лазерная турель",
    ItemType.TURRET_FLAME: "Огнемётная турель",
    ItemType.POWER_POLE_SMALL: "Малый столб ЛЭП",
    ItemType.POWER_POLE_BIG: "Большой столб ЛЭП",
    ItemType.SUBSTATION: "Подстанция",
    ItemType.RAIL: "Рельсы",
    ItemType.TRAIN_STATION: "Ж/Д станция",
    ItemType.LOCOMOTIVE: "Локомотив",
    ItemType.CARGO_WAGON: "Грузовой вагон",
    ItemType.CAR: "Автомобиль",
    ItemType.TANK: "Танк",

    # Снаряжение
    ItemType.PISTOL: "Пистолет",
    ItemType.RIFLE: "Автомат",
    ItemType.ARMOR_LIGHT: "Лёгкая броня",
    ItemType.ARMOR_HEAVY: "Тяжёлая броня",
    ItemType.AXE: "Топор",
    ItemType.PICKAXE: "Кирка",
}

# Цвета иконок предметов (для маленьких квадратных иконок в инвентаре)
ITEM_ICON_COLORS = {
    ItemType.COAL: Colors.COAL,
    ItemType.IRON_ORE: Colors.IRON_ORE,
    ItemType.COPPER_ORE: Colors.COPPER_ORE,
    ItemType.WOOD: Colors.TREE_TRUNK,
    ItemType.STONE: (140, 140, 135),
    ItemType.CRUDE_OIL: Colors.CRUDE_OIL,
    ItemType.IRON_PLATE: Colors.STEEL_LIGHT,
    ItemType.COPPER_PLATE: Colors.COPPER_METAL,
    ItemType.STEEL_PLATE: (180, 185, 190),
    ItemType.COPPER_WIRE: (200, 130, 50),
    ItemType.IRON_GEAR: Colors.STEEL,
    ItemType.CIRCUIT_GREEN: (40, 160, 50),
    ItemType.CIRCUIT_RED: (200, 50, 40),
    ItemType.PLASTIC: (220, 220, 230),
    ItemType.SULFURIC_ACID: (200, 200, 30),
    ItemType.LUBRICANT: (50, 180, 50),
    ItemType.SCIENCE_PACK_RED: (220, 50, 40),
    ItemType.SCIENCE_PACK_GREEN: (40, 200, 50),
    ItemType.SCIENCE_PACK_BLUE: (50, 100, 220),
    ItemType.SCIENCE_PACK_GRAY: (120, 120, 130),
    ItemType.SCIENCE_PACK_PURPLE: (160, 50, 200),
    ItemType.SCIENCE_PACK_YELLOW: (230, 210, 40),
    ItemType.ENGINE_UNIT: (130, 130, 140),
    ItemType.ELECTRIC_ENGINE: (100, 160, 220),
    ItemType.PROCESSING_UNIT: (50, 50, 220),
    ItemType.GRENADE: (60, 100, 50),
    ItemType.PIERCING_AMMO: (200, 80, 50),
    ItemType.LOW_DENSITY_STRUCTURE: (180, 200, 210),
    ItemType.ROCKET_CONTROL_UNIT: (50, 200, 50),
    ItemType.SPEED_MODULE: (80, 130, 220),
    ItemType.PRODUCTIVITY_MODULE: (180, 60, 60),
    ItemType.FLYING_ROBOT_FRAME: (130, 180, 220),
    ItemType.ROCKET_FUEL: (220, 120, 30),
    ItemType.LIGHTWEIGHT_STRUCTURE: (180, 200, 210),
    ItemType.ROCKET_CONTROL: (50, 200, 50),
    ItemType.ROCKET_SILO: (80, 80, 90),
    ItemType.AMMO_NORMAL: Colors.YELLOW_WARN,
    ItemType.AMMO_AP: (200, 50, 50),
    ItemType.TANK_SHELL: (160, 160, 80),
    ItemType.CONVEYOR: Colors.CONVEYOR_FRAME,
    ItemType.CONVEYOR_FAST: Colors.CONVEYOR_FAST_FRAME,
    ItemType.SPLITTER: Colors.STEEL,
    ItemType.INSERTER: Colors.YELLOW_WARN,
    ItemType.FILTER_INSERTER: (100, 80, 200),
    ItemType.DRILL_BURNER: Colors.RUST,
    ItemType.DRILL_ELECTRIC: Colors.STEEL,
    ItemType.FURNACE_STONE: (160, 150, 130),
    ItemType.FURNACE_ELECTRIC: Colors.STEEL_LIGHT,
    ItemType.ASSEMBLER: Colors.DARK_GREEN,
    ItemType.STORAGE: Colors.RUST_LIGHT,
    ItemType.CHEST: Colors.STEEL,
    ItemType.SIGN: (168, 120, 68),
    ItemType.PIPE: Colors.STEEL_DARK,
    ItemType.WATER_PUMP: Colors.WATER,
    ItemType.BOILER: Colors.RUST_DARK,
    ItemType.STEAM_TURBINE: Colors.STEEL,
    ItemType.PUMPJACK: Colors.OIL,
    ItemType.REFINERY: Colors.RUST,
    ItemType.CHEMICAL_PLANT: (80, 160, 120),
    ItemType.LAB: (180, 180, 200),
    ItemType.WALL: (160, 155, 145),
    ItemType.TURRET_GUN: Colors.DARK_GREEN,
    ItemType.TURRET_LASER: (200, 50, 50),
    ItemType.TURRET_FLAME: Colors.FIRE,
    ItemType.POWER_POLE_SMALL: Colors.POWER_POLE_WOOD,
    ItemType.POWER_POLE_BIG: Colors.POWER_POLE_STEEL,
    ItemType.SUBSTATION: Colors.SUBSTATION,
    ItemType.RAIL: (120, 110, 100),
    ItemType.TRAIN_STATION: Colors.STEEL,
    ItemType.LOCOMOTIVE: (60, 60, 70),
    ItemType.CARGO_WAGON: Colors.RUST,
    ItemType.CAR: (200, 60, 40),
    ItemType.TANK: Colors.DARK_GREEN,
    ItemType.PISTOL: (80, 80, 90),
    ItemType.RIFLE: (60, 60, 65),
    ItemType.ARMOR_LIGHT: Colors.STEEL,
    ItemType.ARMOR_HEAVY: Colors.STEEL_DARK,
    ItemType.AXE: (184, 145, 81),
    ItemType.PICKAXE: (156, 173, 180),
}

# Кэш иконок (рендерятся один раз)
_icon_cache: dict = {}


def get_item_icon(item_type: str, size: int = 24) -> pygame.Surface:
    """
    Получить иконку предмета (кэшированную).
    Рисует геометрические фигуры — разные для каждого типа.
    """
    key = (item_type, size)
    if key in _icon_cache:
        return _icon_cache[key]

    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    color = ITEM_ICON_COLORS.get(item_type, (150, 150, 150))

    # Equipment, machines, and interface-facing items use the bundled Lucide
    # line art. Other resources keep their hand-drawn game-specific icons.
    from renderer.lucide_icons import get_lucide_item_icon
    lucide = get_lucide_item_icon(item_type, size, color)
    if lucide is not None:
        _icon_cache[key] = lucide
        return lucide

    half = size // 2
    qr = size // 4

    # Разные формы для категорий
    if item_type in (ItemType.COAL, ItemType.IRON_ORE,
                     ItemType.COPPER_ORE, ItemType.STONE):
        # Руды/камень: скала + прожилки/кристаллы (как на тайлах в мире)
        rock = (96, 90, 84) if item_type != ItemType.COAL else (38, 38, 46)
        if item_type == ItemType.COPPER_ORE:
            rock = (92, 82, 72)
        elif item_type == ItemType.STONE:
            rock = (120, 118, 112)
        points = [
            (qr, 2), (size - qr, 3),
            (size - 2, half), (size - qr, size - 3),
            (qr, size - 2), (2, half),
        ]
        pygame.draw.polygon(surf, rock, points)
        pygame.draw.polygon(surf, (255, 255, 255, 70), points, 1)
        # Тёмная подложка снизу для объёма
        pygame.draw.polygon(surf, (0, 0, 0, 50),
                            [(2, half), (qr, size - 2),
                             (size - qr, size - 3), (size - 2, half)])
        import random as _random
        seed = sum((index + 1) * ord(char)
                   for index, char in enumerate(item_type))
        rng = _random.Random(seed & 0xFFFF)
        if item_type == ItemType.COAL:
            for _ in range(3):
                bx = rng.randint(5, size - 6)
                by = rng.randint(5, size - 6)
                s = rng.randint(2, 3)
                pygame.draw.polygon(surf, (18, 18, 24),
                                    [(bx, by - s), (bx + s, by),
                                     (bx, by + s), (bx - s, by)])
                pygame.draw.polygon(surf, (90, 95, 115),
                                    [(bx, by - s), (bx + s, by), (bx, by)])
        elif item_type == ItemType.IRON_ORE:
            for _ in range(3):
                sx = rng.randint(4, size - 5)
                sy = rng.randint(4, size - 5)
                ex = max(2, min(size - 3, sx + rng.randint(-4, 4)))
                ey = max(2, min(size - 3, sy + rng.randint(-4, 4)))
                pygame.draw.line(surf, (120, 78, 48), (sx, sy), (ex, ey), 2)
                pygame.draw.line(surf, (205, 200, 195), (sx, sy), (ex, ey), 1)
        elif item_type == ItemType.COPPER_ORE:
            for _ in range(3):
                sx = rng.randint(4, size - 5)
                sy = rng.randint(4, size - 5)
                ex = max(2, min(size - 3, sx + rng.randint(-5, 5)))
                ey = max(2, min(size - 3, sy + rng.randint(-5, 5)))
                pygame.draw.line(surf, (150, 88, 42), (sx, sy), (ex, ey), 2)
                pygame.draw.line(surf, (220, 150, 80), (sx, sy), (ex, ey), 1)
            if rng.random() < 0.6:
                pygame.draw.circle(surf, (95, 165, 105),
                                   (rng.randint(6, size - 7),
                                    rng.randint(6, size - 7)), 2)
        else:  # STONE — трещинки
            for _ in range(2):
                sx = rng.randint(5, size - 6)
                sy = rng.randint(5, size - 6)
                pygame.draw.line(surf, (80, 78, 74), (sx, sy),
                                 (sx + rng.randint(-4, 4),
                                  sy + rng.randint(-4, 4)), 1)

    elif item_type == ItemType.CRUDE_OIL:
        # Нефтяная лужа: тёмный глянец + радужный отблеск
        pygame.draw.ellipse(surf, (35, 18, 48),
                            (2, half - 4, size - 4, 9))
        pygame.draw.ellipse(surf, (80, 35, 100),
                            (4, half - 3, size - 8, 6))
        pygame.draw.ellipse(surf, (150, 110, 190, 160),
                            (6, half - 2, size // 2, 3))

    elif item_type == ItemType.WATER_PUMP:
        # Водяной насос: бирюзовая вода внизу + металлическая помпа.
        pygame.draw.ellipse(surf, (45, 120, 150, 220),
                            (2, half, size - 4, half - 3))
        pygame.draw.arc(surf, (170, 225, 235),
                        (4, half + 1, size - 8, half - 5), 0, 3.14, 1)
        pygame.draw.rect(surf, (75, 82, 88),
                         (half - 3, 4, 6, half + 2), border_radius=2)
        pygame.draw.rect(surf, (150, 155, 160),
                         (half - 5, 3, 10, 3), border_radius=1)
        pygame.draw.line(surf, (205, 230, 235),
                         (half, 6), (half, half - 1), 1)

    elif item_type in (ItemType.IRON_PLATE, ItemType.COPPER_PLATE,
                       ItemType.STEEL_PLATE):
        # Пластина — прямоугольник с бликом
        pygame.draw.rect(surf, color, (3, 5, size - 6, size - 10))
        pygame.draw.line(surf, (255, 255, 255, 80),
                         (5, 7), (size - 5, 7), 1)

    elif item_type == ItemType.IRON_GEAR:
        # Шестерня — круг с зубцами
        import math
        cx, cy = half, half
        r = half - 3
        pygame.draw.circle(surf, color, (cx, cy), r)
        pygame.draw.circle(surf, (40, 40, 45), (cx, cy), r // 2)
        for i in range(8):
            angle = i * math.pi / 4
            x1 = int(cx + math.cos(angle) * (r - 1))
            y1 = int(cy + math.sin(angle) * (r - 1))
            x2 = int(cx + math.cos(angle) * (r + 2))
            y2 = int(cy + math.sin(angle) * (r + 2))
            pygame.draw.line(surf, color, (x1, y1), (x2, y2), 2)

    elif item_type in (ItemType.CIRCUIT_GREEN, ItemType.CIRCUIT_RED):
        # Плата — прямоугольник с линиями
        bg = (30, 80, 30) if 'green' in item_type else (120, 30, 30)
        pygame.draw.rect(surf, bg, (2, 3, size - 4, size - 6))
        line_color = (100, 200, 100) if 'green' in item_type else (200, 100, 100)
        for i in range(3):
            y = 6 + i * (size // 4)
            pygame.draw.line(surf, line_color, (4, y), (size - 4, y), 1)
        for i in range(2):
            x = 6 + i * (size // 3)
            pygame.draw.line(surf, line_color, (x, 5), (x, size - 5), 1)

    elif item_type == ItemType.COPPER_WIRE:
        # Провод — волнистая линия
        import math
        points = []
        for i in range(size):
            y = half + int(math.sin(i * 0.5) * qr)
            points.append((i, y))
        if len(points) > 1:
            pygame.draw.lines(surf, color, False, points, 2)

    elif item_type in (ItemType.AMMO_NORMAL, ItemType.AMMO_AP):
        # Патрон — вытянутый прямоугольник
        bullet_color = Colors.YELLOW_WARN if item_type == ItemType.AMMO_NORMAL else (200, 50, 50)
        pygame.draw.rect(surf, bullet_color, (half - 3, 2, 6, size - 4))
        pygame.draw.rect(surf, (200, 140, 50), (half - 3, 2, 6, size // 3))

    elif item_type in (ItemType.SCIENCE_PACK_RED, ItemType.SCIENCE_PACK_GREEN):
        # Колба — кружок с пузырьками
        flask_color = (220, 50, 40) if 'red' in item_type else (40, 200, 50)
        pygame.draw.circle(surf, flask_color, (half, half + 2), half - 3)
        pygame.draw.rect(surf, (200, 200, 210), (half - 2, 2, 4, half - 2))
        pygame.draw.circle(surf, (255, 255, 255, 100),
                           (half - 2, half + 1), 2)

    elif item_type == ItemType.WOOD:
        # Бревно
        pygame.draw.rect(surf, Colors.TREE_TRUNK, (3, half - 3, size - 6, 6))
        pygame.draw.circle(surf, (100, 70, 40), (4, half), 3)
        pygame.draw.circle(surf, (90, 60, 35), (size - 4, half), 3)

    elif item_type in (ItemType.PISTOL, ItemType.RIFLE):
        # Оружие — силуэт сверху: затвор, ствол, рукоять, спусковая скоба
        slide = (52, 54, 60)
        slide_hi = (120, 124, 132)
        grip = (96, 64, 34)
        if item_type == ItemType.PISTOL:
            # Затвор
            pygame.draw.rect(surf, slide, (3, half - 3, size - 10, 6))
            pygame.draw.rect(surf, slide_hi, (3, half - 3, size - 10, 2))
            # Ствол (мушка)
            pygame.draw.rect(surf, slide, (size - 8, half - 2, 5, 4))
            # Рукоять
            pygame.draw.rect(surf, grip, (half - 1, half + 2, 5, half - 2))
            # Спусковая скоба
            pygame.draw.rect(surf, slide, (half - 4, half + 1, 3, 3), 1)
        else:
            # Автомат: длинный ствол, магазин, приклад
            pygame.draw.rect(surf, slide, (2, half - 2, size - 6, 4))
            pygame.draw.rect(surf, slide_hi, (2, half - 2, size - 6, 1))
            pygame.draw.rect(surf, slide, (size - 6, half - 1, 4, 2))
            pygame.draw.rect(surf, grip, (half + 2, half + 1, 4, half - 2))
            pygame.draw.rect(surf, grip, (2, half - 3, 4, 6))

    else:
        # Дефолт — квадрат с буквой
        pygame.draw.rect(surf, color, (2, 2, size - 4, size - 4))
        pygame.draw.rect(surf, (255, 255, 255, 60),
                         (2, 2, size - 4, size - 4), 1)

    _icon_cache[key] = surf
    return surf


def get_item_name(item_type: str) -> str:
    """Получить человекочитаемое название."""
    return ITEM_NAMES.get(item_type, item_type)


def get_recipe(item_type: str) -> dict:
    """Получить рецепт крафта."""
    return RECIPES.get(item_type)


def can_craft(item_type: str, inventory) -> bool:
    """Можно ли скрафтить предмет с данным инвентарём."""
    recipe = get_recipe(item_type)
    if recipe is None:
        return False
    if recipe.get('building') not in ('hand', None) and not recipe.get('hand_craftable', False):
        return False  # Нужен автомат/печь
    return inventory.has_items(recipe['ingredients'])


def craft_item(item_type: str, inventory) -> bool:
    """
    Скрафтить предмет вручную.
    Возвращает True если успешно.
    """
    recipe = get_recipe(item_type)
    if recipe is None:
        return False
    if recipe.get('building') not in ('hand', None) and not recipe.get('hand_craftable', False):
        return False
    if not inventory.has_items(recipe['ingredients']):
        return False

    count = recipe.get('result_count', 1)
    # Не тратим ингредиенты, если результат не поместится.
    if not inventory.can_fit_items({item_type: count}):
        return False

    # Забираем ингредиенты
    inventory.remove_items(recipe['ingredients'])
    # Добавляем результат
    inventory.add_item(item_type, count)
    return True


# Предметы, которые можно крафтить вручную (для отображения в меню)
def get_hand_craftable() -> list:
    """Список item_type, которые крафтятся руками."""
    result = []
    for item_type, recipe in RECIPES.items():
        if recipe.get('building') in ('hand', None) or recipe.get('hand_craftable', False):
            result.append(item_type)
    return result
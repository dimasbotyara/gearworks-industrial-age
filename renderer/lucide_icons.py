"""Offline Lucide icon loader for the Pygame UI.

The SVG and pre-rasterized PNG resources live in ``assets/icons/lucide``;
there is deliberately no npm, browser, or network dependency at runtime.
"""
from functools import lru_cache

import pygame

from config import ItemType
from paths import resource_path


LUCIDE_ITEM_ICONS = {
    ItemType.AXE: "axe",
    ItemType.PICKAXE: "pickaxe",
    ItemType.PISTOL: "sword",
    ItemType.RIFLE: "swords",
    ItemType.ARMOR_LIGHT: "shirt",
    ItemType.ARMOR_HEAVY: "shield",
    ItemType.CONVEYOR: "arrow-left-right",
    ItemType.CONVEYOR_FAST: "move",
    ItemType.SPLITTER: "route",
    ItemType.INSERTER: "hand",
    ItemType.FILTER_INSERTER: "hand",
    ItemType.DRILL_BURNER: "drill",
    ItemType.DRILL_ELECTRIC: "drill",
    ItemType.FURNACE_STONE: "flame",
    ItemType.FURNACE_ELECTRIC: "factory",
    ItemType.ASSEMBLER: "workflow",
    ItemType.STORAGE: "warehouse",
    ItemType.CHEST: "box",
    ItemType.SIGN: "map",
    ItemType.PIPE: "workflow",
    ItemType.WATER_PUMP: "droplets",
    ItemType.BOILER: "flame",
    ItemType.STEAM_TURBINE: "zap",
    ItemType.PUMPJACK: "fuel",
    ItemType.REFINERY: "factory",
    ItemType.CHEMICAL_PLANT: "flask-conical",
    ItemType.LAB: "flask-round",
    ItemType.WALL: "shield",
    ItemType.TURRET_GUN: "crosshair",
    ItemType.TURRET_LASER: "zap",
    ItemType.TURRET_FLAME: "flame",
    ItemType.POWER_POLE_SMALL: "zap",
    ItemType.POWER_POLE_BIG: "zap",
    ItemType.SUBSTATION: "zap",
    ItemType.RAIL: "train-front",
    ItemType.TRAIN_STATION: "train-front",
    ItemType.LOCOMOTIVE: "train-front",
    ItemType.CARGO_WAGON: "package",
    ItemType.CAR: "car",
    ItemType.TANK: "shield",
    ItemType.ROCKET_SILO: "factory",
    ItemType.GRENADE: "flame",
    ItemType.SCIENCE_PACK_RED: "flask-conical",
    ItemType.SCIENCE_PACK_GREEN: "flask-conical",
    ItemType.SCIENCE_PACK_BLUE: "flask-conical",
    ItemType.SCIENCE_PACK_GRAY: "flask-conical",
    ItemType.SCIENCE_PACK_PURPLE: "flask-conical",
    ItemType.SCIENCE_PACK_YELLOW: "flask-conical",
}


@lru_cache(maxsize=512)
def _load_icon(name: str) -> pygame.Surface | None:
    path = resource_path(f"assets/icons/lucide/{name}.png")
    try:
        return pygame.image.load(str(path))
    except (pygame.error, FileNotFoundError):
        return None


@lru_cache(maxsize=2048)
def get_lucide_icon(name: str, size: int = 24,
                    color: tuple = (225, 220, 205)) -> pygame.Surface | None:
    """Return a cached, resized and tinted Lucide surface or ``None``."""
    source = _load_icon(str(name))
    if source is None:
        return None
    size = max(1, int(size))
    if source.get_size() == (size, size):
        icon = source.copy()
    else:
        icon = pygame.transform.smoothscale(source, (size, size))
    rgba = tuple(color[:3]) + (255,)
    icon.fill(rgba, special_flags=pygame.BLEND_RGBA_MULT)
    return icon


def get_lucide_item_icon(item_type: str, size: int = 24,
                         color: tuple = (225, 220, 205)) -> pygame.Surface | None:
    name = LUCIDE_ITEM_ICONS.get(item_type)
    return get_lucide_icon(name, size, color) if name else None

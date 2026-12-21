"""
buildings/storage.py — Склад (сундук) 2x2.
Пассивное хранилище с большим инвентарём.
"""
import pygame
from config import Colors, Direction, ItemType, TILE_SIZE, MAX_STACK_SIZE
from buildings.building_base import Building
from entities.inventory import Inventory


class Storage(Building):
    """
    Склад 2x2. Хранит предметы, манипуляторы могут класть/забирать.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.STORAGE, tx, ty, rotation)
        self.max_health = 200.0
        self.health = 200.0

        self.inventory = Inventory(48)  # Большой инвентарь

    def accept_input(self, item_type: str) -> bool:
        """Принять предмет."""
        overflow = self.inventory.add_item(item_type, 1)
        return overflow == 0

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        self.is_working = not self.inventory.is_empty()

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, Colors.RUST_LIGHT, (isx, isy, sw, sh))
            return

        # Ящик
        pygame.draw.rect(surface, Colors.RUST_DARK,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Крышка (более светлая верхняя часть)
        lid_h = max(2, sh // 4)
        pygame.draw.rect(surface, Colors.RUST_LIGHT,
                         (isx + 2, isy + 2, sw - 4, lid_h))

        # Замок/ручка
        lock_w = max(2, sw // 6)
        lock_h = max(2, sh // 6)
        lock_x = isx + sw // 2 - lock_w // 2
        lock_y = isy + lid_h + 1
        pygame.draw.rect(surface, Colors.STEEL, (lock_x, lock_y, lock_w, lock_h))

        # Заполненность (визуальная)
        items = self.inventory.get_all_items()
        fill_count = sum(items.values()) if items else 0
        max_capacity = self.inventory.size * MAX_STACK_SIZE
        fill_frac = min(1.0, fill_count / max_capacity) if max_capacity > 0 else 0

        if fill_frac > 0 and sh > 12:
            fill_h = int((sh - lid_h - 6) * fill_frac)
            fill_y = isy + sh - 3 - fill_h
            # Цвет заполнения — первый предмет
            fill_color = Colors.STEEL
            if items:
                from entities.items import ITEM_ICON_COLORS
                first_item = list(items.keys())[0]
                fill_color = ITEM_ICON_COLORS.get(first_item, Colors.STEEL)
            pygame.draw.rect(surface, fill_color,
                             (isx + 4, fill_y, sw - 8, fill_h))

        # Рамка
        pygame.draw.rect(surface, Colors.RUST, (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['inventory'] = self.inventory.to_dict()
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        inv = data.get('inventory')
        if inv:
            self.inventory.load_from_dict(inv)
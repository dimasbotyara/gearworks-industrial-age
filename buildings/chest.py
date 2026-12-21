"""
buildings/chest.py — Железный сундук 1x1.
Вмещает столько же слотов, сколько инвентарь игрока (PLAYER_INVENTORY_SIZE).
Поддерживает загрузку бурами, конвейерами и манипуляторами, а также
ревизионную синхронизацию для мультиплеера без дюпа предметов.
"""
import threading
import pygame

from config import (
    Colors, Direction, ItemType, TILE_SIZE,
    PLAYER_INVENTORY_SIZE, MAX_STACK_SIZE,
)
from buildings.building_base import Building
from entities.inventory import Inventory


class Chest(Building):
    """Железный сундук 1x1 с инвентарём размером как у игрока."""

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.CHEST, tx, ty, rotation)
        self.max_health = 150.0
        self.health = 150.0

        self.inventory = Inventory(PLAYER_INVENTORY_SIZE)
        self.inventory_rev = 0
        self._sync_dirty = False
        self._authority_client = False
        self._lock = threading.RLock()

    def mark_inventory_changed(self):
        """Увеличить ревизию и пометить сундук для рассылки клиентам."""
        with self._lock:
            self.inventory_rev += 1
            self._sync_dirty = True

    def accept_input(self, item_type: str) -> bool:
        """Принять один предмет (от манипулятора, бура или конвейера)."""
        if not item_type or self._authority_client:
            return False
        with self._lock:
            overflow = self.inventory.add_item(item_type, 1)
            if overflow == 0:
                self.mark_inventory_changed()
                return True
            return False

    def accept_item(self, item_type: str) -> bool:
        """Совместимость с конвейерами, бурами и манипуляторами."""
        return self.accept_input(item_type)

    def snapshot(self) -> dict:
        """Атомарный снимок содержимого и ревизии для сети."""
        with self._lock:
            return {
                'tx': int(self.tx),
                'ty': int(self.ty),
                'slots': self.inventory.to_dict(),
                'rev': int(self.inventory_rev),
            }

    def apply_sync(self, slots: list, rev: int) -> bool:
        """Применить авторитетный снимок с хоста, игнорируя устаревшие пакеты."""
        if not isinstance(slots, list):
            return False
        try:
            incoming_rev = int(rev)
        except (TypeError, ValueError):
            return False
        with self._lock:
            if incoming_rev < self.inventory_rev:
                return False
            self.inventory.load_from_dict(slots)
            self.inventory_rev = incoming_rev
            self._sync_dirty = False
            return True

    def consume_sync_dirty(self) -> dict | None:
        """Вернуть снимок для рассылки, если сундук менялся с последней отправки."""
        with self._lock:
            if not self._sync_dirty:
                return None
            self._sync_dirty = False
            return {
                'tx': int(self.tx),
                'ty': int(self.ty),
                'slots': self.inventory.to_dict(),
                'rev': int(self.inventory_rev),
            }

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        self.is_working = not self.inventory.is_empty()

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = max(1, int(rect.w * camera.zoom))
        sh = max(1, int(rect.h * camera.zoom))
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, Colors.STEEL, (isx, isy, sw, sh))
            return

        # Небольшой отступ, чтобы сундук выглядел как компактная коробочка
        pad = max(1, sw // 10)
        box = pygame.Rect(isx + pad, isy + pad, max(2, sw - pad * 2),
                          max(2, sh - pad * 2))

        # Железный корпус
        pygame.draw.rect(surface, Colors.STEEL_DARK, box)
        lid_h = max(2, box.h // 3)
        pygame.draw.rect(surface, Colors.STEEL_LIGHT,
                         (box.x + 1, box.y + 1, max(1, box.w - 2), lid_h))
        pygame.draw.rect(surface, Colors.STEEL,
                         (box.x + 1, box.y + lid_h,
                          max(1, box.w - 2), max(1, box.h - lid_h - 1)))

        # Заклёпки по углам
        if box.w >= 14:
            rivet_r = max(1, int(camera.zoom))
            rivet_inset = max(4, box.w // 7)
            rivet_color = (210, 216, 222)
            for rx, ry in (
                (box.x + rivet_inset, box.y + rivet_inset),
                (box.right - rivet_inset, box.y + rivet_inset),
                (box.x + rivet_inset, box.bottom - rivet_inset),
                (box.right - rivet_inset, box.bottom - rivet_inset),
            ):
                pygame.draw.circle(surface, rivet_color, (rx, ry), rivet_r)

        # Защёлка посередине
        latch_w = max(2, box.w // 5)
        latch_h = max(2, box.h // 4)
        pygame.draw.rect(
            surface, (220, 200, 110),
            (box.centerx - latch_w // 2, box.y + lid_h - latch_h // 3,
             latch_w, latch_h),
        )

        # Полоска заполнения внизу
        fill = self.inventory.get_fill_percent()
        if fill > 0 and box.w >= 10:
            bar_h = max(2, box.h // 10)
            bar_w = max(1, int((box.w - 4) * min(1.0, fill)))
            pygame.draw.rect(surface, (30, 35, 40),
                             (box.x + 2, box.bottom - bar_h - 2,
                              max(1, box.w - 4), bar_h))
            pygame.draw.rect(surface, Colors.UI_HIGHLIGHT,
                             (box.x + 2, box.bottom - bar_h - 2,
                              bar_w, bar_h))

        pygame.draw.rect(surface, (45, 50, 58), box, max(1, int(camera.zoom)))

    def to_dict(self):
        with self._lock:
            d = super().to_dict()
            d['inventory'] = self.inventory.to_dict()
            d['rev'] = int(self.inventory_rev)
            return d

    def load_from_dict(self, data):
        with self._lock:
            super().load_from_dict(data)
            inv = data.get('inventory')
            self.inventory.load_from_dict(inv if isinstance(inv, list) else [])
            raw_rev = data.get('rev', 0)
            self.inventory_rev = (int(raw_rev)
                                  if isinstance(raw_rev, int) and not isinstance(raw_rev, bool)
                                  else 0)
            self._sync_dirty = False

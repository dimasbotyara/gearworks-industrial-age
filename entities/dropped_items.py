"""World-space stacks that can be collected into an inventory."""
from dataclasses import dataclass
import math

import pygame

from config import ItemType, MAX_STACK_SIZE
from entities.items import get_item_icon


MAX_WORLD_STACK = MAX_STACK_SIZE
PICKUP_RADIUS = 36.0


@dataclass
class DroppedItem:
    item_type: str
    count: int
    x: float
    y: float
    age: float = 0.0
    phase: float = 0.0

    def to_dict(self) -> dict:
        return {
            'type': self.item_type,
            'count': int(self.count),
            'x': round(float(self.x), 1),
            'y': round(float(self.y), 1),
            'age': round(float(self.age), 2),
            'phase': round(float(self.phase), 3),
        }


class DroppedItemManager:
    """Owns dropped stacks, renders them, and transfers them to players."""

    def __init__(self):
        self.items: list[DroppedItem] = []

    def drop(self, item_type: str, count: int, x: float, y: float) -> int:
        """Create one or more world stacks; return the amount accepted."""
        try:
            remaining = max(0, int(count))
        except (TypeError, ValueError):
            return 0
        if not item_type or remaining <= 0:
            return 0

        # Merge nearby piles first, keeping each world stack at the familiar
        # inventory limit. Any overflow becomes another visible pile.
        for item in self.items:
            if item.item_type != item_type or item.count >= MAX_WORLD_STACK:
                continue
            if (item.x - x) ** 2 + (item.y - y) ** 2 > 28 ** 2:
                continue
            added = min(remaining, MAX_WORLD_STACK - item.count)
            item.count += added
            remaining -= added
            if remaining <= 0:
                break
        while remaining > 0:
            amount = min(MAX_WORLD_STACK, remaining)
            self.items.append(DroppedItem(
                item_type, amount, float(x), float(y),
                phase=(len(self.items) * 2.399963229728653) % math.tau,
            ))
            remaining -= amount
        return int(count)

    def update(self, dt: float, player) -> None:
        if not player:
            return
        radius_sq = PICKUP_RADIUS * PICKUP_RADIUS
        for item in self.items[:]:
            item.age += max(0.0, float(dt))
            if not getattr(player, 'alive', True):
                continue
            if (item.x - player.x) ** 2 + (item.y - player.y) ** 2 > radius_sq:
                continue
            item.count = player.inventory.add_item(item.item_type, item.count)
            if item.count <= 0:
                self.items.remove(item)

    def render(self, surface: pygame.Surface, camera) -> None:
        for item in self.items:
            sx, sy = camera.world_to_screen(item.x, item.y)
            size = max(10, min(28, round(22 * camera.zoom)))
            bob = math.sin(item.age * 3.2 + item.phase) * max(1.0, 2.0 * camera.zoom)
            cx, cy = round(sx), round(sy + bob)
            rect = pygame.Rect(cx - size // 2, cy - size // 2,
                               size, size)
            pygame.draw.ellipse(surface, (12, 12, 14, 105),
                                (rect.x - 2, rect.bottom - 1,
                                 rect.w + 4, max(4, size // 3)))
            pygame.draw.rect(surface, (35, 32, 29), rect, border_radius=4)
            pygame.draw.rect(surface, (214, 168, 75), rect, 1, border_radius=4)
            icon = get_item_icon(item.item_type, max(8, size - 6))
            surface.blit(icon, (cx - icon.get_width() // 2,
                                cy - icon.get_height() // 2))
            if item.count > 1 and size >= 18:
                from utils import create_font, draw_text
                font = create_font(9, bold=True)
                draw_text(surface, str(item.count), rect.right + 2,
                          rect.bottom + 1, font, (250, 240, 218),
                          anchor='bottomright')

    def to_dict(self) -> list[dict]:
        return [item.to_dict() for item in self.items if item.count > 0]

    def load_from_dict(self, data) -> None:
        self.items.clear()
        if not isinstance(data, list):
            return
        valid_types = {
            value for name, value in vars(ItemType).items()
            if not name.startswith('_') and isinstance(value, str)
        }
        for entry in data:
            if not isinstance(entry, dict):
                continue
            item_type = entry.get('type')
            if item_type not in valid_types:
                continue
            try:
                count = max(0, int(entry.get('count', 0)))
                x, y = float(entry['x']), float(entry['y'])
                age = max(0.0, float(entry.get('age', 0.0)))
                phase = float(entry.get('phase', 0.0))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if not all(math.isfinite(value) for value in (x, y, age, phase)):
                continue
            while count > 0:
                amount = min(MAX_WORLD_STACK, count)
                self.items.append(DroppedItem(
                    item_type, amount, x, y, age, phase
                ))
                count -= amount

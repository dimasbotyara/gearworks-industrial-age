"""
world/tile.py — Тайл: одна клетка сетки мира.
Хранит тип поверхности, количество ресурса, глубину воды.
"""
import math
from config import TileType, Colors


TILE_BASE_COLORS = {
    TileType.GROUND:  Colors.GROUND,
    TileType.WATER:   Colors.WATER,
    TileType.COAL:    Colors.COAL,
    TileType.IRON:    Colors.IRON_ORE,
    TileType.COPPER:  Colors.COPPER_ORE,
    TileType.OIL:     Colors.OIL,
    TileType.TREE:    Colors.GROUND,
}


class Tile:
    __slots__ = (
        'tx', 'ty', 'tile_type', 'resource_amount', 'resource_max',
        'building', 'pollution', 'color', 'is_water', 'variation',
        'water_timer', '_base_color', '_polluted', 'water_depth',
    )

    def __init__(self, tx: int, ty: int, tile_type: int = TileType.GROUND,
                 resource_amount: int = 0):
        self.tx = tx
        self.ty = ty
        self.tile_type = tile_type
        self.resource_amount = resource_amount
        self.resource_max = resource_amount
        self.building = None
        self.pollution = 0.0
        self.water_timer = 0.0
        self._polluted = False
        self.water_depth = 0.0  # 0.0 = берег, 1.0 = глубина

        self.is_water = (tile_type == TileType.WATER)
        self.variation = 0
        self._base_color = TILE_BASE_COLORS.get(tile_type, Colors.GROUND)
        self.color = self._pick_color()

    def _get_water_color(self):
        """Вода — еле заметный переход глубины."""
        d = max(0.0, min(1.0, self.water_depth))

        # Все оттенки близкие, разница минимальная
        shallow = (38, 72, 88)
        mid = (32, 62, 78)
        deep = (26, 52, 68)

        if d < 0.5:
            t = d / 0.5
            r = int(shallow[0] * (1 - t) + mid[0] * t)
            g = int(shallow[1] * (1 - t) + mid[1] * t)
            b = int(shallow[2] * (1 - t) + mid[2] * t)
        else:
            t = (d - 0.5) / 0.5
            r = int(mid[0] * (1 - t) + deep[0] * t)
            g = int(mid[1] * (1 - t) + deep[1] * t)
            b = int(mid[2] * (1 - t) + deep[2] * t)

        return (r, g, b)

    def _pick_color(self):
        base = self._base_color

        if self.tile_type == TileType.GROUND:
            # Хеш-рандом на основе координат — никаких sin-паттернов
            h = ((self.tx * 374761393 + self.ty * 668265263) ^ 0x5DEECE66D) & 0xFFFFFFFF
            # Извлекаем несколько независимых значений из хеша
            r1 = ((h >> 0) & 0xFF) / 255.0  # 0..1
            r2 = ((h >> 8) & 0xFF) / 255.0
            r3 = ((h >> 16) & 0xFF) / 255.0

            # Второй хеш для крупных пятен (берём соседние координаты)
            bx = self.tx // 5
            by = self.ty // 5
            h2 = ((bx * 797003437 + by * 912364861) ^ 0xABCDEF01) & 0xFFFFFFFF
            r4 = ((h2 >> 0) & 0xFF) / 255.0

            # Третий хеш для совсем больших зон
            zx = self.tx // 17
            zy = self.ty // 13
            h3 = ((zx * 1299709 + zy * 1500450271) ^ 0x13375EED) & 0xFFFFFFFF
            r5 = ((h3 >> 0) & 0xFF) / 255.0

            # Микс: мелкий шум + средние пятна + большие зоны
            offset = int((r1 - 0.5) * 8 + (r2 - 0.5) * 4 + (r4 - 0.5) * 12 + (r5 - 0.5) * 8)

            # Сдвиг оттенка от больших зон
            hue = int((r5 - 0.5) * 6 + (r3 - 0.5) * 3)

            return (
                max(0, min(255, base[0] + offset + hue)),
                max(0, min(255, base[1] + offset)),
                max(0, min(255, base[2] + offset - hue)),
            )

        if self.tile_type == TileType.WATER:
            return self._get_water_color()

        # Ресурсы — тоже через хеш
        h = ((self.tx * 48611 + self.ty * 95929) ^ 0xDEADBEEF) & 0xFFFFFFFF
        offset = int((((h >> 0) & 0xFF) / 255.0 - 0.5) * 10)
        return (
            max(0, min(255, base[0] + offset)),
            max(0, min(255, base[1] + offset)),
            max(0, min(255, base[2] + offset)),
        )

    def deplete(self, amount: float = 1.0) -> float:
        if self.resource_amount <= 0:
            return 0.0
        actual = min(amount, self.resource_amount)
        self.resource_amount -= actual
        if self.resource_amount <= 0:
            self.resource_amount = 0
            self._on_depleted()
        return actual

    def _on_depleted(self):
        self.tile_type = TileType.GROUND
        self.is_water = False
        self._base_color = Colors.GROUND
        self.color = self._pick_color()

    def is_depleted(self) -> bool:
        return self.resource_max > 0 and self.resource_amount <= 0

    def is_resource(self) -> bool:
        return self.tile_type in (
            TileType.COAL, TileType.IRON, TileType.COPPER, TileType.OIL
        )

    def is_passable(self) -> bool:
        return not self.is_water and self.building is None

    def is_passable_for_biter(self) -> bool:
        return not self.is_water

    def update(self, dt: float):
        if self.tile_type == TileType.WATER:
            self.water_timer += dt

            # Волны на основе глубины + времени
            d = self.water_depth
            wave = (math.sin(
                self.water_timer * 0.8 + self.tx * 0.3 + self.ty * 0.2
            ) + 1) / 2

            # Амплитуда волн зависит от глубины (мелко = больше волн)
            wave_strength = (1.0 - d * 0.5) * 15

            base = self._get_water_color()

            if self.pollution > 200:
                self._polluted = True
                p_factor = min(1.0, self.pollution / 500)
                r = int(base[0] + wave * wave_strength + p_factor * 20)
                g = int(base[1] + wave * wave_strength * 0.5 + p_factor * 10)
                b = int(base[2] - p_factor * 40 + wave * wave_strength * 0.3)
            else:
                self._polluted = False
                r = int(base[0] + wave * wave_strength)
                g = int(base[1] + wave * wave_strength * 0.8)
                b = int(base[2] + wave * wave_strength * 0.5)

            self.color = (
                max(0, min(255, r)),
                max(0, min(255, g)),
                max(0, min(255, b)),
            )

    def get_resource_fraction(self) -> float:
        if self.resource_max <= 0:
            return 0.0
        return self.resource_amount / self.resource_max

    def to_dict(self) -> dict:
        return {
            'tx': self.tx,
            'ty': self.ty,
            'type': self.tile_type,
            'amount': self.resource_amount,
            'max': self.resource_max,
            'pollution': round(self.pollution, 2),
            'water_depth': round(self.water_depth, 2),
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'Tile':
        t = cls(
            data['tx'], data['ty'],
            data.get('type', TileType.GROUND),
            data.get('amount', 0),
        )
        t.resource_max = data.get('max', 0)
        t.pollution = data.get('pollution', 0.0)
        t.water_depth = data.get('water_depth', 0.0)
        if t.tile_type == TileType.WATER:
            t.color = t._get_water_color()
        return t

    def __repr__(self):
        return (
            f"Tile({self.tx},{self.ty} "
            f"type={self.tile_type} res={self.resource_amount})"
        )
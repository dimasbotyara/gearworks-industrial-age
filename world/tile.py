"""
world/tile.py — Тайл: одна клетка сетки мира.
Хранит тип поверхности, количество ресурса, глубину воды.
"""
import math
from config import TileType, BiomeType, Colors, SOLID_ORES


# Kept for resource backgrounds: unlike ground, ore color variation is
# intentionally smooth so a deposit reads as one material with local shades.
def _hash01(x: int, y: int, seed: int = 0) -> float:
    value = (
        int(x) * 374761393
        + int(y) * 668265263
        + int(seed) * 1442695041
    ) & 0xFFFFFFFF
    value ^= value >> 13
    value = (value * 1274126177) & 0xFFFFFFFF
    value ^= value >> 16
    return (value & 0xFFFFFFFF) / 4294967295.0


def _smooth_noise(x: int, y: int, cell_size: int, seed: int = 0) -> float:
    cell_size = max(1, int(cell_size))
    gx = math.floor(x / cell_size)
    gy = math.floor(y / cell_size)
    fx = (x - gx * cell_size) / cell_size
    fy = (y - gy * cell_size) / cell_size
    fx = fx * fx * (3.0 - 2.0 * fx)
    fy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash01(gx, gy, seed)
    b = _hash01(gx + 1, gy, seed)
    c = _hash01(gx, gy + 1, seed)
    d = _hash01(gx + 1, gy + 1, seed)
    top = a + (b - a) * fx
    bottom = c + (d - c) * fx
    return top + (bottom - top) * fy


def _clamp_channel(value: float) -> int:
    return max(0, min(255, int(round(value))))


TILE_BASE_COLORS = {
    TileType.GROUND:  Colors.GROUND,
    TileType.WATER:   Colors.WATER,
    TileType.COAL:    Colors.COAL,
    TileType.IRON:    Colors.IRON_ORE,
    TileType.COPPER:  Colors.COPPER_ORE,
    TileType.STONE:   Colors.STONE_ORE,
    TileType.OIL:     Colors.OIL,
    TileType.TREE:    Colors.GROUND,
}


class Tile:
    __slots__ = (
        'tx', 'ty', 'tile_type', 'resource_amount', 'resource_max',
        'building', 'pollution', '_color', 'is_water',
        'water_timer', '_base_color', '_polluted', 'water_depth',
        'biome', 'biome_blend', 'biomass',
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
        # Плавная сила зелёной зоны нужна и для цвета перехода:
        # 0 — обычная земля, 1 — центр зелёного биома.
        self.biome = BiomeType.NORMAL
        self.biome_blend = 0.0
        # 0..1 living parasite biomass.  It is intentionally separate from
        # the base tile type so depleted ore, natural biomes and recovered
        # land always restore their original palette correctly.
        self.biomass = 0.0

        self.is_water = (tile_type == TileType.WATER)
        self._base_color = TILE_BASE_COLORS.get(tile_type, Colors.GROUND)
        # Цвет считается лениво: при генерации мира создаётся больше
        # миллиона тайлов, и почти все они до первого показа остаются
        # нетронутыми. Цвет материализуется при первом чтении (рендер
        # чанка, сохранение цвета после осушения и т.п.).
        self._color = None

    @classmethod
    def build_grid(cls, base_tx: int, base_ty: int, size: int) -> list:
        """Быстро собрать квадрат тайлов ``size`` x ``size``.

        Мир состоит из миллиона тайлов, и почти вся их масса — обычная земля
        с одинаковыми значениями по умолчанию. Здесь те же самые поля
        выставляются напрямую, без вызова ``__init__`` на каждый тайл:
        создание сетки чанка ускоряется примерно на треть. Значения по
        умолчанию обязаны совпадать с ``__init__`` — за этим следит
        ``tests/test_tile_defaults.py``.
        """
        new = cls.__new__
        ground = TileType.GROUND
        base_color = TILE_BASE_COLORS.get(ground, Colors.GROUND)
        normal_biome = BiomeType.NORMAL
        rows = []
        for ly in range(size):
            ty = base_ty + ly
            row = []
            append = row.append
            for lx in range(size):
                tile = new(cls)
                tile.tx = base_tx + lx
                tile.ty = ty
                tile.tile_type = ground
                tile.resource_amount = 0
                tile.resource_max = 0
                tile.building = None
                tile.pollution = 0.0
                tile.water_timer = 0.0
                tile._polluted = False
                tile.water_depth = 0.0
                tile.biome = normal_biome
                tile.biome_blend = 0.0
                tile.biomass = 0.0
                tile.is_water = False
                tile._base_color = base_color
                tile._color = None
                append(tile)
            rows.append(row)
        return rows

    @property
    def color(self):
        """Цвет тайла; считается при первом обращении и кэшируется."""
        value = self._color
        if value is None:
            value = self._pick_color()
            self._color = value
        return value

    @color.setter
    def color(self, value):
        self._color = value

    def _get_water_color(self):
        """Вода — читаемый градиент глубины: бирюзовое мелководье ->
        синяя середина -> тёмно-синяя глубина."""
        d = max(0.0, min(1.0, self.water_depth))

        shallow = (52, 118, 138)
        mid = (36, 88, 122)
        deep = (22, 52, 92)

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

    def _apply_biomass_tint(self, color):
        """Blend living pink biomass over land without changing its type."""
        strength = max(0.0, min(1.0, getattr(self, 'biomass', 0.0)))
        if strength <= 0.0 or self.tile_type == TileType.WATER:
            return color
        # Keep some original detail visible at full coverage; this reads as
        # fibrous ground rather than a flat UI overlay.
        target = Colors.BIOMASS_GROUND
        blend = 0.28 + strength * 0.54
        return tuple(_clamp_channel(
            color[index] * (1.0 - blend) + target[index] * blend
        ) for index in range(3))

    def set_biomass(self, amount: float) -> bool:
        """Set biomass strength and refresh the cached terrain colour."""
        if self.tile_type == TileType.WATER:
            amount = 0.0
        value = max(0.0, min(1.0, float(amount)))
        if abs(value - self.biomass) < 0.001:
            return False
        self.biomass = value
        self.color = self._pick_color()
        return True

    def _pick_color(self):
        base = self._base_color

        if self.tile_type == TileType.GROUND:
            # Сохраняем старую «пиксельную» фактуру земли: мелкий хеш,
            # пятна среднего размера и крупные вариации. Биом меняет только
            # палитру поверх этой фактуры, а не сглаживает сам грунт.
            tx = self.tx
            ty = self.ty
            h = ((tx * 374761393 + ty * 668265263)
                 ^ 0x5DEECE66D) & 0xFFFFFFFF
            r1 = (h & 0xFF) / 255.0
            r2 = ((h >> 8) & 0xFF) / 255.0
            r3 = ((h >> 16) & 0xFF) / 255.0

            h2 = (((tx // 5) * 797003437 + (ty // 5) * 912364861)
                  ^ 0xABCDEF01) & 0xFFFFFFFF
            r4 = (h2 & 0xFF) / 255.0

            h3 = (((tx // 17) * 1299709 + (ty // 13) * 1500450271)
                  ^ 0x13375EED) & 0xFFFFFFFF
            r5 = (h3 & 0xFF) / 255.0

            offset = int(
                (r1 - 0.5) * 8 + (r2 - 0.5) * 4
                + (r4 - 0.5) * 12 + (r5 - 0.5) * 8
            )
            hue = int((r5 - 0.5) * 6 + (r3 - 0.5) * 3)
            # Те же зажимы, что max(0, min(255, ...)), но без вызовов
            # builtins: цвет земли считается для каждого тайла миллион раз.
            red = base[0] + offset + hue
            green_channel = base[1] + offset
            blue = base[2] + offset - hue
            if red < 0:
                red = 0
            elif red > 255:
                red = 255
            if green_channel < 0:
                green_channel = 0
            elif green_channel > 255:
                green_channel = 255
            if blue < 0:
                blue = 0
            elif blue > 255:
                blue = 255
            normal = (red, green_channel, blue)

            # Переход биома остаётся плавным, но только по оттенку.
            blend = self.biome_blend
            if blend <= 0.0:
                if self.biomass <= 0.0:
                    # Обычная земля без биома и биомассы: тинт не нужен,
                    # результат совпадает с вызовом _apply_biomass_tint.
                    return normal
                return self._apply_biomass_tint(normal)
            if blend > 1.0:
                blend = 1.0
            color_normal = normal
            green = (
                max(0, min(255, color_normal[0] - 8)),
                max(0, min(255, color_normal[1] + 30)),
                max(0, min(255, color_normal[2] + 8)),
            )
            return self._apply_biomass_tint(tuple(
                _clamp_channel(color_normal[index] * (1.0 - blend)
                              + green[index] * blend)
                for index in range(3)
            ))

        if self.tile_type == TileType.WATER:
            return self._get_water_color()

        # Фон жилы не однотонный: крупный и мелкий шум слегка гуляют по
        # оттенку, но остаются в палитре конкретной руды.
        broad = _smooth_noise(self.tx, self.ty, 12, self.tile_type * 31)
        fine = _smooth_noise(self.tx, self.ty, 4, self.tile_type * 47)
        offset = (broad - 0.5) * 22 + (fine - 0.5) * 10
        return self._apply_biomass_tint((
            _clamp_channel(base[0] + offset),
            _clamp_channel(base[1] + offset * 0.92),
            _clamp_channel(base[2] + offset * 0.82),
        ))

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
        return (self.tile_type in SOLID_ORES
                or self.tile_type == TileType.OIL)

    def is_passable(self) -> bool:
        return not self.is_water and self.building is None

    def is_passable_for_biter(self) -> bool:
        return not self.is_water

    def update(self, dt: float):
        """Лёгкое покачивание цвета воды.

        ВАЖНО: чанк рисуется из кэшированной поверхности и перестраивается
        только по mark_dirty(), поэтому дёргать tile.color каждый кадр
        бессмысленно (и дорого). Анимация воды делается оверлеем бликов
        в WorldRenderer; здесь только таймер и загрязнение.
        """
        if self.tile_type == TileType.WATER:
            self.water_timer += dt
            self._polluted = self.pollution > 200
            if self._polluted:
                p_factor = min(1.0, self.pollution / 500)
                base = self._get_water_color()
                self.color = (
                    max(0, min(255, int(base[0] + p_factor * 20))),
                    max(0, min(255, int(base[1] + p_factor * 10))),
                    max(0, min(255, int(base[2] - p_factor * 40))),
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
            'biome': self.biome,
            'biome_blend': round(self.biome_blend, 3),
            'biomass': round(self.biomass, 3),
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
        t.biome = data.get('biome', BiomeType.NORMAL)
        t.biome_blend = data.get('biome_blend', 0.0)
        t.biomass = max(0.0, min(1.0, data.get('biomass', 0.0)))
        if t.tile_type == TileType.WATER:
            t.color = t._get_water_color()
        else:
            t.color = t._pick_color()
        return t

    def __repr__(self):
        return (
            f"Tile({self.tx},{self.ty} "
            f"type={self.tile_type} res={self.resource_amount})"
        )
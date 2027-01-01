"""
world/chunk.py — Чанк: блок из CHUNK_SIZE x CHUNK_SIZE тайлов.
Основная единица загрузки/выгрузки и обработки мира.
"""
import math
import random
from collections import OrderedDict
import pygame
from config import (
    CHUNK_SIZE, TILE_SIZE, CHUNK_PIXEL_SIZE, TileType, Colors, SOLID_ORES,
    POLLUTION_DIFFUSION_RATE, POLLUTION_DECAY_RATE
)
from world.tile import TILE_BASE_COLORS, Tile
from utils import clamp


def _pollution_key(pollution: float) -> int:
    """Квантованный уровень загрязнения тайла для кэша поверхности.

    -1 — тинта нет (загрязнение ниже порога). Иначе альфа тинта, округлённая
    до шага 4. Пока ключ не меняется, перерисовывать чанк незачем: диффузия
    и добыча меняют загрязнение каждые полсекунды, но видимый оттенок — нет.
    """
    if pollution <= 5.0:
        return -1
    return min(180, int(pollution * 0.3)) >> 2


# Виды деталей земли в «плане» чанка (см. _ground_detail_plan).
_DETAIL_STONE = 0
_DETAIL_CRACK = 1
_DETAIL_GRASS = 2


# Метка «загрязнение нужно пересобрать заново» (не совпадает ни с ключами,
# ни с None и заставляет _composite_pollution выполнить работу).
_POLLUTION_STALE = object()


class Chunk:
    """
    Чанк мира. Содержит CHUNK_SIZE*CHUNK_SIZE тайлов.
    Имеет кэшированную поверхность для быстрой отрисовки.
    """

    def __init__(self, cx: int, cy: int):
        self.cx = cx
        self.cy = cy
        self.world_x = cx * CHUNK_PIXEL_SIZE
        self.world_y = cy * CHUNK_PIXEL_SIZE

        # Пакетная сборка сетки: миллион тайлов создаётся заметно быстрее,
        # чем через вызов Tile(...) на каждую клетку.
        self.tiles = Tile.build_grid(cx * CHUNK_SIZE, cy * CHUNK_SIZE,
                                     CHUNK_SIZE)

        self._surface = None
        self._dirty = True
        # Базовая поверхность (рельеф, детали, руда, сетка) без загрязнения.
        # Строится только при реальном изменении тайлов; тинт загрязнения
        # накладывается поверх неё отдельным дешёвым проходом, иначе каждая
        # смена оттенка загрязнения перерисовывала все 256 тайлов чанка
        # (дороже всего — фактура руды) и игра просаживалась до 25 кадров.
        self._base_surface = None
        self._base_dirty = True
        self._base_show_grid = None
        self._base_low_quality = None
        # Маска тинта загрязнения: один пиксель на тайл (16x16). Растягивается
        # до размера чанка при сборке — это 1 КБ вместо мегабайтной копии.
        self._tint_mask = None
        # Ключи загрязнения, с которыми собрана поверхность (None — тинта нет).
        self._pollution_snapshot = None
        self._tint_enabled = False
        # План деталей земли на каждый тайл: считается лениво и один раз.
        self._detail_plans = [None] * (CHUNK_SIZE * CHUNK_SIZE)
        # Кэш масштабированных поверхностей: {(w, h): Surface}.
        # Без него каждый кадр все видимые чанки заново масштабировались
        # (pygame.transform.scale 512x512), что и давало лаги на макс. зуме.
        self._scaled_cache = OrderedDict()

        self.total_pollution = 0.0
        self.biter_nest = None
        self.buildings = []
        self.trees = []
        self.is_active = False

        self._pollution_timer = 0.0
        self._pollution_interval = 0.5

    def render_cache_bytes(self) -> int:
        """Actual pixel memory, counting aliased clean/base surfaces once."""
        surfaces = (self._surface, self._base_surface, self._tint_mask,
                    *self._scaled_cache.values())
        seen = set()
        total = 0
        for surface in surfaces:
            if surface is not None and id(surface) not in seen:
                seen.add(id(surface))
                total += surface.get_pitch() * surface.get_height()
        return total

    def release_render_cache(self):
        """Drop only reproducible graphics, never tile or simulation state."""
        self._surface = None
        self._base_surface = None
        self._tint_mask = None
        self._scaled_cache.clear()
        self._detail_plans = [None] * (CHUNK_SIZE * CHUNK_SIZE)
        self._pollution_snapshot = _POLLUTION_STALE
        self._dirty = True
        self._base_dirty = True

    def get_tile(self, lx: int, ly: int) -> Tile:
        return self.tiles[ly][lx]

    def get_tile_world(self, tx: int, ty: int) -> Tile:
        lx = tx - self.cx * CHUNK_SIZE
        ly = ty - self.cy * CHUNK_SIZE
        if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
            return self.tiles[ly][lx]
        return None

    def set_tile_type(self, lx: int, ly: int, tile_type: int,
                      resource_amount: int = 0):
        tile = self.tiles[ly][lx]
        tile.tile_type = tile_type
        tile.resource_amount = resource_amount
        tile.resource_max = resource_amount
        tile.is_water = (tile_type == TileType.WATER)
        tile._base_color = TILE_BASE_COLORS.get(tile_type, Colors.GROUND)
        tile.color = tile._pick_color()
        self.mark_dirty()

    def mark_dirty(self):
        """Полная перестройка: изменились тайлы, а не только загрязнение."""
        self._dirty = True
        self._base_dirty = True

    def needs_base_rebuild(self, show_grid: bool, low_quality: bool) -> bool:
        """Нужно ли перерисовывать дорогой слой рельефа."""
        return (self._base_surface is None or self._base_dirty or
                self._base_show_grid != show_grid or
                self._base_low_quality != low_quality)

    def _pollution_keys(self) -> list:
        return [_pollution_key(tile.pollution)
                for row in self.tiles for tile in row]

    def _pollution_tint_keys(self):
        """Ключи видимого тинта или None, если тинта в чанке нет."""
        keys = self._pollution_keys()
        for key in keys:
            if key >= 0:
                return keys
        return None

    def _refresh_pollution_dirty(self):
        """Пометить чанк грязным, только если видимый тинт загрязнения сменился.

        Такая пометка требует лишь дешёвой пересборки тинта поверх готового
        рельефа, а не перерисовки всех тайлов чанка.
        """
        if self._dirty or self._base_dirty or not self._tint_enabled:
            return
        if self._pollution_tint_keys() != self._pollution_snapshot:
            self._dirty = True

    def update(self, dt: float, neighbor_chunks: dict = None):
        self._pollution_timer += dt
        if self._pollution_timer >= self._pollution_interval:
            self._pollution_timer = 0.0
            self._update_pollution(neighbor_chunks)

    def _update_pollution(self, neighbor_chunks: dict = None):
        if self.total_pollution < 0.01:
            return

        total = 0.0
        size = CHUNK_SIZE
        delta = [[0.0] * size for _ in range(size)]
        touched_neighbors = []

        for ly in range(size):
            for lx in range(size):
                tile = self.tiles[ly][lx]
                p = tile.pollution
                if p < 0.01:
                    continue

                diff = p * POLLUTION_DIFFUSION_RATE

                if ly > 0:
                    delta[ly - 1][lx] += diff
                    delta[ly][lx] -= diff
                elif neighbor_chunks and (self.cx, self.cy - 1) in neighbor_chunks:
                    nc = neighbor_chunks[(self.cx, self.cy - 1)]
                    nc.tiles[size - 1][lx].pollution += diff
                    nc.total_pollution += diff
                    touched_neighbors.append(nc)
                    delta[ly][lx] -= diff

                if ly < size - 1:
                    delta[ly + 1][lx] += diff
                    delta[ly][lx] -= diff
                elif neighbor_chunks and (self.cx, self.cy + 1) in neighbor_chunks:
                    nc = neighbor_chunks[(self.cx, self.cy + 1)]
                    nc.tiles[0][lx].pollution += diff
                    nc.total_pollution += diff
                    touched_neighbors.append(nc)
                    delta[ly][lx] -= diff

                if lx > 0:
                    delta[ly][lx - 1] += diff
                    delta[ly][lx] -= diff
                elif neighbor_chunks and (self.cx - 1, self.cy) in neighbor_chunks:
                    nc = neighbor_chunks[(self.cx - 1, self.cy)]
                    nc.tiles[ly][size - 1].pollution += diff
                    nc.total_pollution += diff
                    touched_neighbors.append(nc)
                    delta[ly][lx] -= diff

                if lx < size - 1:
                    delta[ly][lx + 1] += diff
                    delta[ly][lx] -= diff
                elif neighbor_chunks and (self.cx + 1, self.cy) in neighbor_chunks:
                    nc = neighbor_chunks[(self.cx + 1, self.cy)]
                    nc.tiles[ly][0].pollution += diff
                    nc.total_pollution += diff
                    touched_neighbors.append(nc)
                    delta[ly][lx] -= diff

                decay = p * POLLUTION_DECAY_RATE
                delta[ly][lx] -= decay

        total = 0.0
        for ly in range(size):
            for lx in range(size):
                tile = self.tiles[ly][lx]
                tile.pollution = max(0.0, tile.pollution + delta[ly][lx])
                total += tile.pollution

        self.total_pollution = total
        self._refresh_pollution_dirty()
        for nc in touched_neighbors:
            nc._refresh_pollution_dirty()

    def add_pollution(self, lx: int, ly: int, amount: float):
        if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
            self.tiles[ly][lx].pollution += amount
            self.total_pollution += amount
            self._refresh_pollution_dirty()

    def add_building(self, building):
        if building not in self.buildings:
            self.buildings.append(building)

    def remove_building(self, building):
        if building in self.buildings:
            self.buildings.remove(building)

    def add_tree(self, tree):
        if tree not in self.trees:
            self.trees.append(tree)

    def remove_tree(self, tree):
        if tree in self.trees:
            self.trees.remove(tree)

    def render(self, surface: pygame.Surface, camera,
               show_grid: bool = True,
               show_pollution: bool = True,
               low_quality: bool = False,
               grid=None,
               allow_rebuild: bool = True):
        sx, sy = camera.world_to_screen(self.world_x, self.world_y)

        # ✅ Вычисляем правый нижний угол по координатам СЛЕДУЮЩЕГО чанка,
        # чтобы не было щелей из-за округления
        next_x, next_y = camera.world_to_screen(
            self.world_x + CHUNK_PIXEL_SIZE,
            self.world_y + CHUNK_PIXEL_SIZE
        )
        draw_w = int(next_x) - int(sx)
        draw_h = int(next_y) - int(sy)

        # Минимум 1 пиксель
        draw_w = max(draw_w, 1)
        draw_h = max(draw_h, 1)

        chunk_rect = pygame.Rect(int(sx), int(sy), draw_w, draw_h)
        if not surface.get_rect().colliderect(chunk_rect):
            return

        if self._dirty or self._surface is None:
            if allow_rebuild:
                self._rebuild_surface(show_grid, show_pollution,
                                      low_quality, grid)
                self._dirty = False
            elif self._surface is None:
                # Бюджет перестроек на кадр исчерпан: рисуем заглушку,
                # чанк достроится в следующих кадрах (без зависания).
                pygame.draw.rect(surface, Colors.GROUND, chunk_rect)
                return
            # Иначе рисуем старую поверхность (устаревшую на 1 кадр)

        if draw_w != CHUNK_PIXEL_SIZE or draw_h != CHUNK_PIXEL_SIZE:
            scaled = self._get_scaled(draw_w, draw_h)
            surface.blit(scaled, (int(sx), int(sy)))
        else:
            surface.blit(self._surface, (int(sx), int(sy)))

    def _get_scaled(self, draw_w: int, draw_h: int) -> pygame.Surface:
        """Масштабированная поверхность чанка из кэша (по размеру).

        Зум меняется дискретно, поэтому разных размеров мало, и повторное
        масштабирование каждый кадр не нужно.
        """
        key = (draw_w, draw_h)
        cached = self._scaled_cache.get(key)
        if cached is None:
            cached = pygame.transform.scale(self._surface, key)
            if len(self._scaled_cache) >= 4:
                self._scaled_cache.popitem(last=False)
            self._scaled_cache[key] = cached
        else:
            self._scaled_cache.move_to_end(key)
        return cached

    def _rebuild_surface(self, show_grid: bool, show_pollution: bool,
                         low_quality: bool, grid=None):
        """Собрать готовую поверхность чанка из рельефа и слоя загрязнения."""
        if self.needs_base_rebuild(show_grid, low_quality):
            self._rebuild_base(show_grid, low_quality, grid)
        self._composite_pollution(show_pollution)

    def _composite_pollution(self, show_pollution: bool):
        """Наложить тинт загрязнения на готовый рельеф.

        Раньше тинт входил в цвет каждого тайла, поэтому смена оттенка
        загрязнения требовала полной перерисовки чанка (фактура руды, вода,
        трава). Теперь рельеф переиспользуется, а поверх него рисуются только
        реально загрязнённые клетки — визуально тот же оттенок, но в десятки
        раз дешевле.
        """
        self._tint_enabled = bool(show_pollution)
        keys = self._pollution_tint_keys() if show_pollution else None
        if keys == self._pollution_snapshot and self._surface is not None:
            return
        self._pollution_snapshot = keys
        self._scaled_cache.clear()

        if keys is None:
            # Чистый чанк рисуется базовой поверхностью без копирования.
            self._surface = self._base_surface
            return

        mask = self._tint_mask
        if mask is None:
            mask = pygame.Surface((CHUNK_SIZE, CHUNK_SIZE), pygame.SRCALPHA)
            self._tint_mask = mask
        mask.fill((0, 0, 0, 0))
        for ly in range(CHUNK_SIZE):
            for lx in range(CHUNK_SIZE):
                tile = self.tiles[ly][lx]
                if tile.pollution <= 5.0:
                    continue
                alpha = _pollution_key(tile.pollution) << 2
                if alpha <= 0:
                    continue
                # Цвет основы тот же, что у рельефа: у руды это её мягкий
                # вариативный оттенок, у остальных тайлов — базовый цвет.
                if tile.tile_type in SOLID_ORES:
                    color = self._ore_surface_color(tile)
                else:
                    color = tile.color
                # Тот же оттенок, что раньше подмешивался в цвет тайла:
                # итоговый пиксель = основа*(1 - t) + оттенок*t.
                tint = (min(255, color[0] + 40),
                        max(0, color[1] - 20),
                        max(0, color[2] - 30),
                        alpha)
                mask.fill(tint, (lx, ly, 1, 1))
        # Ближайшее соседнее масштабирование: каждый тайл остаётся ровным
        # квадратом 32x32, как и при прямой заливке.
        scaled = pygame.transform.scale(
            mask, (CHUNK_PIXEL_SIZE, CHUNK_PIXEL_SIZE))
        surface = self._base_surface.copy()
        surface.blit(scaled, (0, 0))
        self._surface = surface

    def _rebuild_base(self, show_grid: bool, low_quality: bool, grid=None):
        """Перерисовать слой рельефа: цвета тайлов, детали, руда, вода, сетка."""
        self._base_show_grid = show_grid
        self._base_low_quality = low_quality
        self._base_dirty = False
        self._pollution_snapshot = _POLLUTION_STALE
        self._scaled_cache.clear()
        previous = self._surface
        self._surface = pygame.Surface(
            (CHUNK_PIXEL_SIZE, CHUNK_PIXEL_SIZE), pygame.SRCALPHA
        )

        for ly in range(CHUNK_SIZE):
            for lx in range(CHUNK_SIZE):
                tile = self.tiles[ly][lx]
                px = lx * TILE_SIZE
                py = ly * TILE_SIZE

                color = tile.color
                is_ore = tile.tile_type in SOLID_ORES
                is_oil = tile.tile_type == TileType.OIL
                is_water = tile.tile_type == TileType.WATER

                # У руды нет единого «плоского» цвета: Tile уже хранит
                # детерминированный мягкий шум, а этот небольшой сдвиг
                # убирает повторяющиеся квадраты даже внутри одной жилы.
                if is_ore:
                    color = self._ore_surface_color(tile)

                tile_rect = pygame.Rect(px, py, TILE_SIZE, TILE_SIZE)
                if is_ore:
                    # Заполняем чуть за край клетки: у рудной жилы нет
                    # белой/тёмной шахматной сетки и резких квадратов.
                    ore_rect = pygame.Rect(
                        max(0, px - 1), max(0, py - 1),
                        min(CHUNK_PIXEL_SIZE - max(0, px - 1), TILE_SIZE + 2),
                        min(CHUNK_PIXEL_SIZE - max(0, py - 1), TILE_SIZE + 2),
                    )
                    pygame.draw.rect(self._surface, color, ore_rect)
                    if not low_quality:
                        # Сохраняем живой фон руды и возвращаем прежние
                        # кристаллы, кусочки, прожилки и патину.
                        self._draw_tile_details(lx, ly, tile, px, py)
                    self._draw_ore_edges(lx, ly, tile, px, py, grid)
                else:
                    pygame.draw.rect(self._surface, color, tile_rect)

                if is_water:
                    self._draw_seamless_borders(lx, ly, tile, px, py, grid)
                    if not low_quality:
                        self._draw_tile_details(lx, ly, tile, px, py)
                elif is_oil:
                    if not low_quality:
                        self._draw_tile_details(lx, ly, tile, px, py)
                elif not is_ore and not low_quality:
                    # Детали земли
                    self._draw_ground_details(lx, ly, tile, px, py)

                # Живая биомасса остаётся частью поверхности, а не отдельным
                # кругом поверх мира: каждая захваченная клетка получает
                # тонкие волокна и поры в своём кэшированном чанке.
                if getattr(tile, 'biomass', 0.0) > 0.01 and not is_water:
                    self._draw_biomass_details(lx, ly, tile, px, py)

                # Сетка остаётся опциональной только для обычной земли.
                # У руд, воды и нефти нет клеточных рамок.
                if (show_grid and not is_ore and not is_water
                        and not is_oil):
                    pygame.draw.rect(
                        self._surface, Colors.GRID_LINE, tile_rect, 1
                    )

        self._base_surface = self._surface
        self._surface = previous

    def _neighbor_tile(self, lx: int, ly: int, dx: int, dy: int, grid=None):
        """Сосед тайла с учётом границ чанка."""
        nx = lx + dx
        ny = ly + dy
        if 0 <= nx < CHUNK_SIZE and 0 <= ny < CHUNK_SIZE:
            return self.tiles[ny][nx]
        if grid is None:
            return None
        abs_tx = self.cx * CHUNK_SIZE + lx + dx
        abs_ty = self.cy * CHUNK_SIZE + ly + dy
        return grid.get_tile(abs_tx, abs_ty)

    def _draw_ore_edges(self, lx: int, ly: int, tile, px: int, py: int,
                        grid=None):
        """Мягко растворить край жилы в соседнем грунте.

        Это не рамка: четыре полуплавных оттенка уходят внутрь руды,
        поэтому на стыке коричневого грунта и угля/железа нет чёрной
        клеточной границы, но форма месторождения всё ещё читается.
        """
        ts = TILE_SIZE
        ore_color = self._ore_surface_color(tile)
        fade = 3
        edges = (
            (0, -1, (px + 1, py), (px + ts - 2, py), 0, 1),
            (0, 1, (px + 1, py + ts - 1), (px + ts - 2, py + ts - 1), 0, -1),
            (-1, 0, (px, py + 1), (px, py + ts - 2), 1, 0),
            (1, 0, (px + ts - 1, py + 1), (px + ts - 1, py + ts - 2), -1, 0),
        )
        for dx, dy, start, end, inside_x, inside_y in edges:
            neighbor = self._neighbor_tile(lx, ly, dx, dy, grid)
            if neighbor is not None and neighbor.tile_type in SOLID_ORES:
                continue
            target = getattr(neighbor, 'color', Colors.GROUND)
            for distance in range(1, fade + 1):
                mix = distance / (fade + 1.0)
                edge_color = tuple(
                    int(ore_color[index] * (1.0 - mix)
                        + target[index] * mix)
                    for index in range(3)
                )
                offset_x = inside_x * distance
                offset_y = inside_y * distance
                pygame.draw.line(
                    self._surface, edge_color,
                    (start[0] + offset_x, start[1] + offset_y),
                    (end[0] + offset_x, end[1] + offset_y),
                    1,
                )

    def _ore_surface_color(self, tile):
        """Случайный, но воспроизводимый фон руды без ореола/текстуры."""
        seed = (
            tile.tx * 1103515245
            + tile.ty * 12345
            + tile.tile_type * 2654435761
        ) & 0xFFFFFFFF
        seed ^= seed >> 13
        variation = ((seed & 0xFF) / 255.0 - 0.5) * 18.0
        # Небольшой цветовой сдвиг делает пятно живым, не превращая
        # железо в медь, а уголь — в землю.
        hue_shift = (((seed >> 8) & 0xFF) / 255.0 - 0.5) * 6.0
        return (
            max(0, min(255, int(tile.color[0] + variation + hue_shift))),
            max(0, min(255, int(tile.color[1] + variation))),
            max(0, min(255, int(tile.color[2] + variation - hue_shift))),
        )

    def _draw_biomass_details(self, lx: int, ly: int, tile, px: int, py: int):
        """Deterministic fibrous details for an infected terrain cell."""
        import random
        strength = max(0.0, min(1.0, getattr(tile, 'biomass', 0.0)))
        rng = random.Random(
            (tile.tx * 73856093 ^ tile.ty * 19349663 ^ 0xB10A55) & 0xFFFFFFFF
        )
        surf = self._surface
        ts = TILE_SIZE
        vein_color = Colors.BIOMASS_VEIN
        dark = tuple(max(0, int(channel * 0.62)) for channel in Colors.BIOMASS_GROUND)
        count = 1 + int(strength * 3)
        for _ in range(count):
            sx = px + rng.randint(4, ts - 5)
            sy = py + rng.randint(4, ts - 5)
            ex = max(px + 2, min(px + ts - 3, sx + rng.randint(-8, 8)))
            ey = max(py + 2, min(py + ts - 3, sy + rng.randint(-8, 8)))
            pygame.draw.line(surf, dark, (sx, sy), (ex, ey), 2)
            pygame.draw.line(surf, vein_color, (sx, sy), (ex, ey), 1)
            if rng.random() < 0.65:
                pygame.draw.circle(surf, vein_color, (sx, sy), 1)
        if strength > 0.55 and rng.random() < 0.55:
            cx = px + rng.randint(7, ts - 8)
            cy = py + rng.randint(7, ts - 8)
            pygame.draw.circle(surf, dark, (cx, cy), 3)
            pygame.draw.circle(surf, Colors.COLONY_FLESH_LIGHT, (cx - 1, cy - 1), 1)

    def _ground_detail_plan(self, lx: int, ly: int):
        """Детерминированный «план» деталей земли без рисования.

        Поток Random остаётся ровно тем же, что и раньше (те же seed и порядок
        вызовов), поэтому рисунок не меняется ни на пиксель. Считаем план
        один раз на тайл: каждый кадр чанк может перестраиваться (загрязнение,
        постройка), и повторный запуск Mersenne Twister на 256 тайлов стоил
        дороже всей остальной отрисовки чанка.
        """
        ts = TILE_SIZE
        rng = random.Random(lx * 37 + ly * 91 + self.cx * 7 + self.cy * 13)
        plan = []

        # Камушки (редкие маленькие точки)
        if rng.random() < 0.15:
            plan.append((_DETAIL_STONE,
                         rng.randint(4, ts - 5), rng.randint(4, ts - 5),
                         rng.randint(-8, 8), rng.randint(1, 2)))

        # Трещинки (очень редкие)
        if rng.random() < 0.08:
            sx = rng.randint(6, ts - 7)
            sy = rng.randint(6, ts - 7)
            plan.append((_DETAIL_CRACK, sx, sy,
                         rng.randint(-6, 6), rng.randint(-6, 6)))

        # Пучки травы (зеленоватые точки) — первый стебелёк и второй рядом
        if rng.random() < 0.12:
            plan.append((_DETAIL_GRASS,
                         rng.randint(3, ts - 4), rng.randint(3, ts - 4),
                         rng.randint(-2, 2), rng.randint(-2, 2)))

        return tuple(plan)

    def _draw_ground_details(self, lx: int, ly: int, tile, px: int, py: int):
        """Детали земли — камушки, трещинки, трава."""
        ts = TILE_SIZE
        surf = self._surface
        index = ly * CHUNK_SIZE + lx
        plans = self._detail_plans
        plan = plans[index]
        if plan is None:
            plan = self._ground_detail_plan(lx, ly)
            plans[index] = plan

        color = tile.color
        for op in plan:
            kind = op[0]
            if kind == _DETAIL_STONE:
                _, sx, sy, shade, radius = op
                pygame.draw.circle(
                    surf,
                    (max(0, min(255, color[0] + shade + 15)),
                     max(0, min(255, color[1] + shade + 12)),
                     max(0, min(255, color[2] + shade + 10))),
                    (px + sx, py + sy), radius)
            elif kind == _DETAIL_CRACK:
                _, sx, sy, dx, dy = op
                pygame.draw.line(
                    surf,
                    (max(0, color[0] - 12), max(0, color[1] - 12),
                     max(0, color[2] - 10)),
                    (px + sx, py + sy), (px + sx + dx, py + sy + dy), 1)
            else:
                _, gx, gy, dx, dy = op
                grass_color = (
                    max(0, min(255, color[0] - 5)),
                    max(0, min(255, color[1] + 15)),
                    max(0, min(255, color[2] - 10)),
                )
                pygame.draw.circle(surf, grass_color, (px + gx, py + gy), 1)
                pygame.draw.circle(surf, grass_color,
                                   (px + gx + dx, py + gy + dy), 1)

        # Зелёный биом — настоящая трава, а не просто другой фон.
        # Положение каждой травинки детерминировано координатами тайла,
        # поэтому при движении камеры рисунок не перескакивает.
        green_strength = getattr(tile, 'biome_blend', 0.0)
        if green_strength > 0.18:
            blade_count = 2 + int(green_strength * 6)
            grass_rng = random.Random(
                (self.cx * 92821 + self.cy * 68917 + lx * 31337 + ly * 7919)
                & 0xFFFFFFFF
            )
            for _ in range(blade_count):
                bx = px + grass_rng.randint(3, ts - 4)
                by = py + grass_rng.randint(5, ts - 3)
                height = grass_rng.randint(3, 6)
                lean = grass_rng.choice((-2, -1, 1, 2))
                blade_color = (
                    48 + int(green_strength * 18),
                    112 + int(green_strength * 54),
                    42 + int(green_strength * 20),
                )
                pygame.draw.line(
                    surf, blade_color, (bx, by),
                    (bx + lean, by - height), 1
                )

    def _draw_seamless_borders(self, lx: int, ly: int, tile: 'Tile',
                               px: int, py: int, grid=None):
        """
        Границы ресурсного/водного тайла только там, где сосед другого
        типа (включая соседние чанки). Для воды — песчаный берег с пеной,
        для руд — мягкий переход к земле.
        """
        my_type = tile.tile_type
        ts = TILE_SIZE
        abs_tx = self.cx * CHUNK_SIZE + lx
        abs_ty = self.cy * CHUNK_SIZE + ly
        surf = self._surface

        neighbors = [
            (0, -1, px, py, px + ts, py),          # верх
            (0, 1, px, py + ts, px + ts, py + ts),  # низ
            (-1, 0, px, py, px, py + ts),           # лево
            (1, 0, px + ts, py, px + ts, py + ts),  # право
        ]

        for dx, dy, x1, y1, x2, y2 in neighbors:
            neighbor_type = None
            nx = lx + dx
            ny = ly + dy
            if 0 <= nx < CHUNK_SIZE and 0 <= ny < CHUNK_SIZE:
                neighbor_type = self.tiles[ny][nx].tile_type
            elif grid is not None:
                neighbor_tile = grid.get_tile(abs_tx + dx, abs_ty + dy)
                if neighbor_tile is None:
                    continue
                neighbor_type = neighbor_tile.tile_type
            else:
                continue

            if neighbor_type == my_type:
                continue

            if my_type == TileType.WATER:
                # Песчаный берег: светлая полоска + пена точечками
                shore = (150, 132, 95)
                pygame.draw.line(surf, shore, (x1, y1), (x2, y2), 2)
                # Пена: короткие светлые штрихи со стороны воды
                import random as _random
                rng = _random.Random(abs_tx * 13 + abs_ty * 29 + dx * 7 + dy * 11)
                steps = 4
                for s in range(steps):
                    t = (s + 0.5) / steps
                    fx = int(x1 + (x2 - x1) * t)
                    fy = int(y1 + (y2 - y1) * t)
                    # Сдвиг внутрь воды (от берега)
                    ix = fx - dx * 2
                    iy = fy - dy * 2
                    foam = (210, 225, 230)
                    pygame.draw.circle(surf, foam, (ix, iy), 1)
                    if rng.random() < 0.5:
                        pygame.draw.circle(surf, foam, (ix - dx, iy - dy), 1)
            else:
                # Руда: мягкий переход к земле (2px, приглушённый)
                edge_color = (
                    (tile.color[0] + Colors.GROUND[0]) // 2,
                    (tile.color[1] + Colors.GROUND[1]) // 2,
                    (tile.color[2] + Colors.GROUND[2]) // 2,
                )
                pygame.draw.line(surf, edge_color, (x1, y1), (x2, y2), 2)

    def _draw_tile_details(self, lx: int, ly: int, tile: 'Tile',
                           px: int, py: int):
        """Детали ресурсных тайлов и воды: фактура, блики, прожилки.

        Всё детерминировано по координатам (Random с seed), поэтому
        текстура не «мигает» между перестройками чанка. Количество
        кристаллов/прожилок зависит от остатка ресурса.
        """
        import random
        ts = TILE_SIZE
        half = ts // 2
        surf = self._surface
        frac = tile.get_resource_fraction() if tile.is_resource() else 1.0

        if tile.tile_type == TileType.COAL:
            rng = random.Random(lx * 31 + ly * 97 + self.cx * 7 + self.cy * 13)
            # Тёмная скала сохраняет оттенок конкретного участка жилы.
            coal_bg = tuple(max(0, min(255, int(channel * 0.78)))
                            for channel in tile.color)
            pygame.draw.rect(surf, coal_bg,
                             (px + 2, py + 2, ts - 4, ts - 4))
            n = max(1, round(4 * frac))
            for _ in range(n):
                bx = px + rng.randint(4, ts - 5)
                by = py + rng.randint(4, ts - 5)
                size = rng.randint(2, 4)
                # Гранёный кристалл: ромб + блик на верхней грани
                points = [(bx, by - size), (bx + size, by),
                          (bx, by + size), (bx - size, by)]
                pygame.draw.polygon(surf, (18, 18, 24), points)
                top = [(bx, by - size), (bx + size, by), (bx, by)]
                pygame.draw.polygon(surf, Colors.COAL_SHINE, top)
                pygame.draw.polygon(surf, (60, 60, 75), points, 1)
                pygame.draw.circle(surf, (120, 125, 145), (bx, by - size + 1), 1)

        elif tile.tile_type == TileType.IRON:
            rng = random.Random(lx * 41 + ly * 83 + self.cx * 11 + self.cy * 17)
            # Серо-коричневая скала с сохранением цветовой вариации руды.
            iron_bg = tuple(max(0, min(255, int(channel * 0.72)))
                            for channel in tile.color)
            pygame.draw.rect(surf, iron_bg,
                             (px + 2, py + 2, ts - 4, ts - 4))
            n = max(1, round(3 * frac))
            for _ in range(n):
                sx = px + rng.randint(3, ts - 4)
                sy = py + rng.randint(3, ts - 4)
                for _seg in range(rng.randint(2, 4)):
                    ex = max(px + 1, min(px + ts - 2, sx + rng.randint(-5, 5)))
                    ey = max(py + 1, min(py + ts - 2, sy + rng.randint(-5, 5)))
                    pygame.draw.line(surf, (120, 78, 48), (sx, sy), (ex, ey), 2)
                    pygame.draw.line(surf, Colors.IRON_SHINE, (sx, sy), (ex, ey), 1)
                    sx, sy = ex, ey
            for _ in range(max(1, round(2 * frac))):
                bx = px + rng.randint(4, ts - 5)
                by = py + rng.randint(4, ts - 5)
                pygame.draw.circle(surf, (205, 200, 195), (bx, by), 1)
                pygame.draw.circle(surf, (150, 145, 140), (bx + 1, by + 1), 1)

        elif tile.tile_type == TileType.COPPER:
            rng = random.Random(lx * 53 + ly * 71 + self.cx * 19 + self.cy * 23)
            copper_bg = tuple(max(0, min(255, int(channel * 0.72)))
                              for channel in tile.color)
            pygame.draw.rect(surf, copper_bg,
                             (px + 2, py + 2, ts - 4, ts - 4))
            n = max(1, round(3 * frac))
            for _ in range(n):
                sx = px + rng.randint(3, ts - 4)
                sy = py + rng.randint(3, ts - 4)
                for _seg in range(rng.randint(3, 5)):
                    ex = max(px + 1, min(px + ts - 2, sx + rng.randint(-6, 6)))
                    ey = max(py + 1, min(py + ts - 2, sy + rng.randint(-6, 6)))
                    pygame.draw.line(surf, (150, 88, 42), (sx, sy), (ex, ey), 2)
                    pygame.draw.line(surf, Colors.COPPER_SHINE, (sx, sy), (ex, ey), 1)
                    sx, sy = ex, ey
            # Зелёная патина (окисление меди)
            if rng.random() < 0.45:
                gx = px + rng.randint(4, ts - 5)
                gy = py + rng.randint(4, ts - 5)
                pygame.draw.circle(surf, (95, 165, 105), (gx, gy), 2)
                pygame.draw.circle(surf, (130, 195, 140), (gx, gy), 1)

        elif tile.tile_type == TileType.STONE:
            rng = random.Random(lx * 61 + ly * 79 + self.cx * 13 + self.cy * 37)
            stone_bg = tuple(max(0, min(255, int(channel * 0.70)))
                             for channel in tile.color)
            pygame.draw.rect(surf, stone_bg,
                             (px + 2, py + 2, ts - 4, ts - 4))
            # Мелкая щебёнка под крупными валунами
            for _ in range(5):
                gx = px + rng.randint(3, ts - 4)
                gy = py + rng.randint(3, ts - 4)
                pygame.draw.circle(surf, (128, 118, 92), (gx, gy), 1)
            for _ in range(max(1, round(4 * frac))):
                size = rng.randint(4, 6)
                bx = px + rng.randint(size + 1, ts - size - 2)
                by = py + rng.randint(size + 1, ts - size - 2)
                turn = rng.uniform(0.0, math.tau)
                boulder = [
                    (round(bx + math.cos(turn + math.tau * i / 7)
                           * size * rng.uniform(0.75, 1.0)),
                     round(by + math.sin(turn + math.tau * i / 7)
                           * size * rng.uniform(0.75, 1.0)))
                    for i in range(7)
                ]
                shade = rng.randint(-10, 10)
                body = tuple(channel + shade for channel in (168, 157, 126))
                pygame.draw.polygon(surf, (62, 55, 42),
                                    [(x + 1, y + 2) for x, y in boulder])
                pygame.draw.polygon(surf, body, boulder)
                pygame.draw.polygon(surf, (98, 89, 68), boulder, 1)
                # Освещённая грань сверху слева
                pygame.draw.line(surf, Colors.STONE_SHINE,
                                 (bx - size // 2, by - size // 3),
                                 (bx, by - size // 2), 2)

        elif tile.tile_type == TileType.OIL:
            rng = random.Random(lx * 67 + ly * 59 + self.cx * 29 + self.cy * 31)
            cx, cy = px + half, py + half
            # Глянцевая лужа с радужным отблеском
            for _ in range(3):
                ox = cx + rng.randint(-7, 7)
                oy = cy + rng.randint(-7, 7)
                r = rng.randint(4, 7)
                rainbow = rng.choice([
                    Colors.OIL_SHINE, (95, 45, 115), (70, 55, 105),
                    (45, 70, 110),
                ])
                oil_surf = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
                pygame.draw.circle(oil_surf, (*rainbow, 130), (r, r), r)
                surf.blit(oil_surf, (ox - r, oy - r))
            for _ in range(3):
                bx = cx + rng.randint(-10, 10)
                by = cy + rng.randint(-10, 10)
                pygame.draw.circle(surf, (150, 110, 190), (bx, by), 1)

        elif tile.tile_type == TileType.WATER:
            rng = random.Random(lx * 47 + ly * 73 + self.cx * 3 + self.cy * 11)
            depth = getattr(tile, 'water_depth', 0.5)
            base = tile.color
            # Глубина: тёмная виньетка в центре глубокой воды
            if depth > 0.55:
                dark = pygame.Surface((ts, ts), pygame.SRCALPHA)
                dark.fill((0, 5, 18, int(30 + depth * 50)))
                surf.blit(dark, (px, py))
            # Светлые блики-каустики (статичные, анимация — оверлеем)
            n = 2 if depth < 0.7 else 1
            for _ in range(n):
                bx = px + rng.randint(4, ts - 5)
                by = py + rng.randint(4, ts - 5)
                caustic = (min(255, base[0] + 28), min(255, base[1] + 32),
                           min(255, base[2] + 30))
                pygame.draw.ellipse(surf, caustic, (bx - 3, by - 1, 6, 3))
            # Рябь на мелководье: короткие дуги
            if depth < 0.45:
                ripple = (min(255, base[0] + 35), min(255, base[1] + 38),
                          min(255, base[2] + 35))
                for _ in range(rng.randint(1, 2)):
                    rx = px + rng.randint(3, ts - 8)
                    ry = py + rng.randint(3, ts - 6)
                    pygame.draw.arc(surf, ripple, (rx, ry, 9, 5), 0, 3.14, 1)

        # Индикатор истощения ресурса
        if tile.is_resource() and tile.resource_max > 0:
            if frac < 0.3:
                warn_color = (180, 40, 40)
                s = 4
                pygame.draw.polygon(surf, warn_color, [
                    (px + ts - s, py),
                    (px + ts, py),
                    (px + ts, py + s),
                ])


    def to_dict(self) -> dict:
        changed_tiles = []
        for ly in range(CHUNK_SIZE):
            for lx in range(CHUNK_SIZE):
                tile = self.tiles[ly][lx]
                if (tile.tile_type != TileType.GROUND or
                        tile.pollution > 0.1 or
                        tile.resource_amount > 0 or
                        getattr(tile, 'biome_blend', 0.0) > 0.05 or
                        getattr(tile, 'biomass', 0.0) > 0.001):
                    changed_tiles.append(tile.to_dict())
        return {
            'cx': self.cx,
            'cy': self.cy,
            'tiles': changed_tiles,
        }

    @classmethod
    def from_dict(cls, data: dict, cx=None, cy=None) -> 'Chunk':
        if not isinstance(data, dict):
            data = {}
        from utils import safe_int
        chunk = cls(safe_int(data.get('cx', cx), 0),
                    safe_int(data.get('cy', cy), 0))
        tiles = data.get('tiles', [])
        for td in tiles if isinstance(tiles, list) else []:
            if not isinstance(td, dict):
                continue
            try:
                tile = Tile.from_dict(td)
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            lx = tile.tx - chunk.cx * CHUNK_SIZE
            ly = tile.ty - chunk.cy * CHUNK_SIZE
            if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                chunk.tiles[ly][lx] = tile
        chunk.total_pollution = sum(
            tile.pollution for row in chunk.tiles for tile in row
        )
        chunk.mark_dirty()
        return chunk

    def __repr__(self):
        return f"Chunk({self.cx},{self.cy})"
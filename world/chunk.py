"""
world/chunk.py — Чанк: блок из CHUNK_SIZE x CHUNK_SIZE тайлов.
Основная единица загрузки/выгрузки и обработки мира.
"""
import pygame
from config import (
    CHUNK_SIZE, TILE_SIZE, CHUNK_PIXEL_SIZE, TileType, Colors,
    POLLUTION_DIFFUSION_RATE, POLLUTION_DECAY_RATE
)
from world.tile import Tile
from utils import clamp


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

        self.tiles = [
            [Tile(cx * CHUNK_SIZE + x, cy * CHUNK_SIZE + y)
             for x in range(CHUNK_SIZE)]
            for y in range(CHUNK_SIZE)
        ]

        self._surface = None
        self._dirty = True

        self.total_pollution = 0.0
        self.biter_nest = None
        self.buildings = []
        self.trees = []
        self.is_active = False

        self._pollution_timer = 0.0
        self._pollution_interval = 0.5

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
        from world.tile import TILE_BASE_COLORS
        tile._base_color = TILE_BASE_COLORS.get(tile_type, Colors.GROUND)
        tile.color = tile._pick_color()
        self.mark_dirty()

    def mark_dirty(self):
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
                    nc.mark_dirty()
                    delta[ly][lx] -= diff

                if ly < size - 1:
                    delta[ly + 1][lx] += diff
                    delta[ly][lx] -= diff
                elif neighbor_chunks and (self.cx, self.cy + 1) in neighbor_chunks:
                    nc = neighbor_chunks[(self.cx, self.cy + 1)]
                    nc.tiles[0][lx].pollution += diff
                    nc.total_pollution += diff
                    nc.mark_dirty()
                    delta[ly][lx] -= diff

                if lx > 0:
                    delta[ly][lx - 1] += diff
                    delta[ly][lx] -= diff
                elif neighbor_chunks and (self.cx - 1, self.cy) in neighbor_chunks:
                    nc = neighbor_chunks[(self.cx - 1, self.cy)]
                    nc.tiles[ly][size - 1].pollution += diff
                    nc.total_pollution += diff
                    nc.mark_dirty()
                    delta[ly][lx] -= diff

                if lx < size - 1:
                    delta[ly][lx + 1] += diff
                    delta[ly][lx] -= diff
                elif neighbor_chunks and (self.cx + 1, self.cy) in neighbor_chunks:
                    nc = neighbor_chunks[(self.cx + 1, self.cy)]
                    nc.tiles[ly][0].pollution += diff
                    nc.total_pollution += diff
                    nc.mark_dirty()
                    delta[ly][lx] -= diff

                decay = p * POLLUTION_DECAY_RATE
                delta[ly][lx] -= decay

        total = 0.0
        for ly in range(size):
            for lx in range(size):
                tile = self.tiles[ly][lx]
                tile.pollution = max(0.0, tile.pollution + delta[ly][lx])
                total += tile.pollution
                if delta[ly][lx] != 0:
                    self._dirty = True

        self.total_pollution = total

    def add_pollution(self, lx: int, ly: int, amount: float):
        if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
            self.tiles[ly][lx].pollution += amount
            self.total_pollution += amount
            self._dirty = True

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
               grid=None):
        sx, sy = camera.world_to_screen(self.world_x, self.world_y)
        scaled_size = int(CHUNK_PIXEL_SIZE * camera.zoom)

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
            self._rebuild_surface(show_grid, show_pollution, low_quality, grid)
            self._dirty = False

        if draw_w != CHUNK_PIXEL_SIZE or draw_h != CHUNK_PIXEL_SIZE:
            scaled = pygame.transform.scale(
                self._surface, (draw_w, draw_h)
            )
            surface.blit(scaled, (int(sx), int(sy)))
        else:
            surface.blit(self._surface, (int(sx), int(sy)))

    def _rebuild_surface(self, show_grid: bool, show_pollution: bool,
                         low_quality: bool, grid=None):
        """Перестроить кэшированную поверхность чанка."""
        self._surface = pygame.Surface(
            (CHUNK_PIXEL_SIZE, CHUNK_PIXEL_SIZE), pygame.SRCALPHA
        )

        for ly in range(CHUNK_SIZE):
            for lx in range(CHUNK_SIZE):
                tile = self.tiles[ly][lx]
                px = lx * TILE_SIZE
                py = ly * TILE_SIZE

                color = tile.color

                # Загрязнение
                if show_pollution and tile.pollution > 5.0:
                    alpha = min(180, int(tile.pollution * 0.3))
                    t = alpha / 255.0
                    color = (
                        int(color[0] * (1 - t) + min(255, color[0] + 40) * t),
                        int(color[1] * (1 - t) + max(0, color[1] - 20) * t),
                        int(color[2] * (1 - t) + max(0, color[2] - 30) * t),
                    )

                tile_rect = pygame.Rect(px, py, TILE_SIZE, TILE_SIZE)
                pygame.draw.rect(self._surface, color, tile_rect)

                is_resource = tile.tile_type in (
                    TileType.COAL, TileType.IRON, TileType.COPPER, TileType.OIL
                )
                is_water = tile.tile_type == TileType.WATER

                if is_resource or is_water:
                    self._draw_seamless_borders(lx, ly, tile, px, py, grid)
                    if not low_quality:
                        self._draw_tile_details(lx, ly, tile, px, py)
                else:
                    # Детали земли
                    if not low_quality:
                        self._draw_ground_details(lx, ly, tile, px, py)
                    if show_grid:
                        pygame.draw.rect(
                            self._surface, Colors.GRID_LINE, tile_rect, 1
                        )

    def _draw_ground_details(self, lx: int, ly: int, tile, px: int, py: int):
        """Детали земли — камушки, трещинки, трава."""
        import random
        ts = TILE_SIZE
        surf = self._surface

        rng = random.Random(lx * 37 + ly * 91 + self.cx * 7 + self.cy * 13)

        # Камушки (редкие маленькие точки)
        if rng.random() < 0.15:
            sx = px + rng.randint(4, ts - 5)
            sy = py + rng.randint(4, ts - 5)
            stone_shade = rng.randint(-8, 8)
            stone_color = (
                max(0, min(255, tile.color[0] + stone_shade + 15)),
                max(0, min(255, tile.color[1] + stone_shade + 12)),
                max(0, min(255, tile.color[2] + stone_shade + 10)),
            )
            pygame.draw.circle(surf, stone_color, (sx, sy), rng.randint(1, 2))

        # Трещинки (очень редкие)
        if rng.random() < 0.08:
            sx = px + rng.randint(6, ts - 7)
            sy = py + rng.randint(6, ts - 7)
            ex = sx + rng.randint(-6, 6)
            ey = sy + rng.randint(-6, 6)
            crack_color = (
                max(0, tile.color[0] - 12),
                max(0, tile.color[1] - 12),
                max(0, tile.color[2] - 10),
            )
            pygame.draw.line(surf, crack_color, (sx, sy), (ex, ey), 1)

        # Пучки травы (зеленоватые точки)
        if rng.random() < 0.12:
            gx = px + rng.randint(3, ts - 4)
            gy = py + rng.randint(3, ts - 4)
            grass_color = (
                max(0, min(255, tile.color[0] - 5)),
                max(0, min(255, tile.color[1] + 15)),
                max(0, min(255, tile.color[2] - 10)),
            )
            pygame.draw.circle(surf, grass_color, (gx, gy), 1)
            # Второй стебелёк рядом
            pygame.draw.circle(surf, grass_color,
                              (gx + rng.randint(-2, 2), gy + rng.randint(-2, 2)), 1)

    def _draw_seamless_borders(self, lx: int, ly: int, tile,
                               px: int, py: int, grid=None):
        """Плавные границы — мягкий переход вместо резких линий."""
        my_type = tile.tile_type
        ts = TILE_SIZE
        abs_tx = self.cx * CHUNK_SIZE + lx
        abs_ty = self.cy * CHUNK_SIZE + ly
        surf = self._surface

        neighbors = [
            (0, -1, px, py, px + ts, py),  # верх
            (0, 1, px, py + ts, px + ts, py + ts),  # низ
            (-1, 0, px, py, px, py + ts),  # лево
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
                # Мягкий берег — градиентный переход
                # Полоска земляного цвета (1px) + полупрозрачный переход (3px внутрь)
                shore_color = (55, 48, 38)

                # Тонкая линия берега
                pygame.draw.line(surf, shore_color, (x1, y1), (x2, y2), 1)

                # Полупрозрачный градиент внутрь воды (мягкий переход)
                fade_depth = 4
                for i in range(1, fade_depth + 1):
                    alpha = max(0, 50 - i * 12)
                    if alpha <= 0:
                        break

                    fade_surf = pygame.Surface((ts, ts), pygame.SRCALPHA)

                    if dx == 0 and dy == -1:  # сосед сверху → берег сверху
                        pygame.draw.line(fade_surf, (*shore_color, alpha),
                                         (0, i), (ts, i), 1)
                    elif dx == 0 and dy == 1:  # берег снизу
                        pygame.draw.line(fade_surf, (*shore_color, alpha),
                                         (0, ts - 1 - i), (ts, ts - 1 - i), 1)
                    elif dx == -1:  # берег слева
                        pygame.draw.line(fade_surf, (*shore_color, alpha),
                                         (i, 0), (i, ts), 1)
                    elif dx == 1:  # берег справа
                        pygame.draw.line(fade_surf, (*shore_color, alpha),
                                         (ts - 1 - i, 0), (ts - 1 - i, ts), 1)

                    surf.blit(fade_surf, (px, py))

            else:
                # Ресурсы — тонкая плавная граница
                edge_color = (
                    (tile.color[0] * 2 + Colors.GROUND[0]) // 3,
                    (tile.color[1] * 2 + Colors.GROUND[1]) // 3,
                    (tile.color[2] * 2 + Colors.GROUND[2]) // 3,
                )
                pygame.draw.line(surf, edge_color, (x1, y1), (x2, y2), 1)

    def _draw_tile_details(self, lx: int, ly: int, tile,
                           px: int, py: int, grid=None):
        """Улучшенные детали ресурсных тайлов."""
        import random
        import math
        ts = TILE_SIZE
        half = ts // 2
        surf = self._surface

        if tile.tile_type == TileType.COAL:
            rng = random.Random(lx * 31 + ly * 97 + self.cx * 7 + self.cy * 13)

            # Кристаллические грани
            for _ in range(3):
                bx = px + rng.randint(3, ts - 4)
                by = py + rng.randint(3, ts - 4)
                size = rng.randint(2, 4)
                # Маленький ромб
                points = [
                    (bx, by - size),
                    (bx + size, by),
                    (bx, by + size),
                    (bx - size, by),
                ]
                pygame.draw.polygon(surf, Colors.COAL_SHINE, points)
                pygame.draw.polygon(surf, (35, 35, 45), points, 1)

            # Блики
            for _ in range(2):
                bx = px + rng.randint(5, ts - 6)
                by = py + rng.randint(5, ts - 6)
                pygame.draw.circle(surf, (55, 55, 70), (bx, by), 1)

        elif tile.tile_type == TileType.IRON:
            rng = random.Random(lx * 41 + ly * 83 + self.cx * 11 + self.cy * 17)

            # Прожилки — извилистые линии
            for _ in range(3):
                sx = px + rng.randint(2, ts - 3)
                sy = py + rng.randint(2, ts - 3)
                for seg in range(rng.randint(2, 4)):
                    ex = sx + rng.randint(-4, 4)
                    ey = sy + rng.randint(-4, 4)
                    ex = max(px + 1, min(px + ts - 2, ex))
                    ey = max(py + 1, min(py + ts - 2, ey))
                    pygame.draw.line(surf, Colors.IRON_SHINE,
                                    (sx, sy), (ex, ey), 1)
                    sx, sy = ex, ey

            # Металлические блики
            for _ in range(2):
                bx = px + rng.randint(4, ts - 5)
                by = py + rng.randint(4, ts - 5)
                pygame.draw.circle(surf, (190, 185, 180), (bx, by),
                                  rng.randint(1, 2))

        elif tile.tile_type == TileType.COPPER:
            rng = random.Random(lx * 53 + ly * 71 + self.cx * 19 + self.cy * 23)

            # Медные прожилки — толще и ярче
            for _ in range(2):
                sx = px + rng.randint(2, ts - 3)
                sy = py + rng.randint(2, ts - 3)
                for seg in range(rng.randint(3, 5)):
                    ex = sx + rng.randint(-5, 5)
                    ey = sy + rng.randint(-5, 5)
                    ex = max(px + 1, min(px + ts - 2, ex))
                    ey = max(py + 1, min(py + ts - 2, ey))
                    width = rng.choice([1, 1, 2])
                    pygame.draw.line(surf, Colors.COPPER_SHINE,
                                    (sx, sy), (ex, ey), width)
                    sx, sy = ex, ey

            # Зеленоватая патина (окисление)
            if rng.random() < 0.3:
                gx = px + rng.randint(4, ts - 5)
                gy = py + rng.randint(4, ts - 5)
                pygame.draw.circle(surf, (100, 170, 110), (gx, gy), 2)

        elif tile.tile_type == TileType.OIL:
            rng = random.Random(lx * 67 + ly * 59 + self.cx * 29 + self.cy * 31)
            cx, cy = px + half, py + half

            # Маслянистая лужа (несколько переливающихся кругов)
            for _ in range(2):
                ox = cx + rng.randint(-6, 6)
                oy = cy + rng.randint(-6, 6)
                r = rng.randint(3, 6)
                # Радужный отблеск
                rainbow = rng.choice([
                    Colors.OIL_SHINE,
                    (90, 40, 110),
                    (70, 50, 100),
                ])
                oil_surf = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
                pygame.draw.circle(oil_surf, (*rainbow, 120), (r, r), r)
                surf.blit(oil_surf, (ox - r, oy - r))

            # Пузырьки
            for _ in range(3):
                bx = cx + rng.randint(-10, 10)
                by = cy + rng.randint(-10, 10)
                pygame.draw.circle(surf, Colors.OIL_SHINE, (bx, by), 1)

        elif tile.tile_type == TileType.WATER:
            rng = random.Random(lx * 47 + ly * 73 + self.cx * 3 + self.cy * 11)
            depth = getattr(tile, 'water_depth', 0.5)

            # Рябь на мелководье
            if depth < 0.4:
                cx, cy = px + half, py + half
                ripple_color = (
                    min(255, tile.color[0] + 25),
                    min(255, tile.color[1] + 20),
                    min(255, tile.color[2] + 15),
                )
                # Несколько дуг
                for _ in range(rng.randint(1, 3)):
                    rx = px + rng.randint(4, ts - 5)
                    ry = py + rng.randint(4, ts - 5)
                    rw = rng.randint(6, 14)
                    rh = rng.randint(3, 6)
                    pygame.draw.arc(surf, ripple_color,
                                   (rx, ry, rw, rh), 0, 3.14, 1)

            # Глубокие блики (каустика) — только на средней глубине
            elif depth < 0.7:
                for _ in range(rng.randint(1, 2)):
                    bx = px + rng.randint(3, ts - 4)
                    by = py + rng.randint(3, ts - 4)
                    caustic_color = (
                        min(255, tile.color[0] + 15),
                        min(255, tile.color[1] + 20),
                        min(255, tile.color[2] + 25),
                    )
                    pygame.draw.circle(surf, caustic_color, (bx, by), 2)

            # Тёмное дно на глубине
            if depth > 0.8:
                dark_surf = pygame.Surface((ts, ts), pygame.SRCALPHA)
                dark_surf.fill((0, 0, 10, 30))
                surf.blit(dark_surf, (px, py))

        # Индикатор истощения ресурса
        if tile.is_resource() and tile.resource_max > 0:
            frac = tile.get_resource_fraction()
            if frac < 0.3:
                warn_color = (180, 40, 40)
                s = 4
                pygame.draw.polygon(surf, warn_color, [
                    (px + ts - s, py),
                    (px + ts, py),
                    (px + ts, py + s),
                ])

    def _draw_seamless_borders(self, lx: int, ly: int, tile: 'Tile',
                               px: int, py: int, grid=None):
        """
        Рисуем границу ресурсного/водного тайла только там,
        где сосед другого типа, включая соседние чанки.
        """
        my_type = tile.tile_type
        ts = TILE_SIZE

        abs_tx = self.cx * CHUNK_SIZE + lx
        abs_ty = self.cy * CHUNK_SIZE + ly

        neighbors = [
            (0, -1, px, py, px + ts, py),  # верх
            (0, 1, px, py + ts, px + ts, py + ts),  # низ
            (-1, 0, px, py, px, py + ts),  # лево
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

            if neighbor_type != my_type:
                edge_color = (
                    (tile.color[0] + Colors.GROUND[0]) // 2,
                    (tile.color[1] + Colors.GROUND[1]) // 2,
                    (tile.color[2] + Colors.GROUND[2]) // 2,
                )
                pygame.draw.line(
                    self._surface, edge_color, (x1, y1), (x2, y2), 2
                )

    def _draw_tile_details(self, lx: int, ly: int, tile: 'Tile',
                           px: int, py: int):
        """Детали ресурсных тайлов (блики, прожилки)."""
        ts = TILE_SIZE
        half = ts // 2
        surf = self._surface

        if tile.tile_type == TileType.COAL:
            import random
            rng = random.Random(lx * 31 + ly * 97 + self.cx * 7 + self.cy * 13)
            for _ in range(2):
                bx = px + rng.randint(4, ts - 5)
                by = py + rng.randint(4, ts - 5)
                pygame.draw.circle(surf, Colors.COAL_SHINE, (bx, by),
                                   rng.randint(1, 2))

        elif tile.tile_type == TileType.IRON:
            import random
            rng = random.Random(lx * 41 + ly * 83 + self.cx * 11 + self.cy * 17)
            cx, cy = px + half, py + half
            # Прожилки — небольшие линии
            for _ in range(2):
                sx = px + rng.randint(3, ts - 4)
                sy = py + rng.randint(3, ts - 4)
                ex = sx + rng.randint(-5, 5)
                ey = sy + rng.randint(-5, 5)
                pygame.draw.line(surf, Colors.IRON_SHINE,
                                 (sx, sy), (ex, ey), 1)

        elif tile.tile_type == TileType.COPPER:
            import random
            rng = random.Random(lx * 53 + ly * 71 + self.cx * 19 + self.cy * 23)
            for _ in range(2):
                sx = px + rng.randint(3, ts - 4)
                sy = py + rng.randint(3, ts - 4)
                ex = sx + rng.randint(-6, 6)
                ey = sy + rng.randint(-6, 6)
                pygame.draw.line(surf, Colors.COPPER_SHINE,
                                 (sx, sy), (ex, ey), 1)

        elif tile.tile_type == TileType.OIL:
            cx, cy = px + half, py + half
            import random
            rng = random.Random(lx * 67 + ly * 59 + self.cx * 29 + self.cy * 31)
            r = rng.randint(3, 5)
            pygame.draw.circle(surf, Colors.OIL_SHINE, (cx, cy), r)
            # Маленькие пузырьки
            for _ in range(2):
                bx = cx + rng.randint(-8, 8)
                by = cy + rng.randint(-8, 8)
                pygame.draw.circle(surf, Colors.OIL_SHINE, (bx, by), 1)

        elif tile.tile_type == TileType.WATER:
            cx, cy = px + half, py + half
            pygame.draw.arc(surf, Colors.WATER_LIGHT,
                            (cx - 6, cy - 3, 12, 6), 0, 3.14, 1)

        # Индикатор истощения
        if tile.is_resource() and tile.resource_max > 0:
            frac = tile.get_resource_fraction()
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
                        tile.resource_amount > 0):
                    changed_tiles.append(tile.to_dict())
        return {
            'cx': self.cx,
            'cy': self.cy,
            'tiles': changed_tiles,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'Chunk':
        chunk = cls(data['cx'], data['cy'])
        for td in data.get('tiles', []):
            tile = Tile.from_dict(td)
            lx = tile.tx - chunk.cx * CHUNK_SIZE
            ly = tile.ty - chunk.cy * CHUNK_SIZE
            if 0 <= lx < CHUNK_SIZE and 0 <= ly < CHUNK_SIZE:
                chunk.tiles[ly][lx] = tile
        chunk.mark_dirty()
        return chunk

    def __repr__(self):
        return f"Chunk({self.cx},{self.cy})"
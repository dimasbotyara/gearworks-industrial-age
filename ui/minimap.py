"""
ui/minimap.py — Мини-карта в углу экрана.
"""
import math
import pygame
from config import (
    Colors, TILE_SIZE, CHUNK_SIZE, WORLD_SIZE_CHUNKS,
    WORLD_SIZE_TILES, TileType
)


class Minimap:
    """Мини-карта мира."""

    def __init__(self, game, size=150):
        self.game = game
        self.size = size
        self.surface = pygame.Surface((size, size))
        self._dirty = True
        self._rebuild_timer = 0.0
        self._rebuild_interval = 2.0
        self.visible = True

    def update(self, dt):
        self._rebuild_timer += dt
        if self._rebuild_timer >= self._rebuild_interval:
            self._rebuild_timer = 0.0
            self._dirty = True

    def render(self, surface: pygame.Surface):
        if not self.visible:
            return

        if self._dirty:
            self._rebuild()
            self._dirty = False

        sw, sh = surface.get_size()
        x = sw - self.size - 10
        y = sh - self.size - 60

        # Фон
        pygame.draw.rect(surface, Colors.MINIMAP_BG,
                         (x - 2, y - 2, self.size + 4, self.size + 4))

        # Мини-карта
        surface.blit(self.surface, (x, y))

        # Позиция игрока
        if self.game.player:
            px = self.game.player.x / (WORLD_SIZE_TILES * TILE_SIZE) * self.size
            py = self.game.player.y / (WORLD_SIZE_TILES * TILE_SIZE) * self.size
            pygame.draw.circle(surface, Colors.MINIMAP_PLAYER,
                               (int(x + px), int(y + py)), 3)

            # Видимая область
            cam = self.game.camera
            vr = cam.get_visible_rect()
            vx = vr.x / (WORLD_SIZE_TILES * TILE_SIZE) * self.size
            vy = vr.y / (WORLD_SIZE_TILES * TILE_SIZE) * self.size
            vw = vr.w / (WORLD_SIZE_TILES * TILE_SIZE) * self.size
            vh = vr.h / (WORLD_SIZE_TILES * TILE_SIZE) * self.size
            pygame.draw.rect(surface, (200, 200, 200),
                             (int(x + vx), int(y + vy),
                              max(2, int(vw)), max(2, int(vh))), 1)

        # Рамка
        pygame.draw.rect(surface, Colors.UI_BORDER,
                         (x - 2, y - 2, self.size + 4, self.size + 4), 1)

    def _rebuild(self):
        """Перестроить мини-карту."""
        self.surface.fill(Colors.MINIMAP_BG)
        grid = self.game.grid
        if grid is None:
            return

        scale = self.size / WORLD_SIZE_TILES
        # Рисуем по чанкам (оптимизация)
        for key, chunk in grid.chunks.items():
            cx, cy = key
            # Средний цвет чанка
            has_resource = False
            has_water = False
            has_building = len(chunk.buildings) > 0

            for ly in range(0, CHUNK_SIZE, 4):
                for lx in range(0, CHUNK_SIZE, 4):
                    tile = chunk.tiles[ly][lx]
                    if tile.tile_type == TileType.WATER:
                        has_water = True
                    elif tile.tile_type in (TileType.COAL, TileType.IRON,
                                            TileType.COPPER, TileType.OIL):
                        has_resource = True

            px = int(cx * CHUNK_SIZE * scale)
            py = int(cy * CHUNK_SIZE * scale)
            ps = max(1, int(CHUNK_SIZE * scale))

            if has_water:
                color = (30, 60, 100)
            elif has_building:
                color = Colors.MINIMAP_BUILDING
            elif has_resource:
                color = (120, 100, 60)
            else:
                color = (40, 35, 28)

            pygame.draw.rect(self.surface, color, (px, py, ps, ps))

        # Реальная биомасса: миникарта красит именно захваченные клетки.
        # Это сохраняет масштаб поселения и не превращает каждую точку в
        # огромный круг радиуса целого чанка.
        for tx, ty, strength in grid.iter_biomass_tiles():
            px = int(tx * scale)
            py = int(ty * scale)
            size = max(1, int(math.ceil(scale + 0.05)))
            shade = max(0.0, min(1.0, strength))
            color = tuple(int(
                Colors.MINIMAP_BG[index] * (1.0 - shade)
                + Colors.MINIMAP_BIOMASS[index] * shade
            ) for index in range(3))
            pygame.draw.rect(self.surface, color, (px, py, size, size))

        # Ядро — только его фактические collision-тайлы. Яркие клетки легко
        # отличить от биомассы, но их форма и размер совпадают с миром.
        if self.game.biters:
            for colony in self.game.biters.colonies:
                if not colony.alive:
                    continue
                for tx, ty in colony.get_tiles():
                    px = int(tx * scale)
                    py = int(ty * scale)
                    size = max(1, int(math.ceil(scale + 0.05)))
                    pygame.draw.rect(self.surface, Colors.MINIMAP_COLONY,
                                     (px, py, size, size))

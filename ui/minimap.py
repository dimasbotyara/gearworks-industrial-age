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

    # Сколько чанков мини-карты обрабатывать за кадр. Полная перестройка
    # занимала до 30-50 мс и раз в две секунды давала заметный рывок; теперь
    # та же работа размазана по кадрам и в кадре стоит доли миллисекунды.
    CHUNKS_PER_FRAME = 512

    def __init__(self, game, size=150):
        self.game = game
        self.size = size
        self.surface = pygame.Surface((size, size))
        self.surface.fill(Colors.MINIMAP_BG)
        self._dirty = True
        self._rebuild_timer = 0.0
        self._rebuild_interval = 2.0
        self.visible = True
        # Постепенная перестройка: пока идёт сборка, показываем прошлую карту.
        self._build_surface = None
        self._build_keys = []
        self._build_index = 0
        self._build_finalized = True
        # Первая сборка идёт сразу целиком: иначе мини-карта на несколько
        # кадров осталась бы пустой после загрузки мира.
        self._built_once = False

    def update(self, dt):
        self._rebuild_timer += dt
        if self._rebuild_timer >= self._rebuild_interval:
            self._rebuild_timer = 0.0
            self._dirty = True

    def render(self, surface: pygame.Surface):
        if not self.visible:
            return

        if self._dirty:
            if not self._built_once:
                self._rebuild()
            else:
                self._start_rebuild()
            self._dirty = False
        self._advance_rebuild(self.CHUNKS_PER_FRAME)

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
        """Перестроить мини-карту целиком (синхронно)."""
        self._start_rebuild()
        self._advance_rebuild(None)
        self._built_once = True

    def _start_rebuild(self):
        """Начать постепенную перестройку мини-карты."""
        grid = self.game.grid
        if grid is None:
            return
        self._build_surface = pygame.Surface((self.size, self.size))
        self._build_surface.fill(Colors.MINIMAP_BG)
        self._build_keys = list(grid.chunks.keys())
        self._build_index = 0
        self._build_finalized = False

    def _advance_rebuild(self, limit):
        """Обработать порцию чанков; при limit=None — всё сразу."""
        if self._build_surface is None or self._build_finalized:
            return
        grid = self.game.grid
        if grid is None:
            self._build_surface = None
            self._build_finalized = True
            return

        scale = self.size / WORLD_SIZE_TILES
        keys = self._build_keys
        end = len(keys) if limit is None else min(len(keys),
                                                  self._build_index + limit)
        surface = self._build_surface
        for index in range(self._build_index, end):
            key = keys[index]
            chunk = grid.chunks.get(key)
            if chunk is None:
                continue
            cx, cy = key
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

            pygame.draw.rect(surface, color, (px, py, ps, ps))
        self._build_index = end

        if end >= len(keys):
            self._draw_overlays(surface)
            self.surface = surface
            self._build_surface = None
            self._build_finalized = True

    def _draw_overlays(self, surface):
        """Дорисовать биомассу и колонии (после чанков)."""
        grid = self.game.grid
        if grid is None:
            return
        scale = self.size / WORLD_SIZE_TILES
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
            pygame.draw.rect(surface, color, (px, py, size, size))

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
                    pygame.draw.rect(surface, Colors.MINIMAP_COLONY,
                                     (px, py, size, size))

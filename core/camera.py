"""
core/camera.py — Камера без плавности.
"""
import pygame
from config import SCREEN_WIDTH, SCREEN_HEIGHT, TILE_SIZE, WORLD_SIZE_TILES
from utils import clamp


class Camera:
    """
    2D камера с мгновенным следованием и мгновенным зумом.
    """

    def __init__(self, screen_w=SCREEN_WIDTH, screen_h=SCREEN_HEIGHT):
        self.x = 0.0
        self.y = 0.0
        self.screen_w = screen_w
        self.screen_h = screen_h

        # Зум
        self.zoom = 1.0
        self.zoom_min = 0.25
        self.zoom_max = 3.0
        self.zoom_speed = 0.1

        # Цель камеры
        self.target_x = 0.0
        self.target_y = 0.0

        # Границы мира
        self.world_width = WORLD_SIZE_TILES * TILE_SIZE
        self.world_height = WORLD_SIZE_TILES * TILE_SIZE

    def set_target(self, x, y):
        """Установить цель камеры."""
        self.target_x = x
        self.target_y = y

    def snap_to(self, x, y):
        """Мгновенно переместить камеру."""
        self.x = x
        self.y = y
        self.target_x = x
        self.target_y = y
        self._clamp_to_world()

    def update(self, dt):
        """Без плавности: камера всегда сразу в цели."""
        self.x = self.target_x
        self.y = self.target_y
        self._clamp_to_world()

    def handle_zoom(self, event):
        """Мгновенный зум без смещения камеры."""
        if event.type != pygame.MOUSEWHEEL:
            return

        if event.y > 0:
            self.zoom = min(self.zoom_max, self.zoom + self.zoom_speed)
        elif event.y < 0:
            self.zoom = max(self.zoom_min, self.zoom - self.zoom_speed)

        self._clamp_to_world()

    def _clamp_to_world(self):
        half_w = self.screen_w / (2 * self.zoom)
        half_h = self.screen_h / (2 * self.zoom)

        min_x = half_w
        max_x = self.world_width - half_w
        min_y = half_h
        max_y = self.world_height - half_h

        if min_x > max_x:
            self.x = self.world_width / 2
        else:
            self.x = clamp(self.x, min_x, max_x)

        if min_y > max_y:
            self.y = self.world_height / 2
        else:
            self.y = clamp(self.y, min_y, max_y)

    def _pixel_snap(self):
        """
        Смещение камеры, привязанное к целым пикселям.
        Все слои (тайлы, деревья, здания, юниты) используют один и тот же
        снап, поэтому объекты двигаются синхронно и не «трясутся» при
        движении (особенно по диагонали).
        """
        return round(self.x * self.zoom), round(self.y * self.zoom)

    def world_to_screen(self, wx, wy):
        """Мировые координаты -> экранные (пиксельно-стабильные)."""
        ox, oy = self._pixel_snap()
        sx = wx * self.zoom - ox + self.screen_w / 2
        sy = wy * self.zoom - oy + self.screen_h / 2
        return sx, sy

    def screen_to_world(self, sx, sy):
        """Экранные координаты -> мировые (обратное к world_to_screen)."""
        ox, oy = self._pixel_snap()
        wx = (sx - self.screen_w / 2 + ox) / self.zoom
        wy = (sy - self.screen_h / 2 + oy) / self.zoom
        return wx, wy

    def screen_to_tile(self, sx, sy):
        """Экранные координаты -> координаты тайла."""
        wx, wy = self.screen_to_world(sx, sy)
        return int(wx // TILE_SIZE), int(wy // TILE_SIZE)

    def get_visible_rect(self):
        """Получить видимую область в мировых координатах."""
        half_w = self.screen_w / (2 * self.zoom)
        half_h = self.screen_h / (2 * self.zoom)
        return pygame.Rect(
            int(self.x - half_w),
            int(self.y - half_h),
            int(self.screen_w / self.zoom),
            int(self.screen_h / self.zoom),
        )

    def get_visible_tile_range(self):
        """Получить диапазон видимых тайлов."""
        rect = self.get_visible_rect()
        margin = 2
        min_tx = max(0, rect.left // TILE_SIZE - margin)
        min_ty = max(0, rect.top // TILE_SIZE - margin)
        max_tx = min(WORLD_SIZE_TILES, rect.right // TILE_SIZE + margin + 1)
        max_ty = min(WORLD_SIZE_TILES, rect.bottom // TILE_SIZE + margin + 1)
        return min_tx, min_ty, max_tx, max_ty

    def get_visible_chunk_range(self):
        """Получить диапазон видимых чанков."""
        from config import CHUNK_SIZE
        min_tx, min_ty, max_tx, max_ty = self.get_visible_tile_range()
        min_cx = max(0, min_tx // CHUNK_SIZE)
        min_cy = max(0, min_ty // CHUNK_SIZE)
        max_cx = min(WORLD_SIZE_TILES // CHUNK_SIZE, max_tx // CHUNK_SIZE + 1)
        max_cy = min(WORLD_SIZE_TILES // CHUNK_SIZE, max_ty // CHUNK_SIZE + 1)
        return min_cx, min_cy, max_cx, max_cy

    def is_visible(self, wx, wy, margin=0):
        """Проверка: видна ли мировая точка на экране."""
        sx, sy = self.world_to_screen(wx, wy)
        return (-margin <= sx <= self.screen_w + margin and
                -margin <= sy <= self.screen_h + margin)

    def is_rect_visible(self, wx, wy, ww, wh):
        """Проверка: пересекается ли мировой прямоугольник с экраном."""
        visible = self.get_visible_rect()
        obj = pygame.Rect(wx, wy, ww, wh)
        return visible.colliderect(obj)

    def scale(self, value):
        """Масштабировать значение с учётом зума."""
        return value * self.zoom

    def on_resize(self, new_w, new_h):
        """Обработка изменения размера окна."""
        self.screen_w = new_w
        self.screen_h = new_h
        self._clamp_to_world()
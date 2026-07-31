"""
buildings/walls.py — Защитные стены 1x1.
Блокируют кусак, имеют много HP.
"""
import pygame
from config import Colors, Direction, ItemType, TILE_SIZE, WALL_HEALTH
from buildings.building_base import Building


class Wall(Building):
    """
    Стена 1x1. Прочный блок.
    Автоматически соединяется визуально с соседними стенами.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.WALL, tx, ty, rotation)
        self.max_health = WALL_HEALTH
        self.health = WALL_HEALTH

        # Соединения с соседними стенами (для визуала)
        self.connected = {
            Direction.NORTH: False,
            Direction.EAST: False,
            Direction.SOUTH: False,
            Direction.WEST: False,
        }

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        # Обновляем соединения
        if grid:
            for d in range(4):
                dx, dy = Direction.DELTA[d]
                ntx, nty = self.tx + dx, self.ty + dy
                neighbor = grid.get_building_at(ntx, nty)
                self.connected[d] = isinstance(neighbor, Wall)

    def render_building(self, surface, camera):
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)
        isx, isy = int(sx), int(sy)

        if s < 3:
            pygame.draw.rect(surface, (160, 155, 145), (isx, isy, s, s))
            return

        margin = max(1, s // 8)

        # Основной блок
        pygame.draw.rect(surface, (150, 145, 135),
                         (isx + margin, isy + margin,
                          s - margin * 2, s - margin * 2))

        # Соединения (расширяем блок к соседним стенам)
        conn_color = (140, 135, 125)
        if self.connected[Direction.NORTH]:
            pygame.draw.rect(surface, conn_color,
                             (isx + margin, isy, s - margin * 2, margin + 1))
        if self.connected[Direction.SOUTH]:
            pygame.draw.rect(surface, conn_color,
                             (isx + margin, isy + s - margin - 1,
                              s - margin * 2, margin + 1))
        if self.connected[Direction.WEST]:
            pygame.draw.rect(surface, conn_color,
                             (isx, isy + margin, margin + 1, s - margin * 2))
        if self.connected[Direction.EAST]:
            pygame.draw.rect(surface, conn_color,
                             (isx + s - margin - 1, isy + margin,
                              margin + 1, s - margin * 2))

        # Каменная текстура (крестик)
        if s > 8:
            cross_color = (165, 160, 150)
            cx = isx + s // 2
            cy = isy + s // 2
            pygame.draw.line(surface, cross_color,
                             (cx - 3, cy), (cx + 3, cy), 1)
            pygame.draw.line(surface, cross_color,
                             (cx, cy - 3), (cx, cy + 3), 1)

        # Рамка
        pygame.draw.rect(surface, (120, 115, 105),
                         (isx, isy, s, s),
                         max(1, int(camera.zoom)))

        # Трещины при низком здоровье
        if self.health < self.max_health * 0.5 and s > 6:
            crack_color = (90, 85, 75)
            pygame.draw.line(surface, crack_color,
                             (isx + 2, isy + 2),
                             (isx + s // 2, isy + s // 2), 1)
            if self.health < self.max_health * 0.25:
                pygame.draw.line(surface, crack_color,
                                 (isx + s - 3, isy + 3),
                                 (isx + s // 3, isy + s - 3), 1)
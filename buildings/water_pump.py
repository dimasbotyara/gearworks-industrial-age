"""
buildings/water_pump.py — Водяной насос 1x1. Ставится на воду, качает воду в трубы.
"""
import math
import pygame
from config import Colors, Direction, ItemType, TILE_SIZE, WATER_PUMP_OUTPUT, TileType
from buildings.building_base import Building
from buildings.pipes import Pipe, FluidType


class WaterPump(Building):
    """
    Водяной насос 1x1. Ставится на тайл воды.
    Производит воду и передаёт в трубу по направлению rotation.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.WATER_PUMP, tx, ty, rotation)
        self.max_health = 120.0
        self.health = 120.0
        # Насос работает без электричества: единственный источник энергии —
        # паровая турбина, а ей самой нужна вода. С потреблением 30 кВт
        # первую электростанцию запустить было невозможно.
        self.power_consumption = 0.0
        self.pollution_rate = 0.0      # Чистый

        self.output_rate = WATER_PUMP_OUTPUT  # Воды в секунду
        self.fluid_output = FluidType.WATER
        self._pump_timer = 0.0
        self._pump_anim = 0.0

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""

        # Проверяем, стоит ли на воде
        if grid:
            tile = grid.get_tile(self.tx, self.ty)
            if tile is None or tile.tile_type != TileType.WATER:
                self.is_working = False
                self.warning = "Нет воды"
                return

        self.is_working = True
        self._pump_anim += dt * 4
        self._pump_timer += dt

        # Каждый тик качаем воду в трубу
        if self._pump_timer >= 1.0 / self.output_rate:
            self._pump_timer = 0
            self._push_water(grid)

    def _push_water(self, grid):
        """Протолкнуть воду в соседнюю трубу."""
        if grid is None:
            return

        dx, dy = Direction.DELTA[self.rotation]
        target_tx = self.tx + dx
        target_ty = self.ty + dy
        target = grid.get_building_at(target_tx, target_ty)

        if target is None:
            return

        if isinstance(target, Pipe):
            target.add_fluid(FluidType.WATER, 5.0)
        elif hasattr(target, 'add_fluid'):
            target.add_fluid(FluidType.WATER, 5.0)
        elif hasattr(target, 'fluid_input'):
            if target.fluid_input == FluidType.WATER or target.fluid_input is None:
                target.fluid_input = FluidType.WATER

    def render_building(self, surface, camera):
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)
        isx, isy = int(sx), int(sy)

        if s < 4:
            pygame.draw.rect(surface, Colors.WATER, (isx, isy, s, s))
            return

        # Платформа на воде
        pygame.draw.rect(surface, Colors.STEEL_DARK,
                         (isx + 1, isy + 1, s - 2, s - 2))

        # Насос — круглый элемент
        cx = isx + s // 2
        cy = isy + s // 2
        pump_r = max(3, s // 3)

        # Анимация пульсации
        pulse = 1.0 + 0.1 * math.sin(self._pump_anim) if self.is_working else 1.0
        visual_r = int(pump_r * pulse)

        pygame.draw.circle(surface, Colors.WATER, (cx, cy), visual_r)
        pygame.draw.circle(surface, Colors.WATER_LIGHT, (cx, cy),
                           max(1, visual_r - 2))

        # Стрелка выхода
        dx, dy = Direction.DELTA[self.rotation]
        arrow_len = s // 3
        end_x = cx + dx * arrow_len
        end_y = cy + dy * arrow_len
        pygame.draw.line(surface, Colors.STEEL_LIGHT,
                         (cx, cy), (int(end_x), int(end_y)),
                         max(1, int(2 * camera.zoom)))

        # Рамка
        pygame.draw.rect(surface, Colors.STEEL,
                         (isx, isy, s, s),
                         max(1, int(camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        return d
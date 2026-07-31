"""
buildings/steam_turbine.py — Паровая турбина 3x3.
Потребляет пар, вырабатывает электричество.
"""
import math
import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE,
    TURBINE_STEAM_CONSUMPTION, TURBINE_POWER_OUTPUT
)
from buildings.building_base import Building
from buildings.pipes import FluidType


class SteamTurbine(Building):
    """
    Паровая турбина 3x3.
    Вход: пар (по трубам от бойлера).
    Выход: электричество (в энергосеть).
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.STEAM_TURBINE, tx, ty, rotation)
        self.max_health = 400.0
        self.health = 400.0
        self.pollution_rate = 1.0

        # Паровой буфер
        self.steam_amount = 0.0
        self.steam_capacity = 200.0
        self.steam_consumption = TURBINE_STEAM_CONSUMPTION

        # Энергия
        self.power_production = TURBINE_POWER_OUTPUT  # kW
        self.current_output = 0.0  # Фактическая выработка

        # Анимация
        self._turbine_angle = 0.0
        self._turbine_speed = 0.0

    def add_fluid(self, fluid_type: str, amount: float) -> float:
        """Принять пар."""
        if fluid_type != FluidType.STEAM:
            return 0.0
        space = self.steam_capacity - self.steam_amount
        actual = min(amount, space)
        self.steam_amount += actual
        return actual

    def can_accept_fluid(self, fluid_type: str) -> bool:
        return (fluid_type == FluidType.STEAM and
                self.steam_amount < self.steam_capacity)

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""

        if self.steam_amount <= 0:
            self.is_working = False
            self.current_output = 0.0
            self.warning = "Нет пара"
            # Замедление турбины
            self._turbine_speed *= 0.95
        else:
            self.is_working = True
            steam_used = self.steam_consumption * dt
            actual = min(steam_used, self.steam_amount)
            self.steam_amount -= actual

            # Выработка пропорциональна потреблённому пару
            efficiency = actual / steam_used if steam_used > 0 else 0
            self.current_output = self.power_production * efficiency

            # Ускорение турбины
            target_speed = 8.0 * efficiency
            self._turbine_speed += (target_speed - self._turbine_speed) * dt * 3

        self._turbine_angle += self._turbine_speed * dt
        self.work_progress = self.steam_amount / self.steam_capacity

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 8:
            pygame.draw.rect(surface, Colors.STEEL, (isx, isy, sw, sh))
            return

        # Корпус (стальной)
        pygame.draw.rect(surface, Colors.STEEL_DARK,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Турбина (вращающиеся лопасти)
        cx = isx + sw // 2
        cy = isy + sh // 2
        blade_r = max(4, min(sw, sh) // 3)

        blade_count = 8
        for i in range(blade_count):
            a = self._turbine_angle + i * (2 * math.pi / blade_count)
            bx = int(cx + math.cos(a) * blade_r)
            by = int(cy + math.sin(a) * blade_r)
            blade_color = Colors.STEEL_LIGHT if self.is_working else Colors.STEEL_DARK
            pygame.draw.line(surface, blade_color,
                             (cx, cy), (bx, by),
                             max(1, int(2 * camera.zoom)))

        # Центральный хаб
        hub_r = max(3, blade_r // 3)
        pygame.draw.circle(surface, Colors.STEEL, (cx, cy), hub_r)
        pygame.draw.circle(surface, Colors.STEEL_LIGHT, (cx, cy),
                           max(1, hub_r - 1))

        # Индикатор мощности (молния)
        if self.is_working and sw > 20:
            output_frac = self.current_output / self.power_production
            bolt_color = Colors.ELECTRICITY_SPARK if output_frac > 0.5 else Colors.YELLOW_WARN
            bs = max(2, sw // 12)
            bx = isx + sw - bs * 3 - 3
            by = isy + 3
            pygame.draw.polygon(surface, bolt_color, [
                (bx, by),
                (bx + bs * 2, by),
                (bx + bs, by + bs),
                (bx + bs * 2, by + bs),
                (bx, by + bs * 3),
                (bx + bs, by + bs * 2),
                (bx, by + bs * 2),
            ])

        # Рамка
        border_color = Colors.ELECTRICITY_SPARK if self.is_working else Colors.STEEL
        pygame.draw.rect(surface, border_color, (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

        # Полоска пара
        if sw > 12:
            bar_w = sw - 8
            bar_h = max(2, int(3 * camera.zoom))
            from utils import draw_progress_bar
            draw_progress_bar(surface, isx + 4, isy + sh - bar_h - 3,
                              bar_w, bar_h, self.work_progress,
                              Colors.STEAM)

    def to_dict(self):
        d = super().to_dict()
        d['steam'] = round(self.steam_amount, 2)
        d['output'] = round(self.current_output, 1)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.steam_amount = data.get('steam', 0.0)
        self.current_output = data.get('output', 0.0)
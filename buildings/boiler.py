"""
buildings/boiler.py — Бойлер 3x2.
Вход: вода (по трубам) + уголь (от манипулятора).
Выход: пар (по трубам к турбине).
"""
import math
import random
import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE, MAX_STACK_SIZE,
    BOILER_WATER_CONSUMPTION, BOILER_COAL_CONSUMPTION, BOILER_STEAM_OUTPUT
)
from buildings.building_base import Building
from buildings.pipes import FluidType
from renderer.primitives import get_alpha_circle


class Boiler(Building):
    """
    Бойлер 3x2. Превращает воду + уголь в пар.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.BOILER, tx, ty, rotation)
        self.max_health = 300.0
        self.health = 300.0
        self.pollution_rate = 8.0  # Много загрязнения!

        # Буферы
        self.water_amount = 0.0
        self.water_capacity = 50.0
        self.steam_amount = 0.0
        self.steam_capacity = 100.0
        self.fuel = 0.0
        self.fuel_max = MAX_STACK_SIZE
        self.fuel_buffer = []
        self.fuel_burn_rate = BOILER_COAL_CONSUMPTION

        # Потребление
        self.water_consumption = BOILER_WATER_CONSUMPTION
        self.steam_output = BOILER_STEAM_OUTPUT

        # Анимация
        self._flame_timer = 0.0
        self._steam_timer = 0.0

    def accept_input(self, item_type: str) -> bool:
        """Queue coal to be burned when the boiler has water and output room."""
        if item_type == ItemType.COAL and len(self.fuel_buffer) < self.fuel_max:
            self.fuel_buffer.append(item_type)
            return True
        return False

    def add_fluid(self, fluid_type: str, amount: float) -> float:
        """Принять воду по трубе."""
        if fluid_type != FluidType.WATER:
            return 0.0
        space = self.water_capacity - self.water_amount
        actual = min(amount, space)
        self.water_amount += actual
        return actual

    def can_accept_fluid(self, fluid_type: str) -> bool:
        return (fluid_type == FluidType.WATER and
                self.water_amount < self.water_capacity)

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        self._flame_timer += dt
        self._steam_timer += dt

        # Нужны вода и уголь (при этом уже накопленный пар продолжаем отдавать)
        if self.water_amount <= 0:
            self._push_steam(grid)
            self.is_working = False
            self.warning = "Нет воды"
            return

        if self.steam_amount >= self.steam_capacity:
            self._push_steam(grid)
            if self.steam_amount >= self.steam_capacity:
                self.is_working = False
                self.warning = "Пар заполнен"
                return

        if self.fuel <= 0 and self.fuel_buffer:
            self.fuel_buffer.pop(0)
            self.fuel = 1.0
        if self.fuel <= 0:
            self._push_steam(grid)
            self.is_working = False
            self.warning = "Нет топлива"
            return

        # Работаем! Масштабируем выпуск по реально доступным воде/топливу/месту.
        water_need = self.water_consumption * dt
        fuel_need = self.fuel_burn_rate * dt
        ratio = 1.0
        if water_need > 0:
            ratio = min(ratio, self.water_amount / water_need)
        if fuel_need > 0:
            ratio = min(ratio, self.fuel / fuel_need)
        if ratio <= 0:
            self._push_steam(grid)
            self.is_working = False
            return

        self.is_working = True

        water_used = water_need * ratio
        fuel_used = fuel_need * ratio
        steam_produced = self.steam_output * dt * ratio

        self.water_amount = max(0, self.water_amount - water_used)
        self.fuel = max(0, self.fuel - fuel_used)
        self.steam_amount = min(self.steam_capacity,
                                self.steam_amount + steam_produced)

        # Отдаём пар в трубы
        self._push_steam(grid)

    def _push_steam(self, grid):
        """Протолкнуть пар в трубу на выходе."""
        if grid is None or self.steam_amount <= 0:
            return

        dx, dy = Direction.DELTA[self.rotation]
        w, h = self.get_size()
        # Выход — передняя грань
        for offset in range(max(w, h)):
            if abs(dx) > 0:
                out_tx = self.tx + (w if dx > 0 else -1)
                out_ty = self.ty + offset
            else:
                out_tx = self.tx + offset
                out_ty = self.ty + (h if dy > 0 else -1)

            target = grid.get_building_at(out_tx, out_ty)
            if target is not None and hasattr(target, 'add_fluid'):
                if target.can_accept_fluid(FluidType.STEAM):
                    transfer = min(5.0, self.steam_amount)
                    actual = target.add_fluid(FluidType.STEAM, transfer)
                    self.steam_amount -= actual
                    if self.steam_amount <= 0:
                        break

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 8:
            pygame.draw.rect(surface, Colors.RUST_DARK, (isx, isy, sw, sh))
            return

        # Корпус котла (тёмный металл)
        pygame.draw.rect(surface, Colors.RUST_DARK,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Цилиндр котла (овал)
        cylinder_rect = (isx + 3, isy + 3, sw - 6, sh - 6)
        pygame.draw.ellipse(surface, Colors.RUST, cylinder_rect)

        # Топка (огонь внизу)
        if self.is_working:
            fire_w = max(3, sw // 3)
            fire_h = max(3, sh // 4)
            fire_x = isx + sw // 2 - fire_w // 2
            fire_y = isy + sh - fire_h - 3

            for i in range(3):
                fx = fire_x + random.randint(0, fire_w)
                fy = fire_y + random.randint(0, fire_h)
                fr = max(1, fire_w // 4)
                color = Colors.FIRE if i == 0 else Colors.FIRE_TIP
                pygame.draw.circle(surface, color, (fx, fy), fr)

            # Паровые облачка сверху
            if self._steam_timer > 0.3:
                steam_x = isx + sw // 2 + int(math.sin(self._steam_timer * 3) * 5)
                steam_y = isy - max(2, int(5 * camera.zoom))
                steam_r = max(2, int(4 * camera.zoom))
                steam_surf = get_alpha_circle(steam_r, Colors.STEAM, 120)
                surface.blit(steam_surf, (steam_x - steam_r, steam_y - steam_r))

        # Рамка
        pygame.draw.rect(surface, Colors.RUST, (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

        # Индикатор топлива
        if sw > 16:
            bar_w = sw // 3
            bar_h = max(2, int(3 * camera.zoom))
            fuel_frac = min(1.0, max(0.0, self.fuel))
            from utils import draw_progress_bar
            draw_progress_bar(surface, isx + 3, isy + 3,
                              bar_w, bar_h, fuel_frac, Colors.ORANGE_GLOW)

    def to_dict(self):
        d = super().to_dict()
        d['water'] = round(self.water_amount, 2)
        d['steam'] = round(self.steam_amount, 2)
        d['fuel'] = round(self.fuel, 2)
        d['fuel_buffer'] = self.fuel_buffer.copy()
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.water_amount = data.get('water', 0.0)
        self.steam_amount = data.get('steam', 0.0)
        self.fuel = data.get('fuel', 0.0)
        self.fuel_buffer = data.get('fuel_buffer', [])
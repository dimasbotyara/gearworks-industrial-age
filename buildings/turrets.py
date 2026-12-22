"""
buildings/turrets.py — Турели: пулемётная (2x2), лазерная (2x2), огнемётная (3x2).
"""
import math
import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE, MAX_STACK_SIZE, TURRET_RANGE,
    GUN_TURRET_POWER, LASER_TURRET_POWER
)
from buildings.building_base import Building
from buildings.pipes import FluidType
from utils import distance_sq, angle_to


# Боеприпас -> урон. PIERCING_AMMO — крафтовые бронебойные патроны;
# AMMO_AP остаётся ради старых сохранений.
GUN_TURRET_AMMO = {
    ItemType.AMMO_NORMAL: 10,
    ItemType.PIERCING_AMMO: 15,
    ItemType.AMMO_AP: 15,
}


class TurretBase(Building):
    """Базовый класс турели."""

    def __init__(self, item_type, tx, ty, rotation):
        super().__init__(item_type, tx, ty, rotation)
        self.turret_range = TURRET_RANGE * TILE_SIZE
        self.turret_angle = 0.0
        self.target = None
        self.fire_cooldown = 0.0
        self.fire_timer = 0.0
        self._scan_timer = 0.0
        self._scan_interval = 0.3

    def find_target(self, enemies: list):
        """Найти ближайшего врага в радиусе."""
        cx, cy = self.get_center_world()
        range_sq = self.turret_range ** 2
        best = None
        best_dist = float('inf')

        for enemy in enemies:
            if not getattr(enemy, 'alive', True):
                continue
            ex = getattr(enemy, 'x', 0)
            ey = getattr(enemy, 'y', 0)
            d = distance_sq(cx, cy, ex, ey)
            if d < range_sq and d < best_dist:
                best = enemy
                best_dist = d

        self.target = best

    def aim_at_target(self, dt):
        """Плавно наводить ствол на цель."""
        if self.target is None:
            return
        cx, cy = self.get_center_world()
        target_angle = angle_to(cx, cy, self.target.x, self.target.y)

        diff = target_angle - self.turret_angle
        while diff > math.pi:
            diff -= 2 * math.pi
        while diff < -math.pi:
            diff += 2 * math.pi

        turn_speed = 4.0
        turn = max(-turn_speed * dt, min(turn_speed * dt, diff))
        self.turret_angle += turn

    def _render_range_circle(self, surface, camera):
        """Показать радиус стрельбы (при наведении)."""
        cx, cy = self.get_center_world()
        sx, sy = camera.world_to_screen(cx, cy)
        sr = int(self.turret_range * camera.zoom)
        if sr > 5:
            range_surf = pygame.Surface((sr * 2, sr * 2), pygame.SRCALPHA)
            pygame.draw.circle(range_surf, (255, 50, 50, 30),
                               (sr, sr), sr)
            pygame.draw.circle(range_surf, (255, 50, 50, 80),
                               (sr, sr), sr, 1)
            surface.blit(range_surf, (int(sx) - sr, int(sy) - sr))


class GunTurret(TurretBase):
    """
    Пулемётная турель 2x2.
    Потребляет патроны из внутреннего буфера. Нужно немного электричества.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.TURRET_GUN, tx, ty, rotation)
        self.max_health = 300.0
        self.health = 300.0
        self.power_consumption = GUN_TURRET_POWER
        self.pollution_rate = 1.0

        self.fire_cooldown = 0.2
        self.damage = 10
        self.ammo_buffer = 0
        self.ammo_max = MAX_STACK_SIZE * 10
        self.ammo_type = None

        self._muzzle_flash = 0.0

    def accept_input(self, item_type: str) -> bool:
        if item_type not in GUN_TURRET_AMMO:
            return False
        if self.ammo_buffer >= self.ammo_max:
            return False
        if self.ammo_buffer and self.ammo_type != item_type:
            return False
        self.ammo_type = item_type
        self.ammo_buffer += min(10, self.ammo_max - self.ammo_buffer)
        self.damage = GUN_TURRET_AMMO[item_type]
        return True

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        if self.fire_timer > 0:
            self.fire_timer -= dt
        if self._muzzle_flash > 0:
            self._muzzle_flash -= dt

        if self.power_satisfaction < 0.1:
            self.is_working = False
            self.warning = "Нет электричества"
            return

        if self.ammo_buffer <= 0:
            self.is_working = False
            self.warning = "Нет патронов"
            return

        # Сканирование
        self._scan_timer += dt
        if self._scan_timer >= self._scan_interval:
            self._scan_timer = 0.0
            # Враги передаются извне через find_target

        if self.target and not getattr(self.target, 'alive', False):
            self.target = None

        if self.target:
            self.aim_at_target(dt)
        # Без цели турель простаивает и не загрязняет.
        self.is_working = self.target is not None

    def try_fire(self) -> dict:
        """Попытка выстрела. Возвращает данные пули или None."""
        if self.target is None or not self.target.alive:
            return None
        if self.fire_timer > 0:
            return None
        if self.ammo_buffer <= 0:
            return None
        if self.power_satisfaction < 0.1:
            return None

        self.fire_timer = self.fire_cooldown
        shot_damage = self.damage
        self.ammo_buffer -= 1
        if self.ammo_buffer <= 0:
            self.ammo_buffer = 0
            self.ammo_type = None
            self.damage = 10
        self._muzzle_flash = 0.1

        cx, cy = self.get_center_world()
        barrel_len = TILE_SIZE
        bx = cx + math.cos(self.turret_angle) * barrel_len
        by = cy + math.sin(self.turret_angle) * barrel_len

        return {
            'x': bx, 'y': by,
            'angle': self.turret_angle,
            'damage': shot_damage,
            'speed': 700,
            'owner': 'turret',
            'source': self,
        }

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, Colors.DARK_GREEN, (isx, isy, sw, sh))
            return

        # Основание
        pygame.draw.rect(surface, Colors.DARK_GREEN,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        cx_s = isx + sw // 2
        cy_s = isy + sh // 2

        # Поворотная платформа
        plat_r = max(3, min(sw, sh) // 3)
        pygame.draw.circle(surface, Colors.STEEL_DARK, (cx_s, cy_s), plat_r)

        # Ствол
        barrel_len = max(4, sw // 2)
        barrel_w = max(1, int(3 * camera.zoom))
        bx = int(cx_s + math.cos(self.turret_angle) * barrel_len)
        by = int(cy_s + math.sin(self.turret_angle) * barrel_len)
        pygame.draw.line(surface, Colors.STEEL,
                         (cx_s, cy_s), (bx, by), barrel_w)

        # Вспышка
        if self._muzzle_flash > 0:
            flash_r = max(2, int(4 * camera.zoom))
            pygame.draw.circle(surface, Colors.MUZZLE_FLASH, (bx, by), flash_r)

        # Рамка
        pygame.draw.rect(surface, Colors.DARK_GREEN_LIGHT,
                         (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['ammo'] = self.ammo_buffer
        d['ammo_type'] = self.ammo_type
        d['damage'] = self.damage
        d['turret_angle'] = round(self.turret_angle, 3)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.ammo_buffer = data.get('ammo', 0)
        self.damage = data.get('damage', self.damage)
        self.ammo_type = data.get('ammo_type')
        if self.ammo_buffer and self.ammo_type is None:
            self.ammo_type = (
                ItemType.AMMO_AP if self.damage > 10 else ItemType.AMMO_NORMAL
            )
        self.turret_angle = data.get('turret_angle', 0.0)


class LaserTurret(TurretBase):
    """
    Лазерная турель 2x2. Без патронов, жрёт электричество.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.TURRET_LASER, tx, ty, rotation)
        self.max_health = 250.0
        self.health = 250.0
        self.power_consumption = 50.0  # Базовое
        self.pollution_rate = 0.0

        self.fire_cooldown = 0.8
        self.damage = 25
        self.shot_power_cost = LASER_TURRET_POWER  # kW за выстрел

        self._beam_timer = 0.0
        self._beam_target = None
        self._power_spike_frames = 0

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        # Сбрасываем потребление после выстрельного импульса,
        # но даём power_grid один кадр увидеть пик.
        if self._power_spike_frames > 0:
            self._power_spike_frames -= 1
        else:
            self.power_consumption = 50.0

        self.warning = ""
        if self.fire_timer > 0:
            self.fire_timer -= dt
        if self._beam_timer > 0:
            self._beam_timer -= dt

        if self.power_satisfaction < 0.3:
            self.is_working = False
            self.warning = "Нет электричества"
            return

        self._scan_timer += dt
        if self._scan_timer >= self._scan_interval:
            self._scan_timer = 0.0

        if self.target and not getattr(self.target, 'alive', False):
            self.target = None

        if self.target:
            self.aim_at_target(dt)
        # Без цели турель простаивает и не загрязняет.
        self.is_working = self.target is not None

    def try_fire(self) -> dict:
        """Лазерный выстрел."""
        if self.target is None or not self.target.alive:
            return None
        if self.fire_timer > 0:
            return None
        if self.power_satisfaction < 0.3:
            return None

        # Мгновенно потребляем огромную порцию электричества
        self.power_consumption = self.shot_power_cost
        self._power_spike_frames = 1
        self.fire_timer = self.fire_cooldown * (2.0 - self.power_satisfaction)
        self._beam_timer = 0.15
        self._beam_target = (self.target.x, self.target.y)

        # После выстрела возвращаем базовое потребление
        # (будет сброшено на следующем кадре)

        cx, cy = self.get_center_world()
        return {
            'x': cx, 'y': cy,
            'target_x': self.target.x,
            'target_y': self.target.y,
            'damage': self.damage * self.power_satisfaction,
            'type': 'laser',
            'owner': 'turret',
        }

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, (180, 50, 50), (isx, isy, sw, sh))
            return

        # Основание (тёмное)
        pygame.draw.rect(surface, (50, 45, 55),
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        cx_s = isx + sw // 2
        cy_s = isy + sh // 2

        # Линза
        lens_r = max(3, min(sw, sh) // 4)
        pygame.draw.circle(surface, (200, 50, 50), (cx_s, cy_s), lens_r)
        pygame.draw.circle(surface, (255, 100, 100), (cx_s, cy_s),
                           max(1, lens_r - 2))

        # Ствол (короткий)
        barrel_len = max(3, sw // 3)
        bx = int(cx_s + math.cos(self.turret_angle) * barrel_len)
        by = int(cy_s + math.sin(self.turret_angle) * barrel_len)
        pygame.draw.line(surface, (180, 50, 50),
                         (cx_s, cy_s), (bx, by),
                         max(1, int(2 * camera.zoom)))

        # Лазерный луч при стрельбе
        if self._beam_timer > 0 and self._beam_target:
            tx_s, ty_s = camera.world_to_screen(
                self._beam_target[0], self._beam_target[1]
            )
            # Луч
            pygame.draw.line(surface, Colors.LASER_BEAM,
                             (cx_s, cy_s), (int(tx_s), int(ty_s)),
                             max(1, int(2 * camera.zoom)))
            # Свечение на цели (через SRCALPHA-поверхность для прозрачности)
            target_r = max(3, int(8 * camera.zoom))
            glow_size = target_r * 2 + 4
            glow_surf = pygame.Surface((glow_size, glow_size), pygame.SRCALPHA)
            pygame.draw.circle(glow_surf, (*Colors.LASER_BEAM, 120),
                               (glow_size // 2, glow_size // 2), target_r)
            surface.blit(glow_surf,
                         (int(tx_s) - glow_size // 2,
                          int(ty_s) - glow_size // 2))

        # Рамка
        pygame.draw.rect(surface, (200, 60, 60), (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['turret_angle'] = round(self.turret_angle, 3)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.turret_angle = data.get('turret_angle', 0.0)


class FlameTurret(TurretBase):
    """
    Огнемётная турель 3x2. Подключается к трубам с нефтью/мазутом.
    Выпускает струю огня, AoE урон, поджигает.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.TURRET_FLAME, tx, ty, rotation)
        self.max_health = 350.0
        self.health = 350.0
        self.power_consumption = 30.0
        self.pollution_rate = 6.0  # Много копоти
        self.turret_range = 6 * TILE_SIZE  # Короче чем у других

        self.fire_cooldown = 0.1  # Совпадает с длительностью FlameZone
        self.damage_per_tick = 15
        self.aoe_radius = 2 * TILE_SIZE

        # Топливо
        self.fuel_fluid = 0.0
        self.fuel_capacity = 50.0
        self.fuel_consumption = 2.0  # Жидкости в секунду

        self._flame_active = False
        self._flame_particles = []

    def add_fluid(self, fluid_type: str, amount: float) -> float:
        if fluid_type in (FluidType.CRUDE_OIL, FluidType.HEAVY_OIL):
            space = self.fuel_capacity - self.fuel_fluid
            actual = min(amount, space)
            self.fuel_fluid += actual
            return actual
        return 0.0

    def can_accept_fluid(self, fluid_type: str) -> bool:
        return (fluid_type in (FluidType.CRUDE_OIL, FluidType.HEAVY_OIL) and
                self.fuel_fluid < self.fuel_capacity)

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        self._flame_active = False

        if self.fire_timer > 0:
            self.fire_timer = max(0.0, self.fire_timer - dt)

        if self.power_satisfaction < 0.1:
            self.is_working = False
            self.warning = "Нет электричества"
            return

        if self.fuel_fluid <= 0:
            self.is_working = False
            self.warning = "Нет топлива"
            return

        self._scan_timer += dt
        if self._scan_timer >= self._scan_interval:
            self._scan_timer = 0.0

        if self.target and not getattr(self.target, 'alive', False):
            self.target = None

        if self.target:
            self.aim_at_target(dt)
            self._flame_active = True
            self.fuel_fluid = max(0.0, self.fuel_fluid - self.fuel_consumption * dt)
        self.is_working = self._flame_active

    def try_fire(self) -> dict:
        """Огнемёт — возвращает данные пламени."""
        if not self._flame_active or self.target is None:
            return None
        if self.fuel_fluid <= 0 or self.fire_timer > 0:
            return None
        self.fire_timer = self.fire_cooldown

        cx, cy = self.get_center_world()
        return {
            'x': cx, 'y': cy,
            'angle': self.turret_angle,
            'damage': self.damage_per_tick,
            'range': self.turret_range,
            'aoe_radius': self.aoe_radius,
            'type': 'flame',
            'owner': 'turret',
        }

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, Colors.FIRE, (isx, isy, sw, sh))
            return

        # Корпус
        pygame.draw.rect(surface, Colors.STEEL_DARK,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        cx_s = isx + sw // 2
        cy_s = isy + sh // 2

        # Бак с топливом
        tank_w = max(3, sw // 3)
        tank_h = max(3, sh // 2)
        tank_x = isx + sw - tank_w - 3
        pygame.draw.rect(surface, Colors.RUST_DARK,
                         (tank_x, isy + 3, tank_w, tank_h))
        # Уровень топлива
        fuel_frac = self.fuel_fluid / self.fuel_capacity
        fuel_h = int(tank_h * fuel_frac)
        if fuel_h > 0:
            pygame.draw.rect(surface, Colors.CRUDE_OIL,
                             (tank_x + 1,
                              isy + 3 + tank_h - fuel_h,
                              tank_w - 2, fuel_h))

        # Сопло
        nozzle_len = max(3, sw // 3)
        nx = int(cx_s + math.cos(self.turret_angle) * nozzle_len)
        ny = int(cy_s + math.sin(self.turret_angle) * nozzle_len)
        pygame.draw.line(surface, Colors.RUST,
                         (cx_s, cy_s), (nx, ny),
                         max(2, int(3 * camera.zoom)))

        # Пламя при стрельбе
        if self._flame_active:
            flame_len = max(6, int(self.turret_range * camera.zoom * 0.6))
            import random
            for i in range(5):
                spread = random.uniform(-0.3, 0.3)
                fl = random.uniform(0.4, 1.0) * flame_len
                fx = int(cx_s + math.cos(self.turret_angle + spread) * fl)
                fy = int(cy_s + math.sin(self.turret_angle + spread) * fl)
                fr = max(2, int((5 - i) * camera.zoom))
                color = Colors.FIRE if i < 3 else Colors.FIRE_TIP
                pygame.draw.circle(surface, color, (fx, fy), fr)

        # Рамка
        pygame.draw.rect(surface, Colors.ORANGE_GLOW, (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self):
        d = super().to_dict()
        d['fuel'] = round(self.fuel_fluid, 2)
        d['turret_angle'] = round(self.turret_angle, 3)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.fuel_fluid = data.get('fuel', 0.0)
        self.turret_angle = data.get('turret_angle', 0.0)
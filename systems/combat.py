"""
systems/combat.py — Боевая система: пули, трассеры, лазерные лучи,
взрывы, AoE-урон, огненные зоны.
"""
import math
import random
import pygame
from config import Colors, ItemType, TILE_SIZE
from utils import distance_sq, normalize, ObjectPool


class Bullet:
    """Снаряд (пуля/снаряд танка)."""
    is_projectile = True

    __slots__ = (
        'x', 'y', 'vx', 'vy', 'damage', 'speed',
        'alive', 'lifetime', 'max_lifetime',
        'explosive', 'explosion_radius', 'owner',
        'source', 'trail',
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.x = 0.0
        self.y = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.damage = 0.0
        self.speed = 0.0
        self.alive = False
        self.lifetime = 0.0
        self.max_lifetime = 2.0
        self.explosive = False
        self.explosion_radius = 0.0
        self.owner = None
        self.source = None
        self.trail = []

    def init(self, data: dict):
        """Инициализация из данных выстрела."""
        self.x = data['x']
        self.y = data['y']
        angle = data['angle']
        self.speed = data.get('speed', 600)
        self.vx = math.cos(angle) * self.speed
        self.vy = math.sin(angle) * self.speed
        self.damage = data.get('damage', 10)
        self.alive = True
        self.lifetime = 0.0
        self.max_lifetime = data.get('max_lifetime', 2.0)
        self.explosive = data.get('explosive', False)
        self.explosion_radius = data.get('explosion_radius', 0)
        self.owner = data.get('owner', 'player')
        # Здание-стрелок: дуло может оказаться внутри его же корпуса.
        self.source = data.get('source')
        self.trail.clear()

    def update(self, dt: float):
        if not self.alive:
            return
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.lifetime += dt

        # Трейл (последние позиции для визуала)
        self.trail.append((self.x, self.y))
        if len(self.trail) > 5:
            self.trail.pop(0)

        if self.lifetime >= self.max_lifetime:
            self.alive = False


class LaserBeam:
    """Мгновенный лазерный луч."""
    __slots__ = ('x1', 'y1', 'x2', 'y2', 'damage', 'timer', 'duration', 'alive')

    def __init__(self):
        self.reset()

    def reset(self):
        self.x1 = self.y1 = self.x2 = self.y2 = 0.0
        self.damage = 0.0
        self.timer = 0.0
        self.duration = 0.15
        self.alive = False

    def init(self, data: dict):
        self.x1 = data['x']
        self.y1 = data['y']
        self.x2 = data.get('target_x', self.x1)
        self.y2 = data.get('target_y', self.y1)
        self.damage = data.get('damage', 25)
        self.timer = 0.0
        self.duration = 0.15
        self.alive = True

    def update(self, dt):
        if not self.alive:
            return
        self.timer += dt
        if self.timer >= self.duration:
            self.alive = False


class FlameZone:
    """Зона огня от огнемётной турели."""
    __slots__ = (
        'x', 'y', 'angle', 'range', 'aoe_radius',
        'damage', 'timer', 'duration', 'alive', 'owner',
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.x = self.y = 0.0
        self.angle = 0.0
        self.range = 0.0
        self.aoe_radius = 0.0
        self.damage = 0.0
        self.timer = 0.0
        self.duration = 0.1
        self.alive = False
        self.owner = None

    def init(self, data: dict):
        self.x = data['x']
        self.y = data['y']
        self.angle = data['angle']
        self.range = data.get('range', 6 * TILE_SIZE)
        self.aoe_radius = data.get('aoe_radius', 2 * TILE_SIZE)
        self.damage = data.get('damage', 15)
        self.timer = 0.0
        self.duration = 0.1
        self.alive = True
        self.owner = data.get('owner')

    def update(self, dt):
        if not self.alive:
            return
        self.timer += dt
        if self.timer >= self.duration:
            self.alive = False

    def get_hit_point(self) -> tuple:
        """Точка попадания пламени (конец конуса)."""
        return (
            self.x + math.cos(self.angle) * self.range * 0.8,
            self.y + math.sin(self.angle) * self.range * 0.8,
        )

    def covers(self, x: float, y: float) -> bool:
        """Попадает ли точка в струю, расширяющуюся от сопла к концу."""
        length = self.range * 0.8
        dx, dy = x - self.x, y - self.y
        dir_x, dir_y = math.cos(self.angle), math.sin(self.angle)
        along = max(0.0, min(length, dx * dir_x + dy * dir_y))
        width = self.aoe_radius * (0.35 + 0.65 * along / length if length else 1.0)
        return distance_sq(dx, dy, dir_x * along, dir_y * along) < width * width


class Explosion:
    """Визуальный взрыв (от танковых снарядов и т.д.)."""
    __slots__ = ('x', 'y', 'radius', 'max_radius', 'timer', 'duration', 'alive', 'damage')

    def __init__(self):
        self.reset()

    def reset(self):
        self.x = self.y = 0.0
        self.radius = 0.0
        self.max_radius = 0.0
        self.timer = 0.0
        self.duration = 0.4
        self.alive = False
        self.damage = 0.0

    def init(self, x, y, radius, damage=0):
        self.x = x
        self.y = y
        self.radius = 0.0
        self.max_radius = radius
        self.timer = 0.0
        self.duration = 0.4
        self.alive = True
        self.damage = damage

    def update(self, dt):
        if not self.alive:
            return
        self.timer += dt
        frac = self.timer / self.duration
        self.radius = self.max_radius * frac
        if self.timer >= self.duration:
            self.alive = False


class CombatSystem:
    """
    Менеджер боевой системы.
    Управляет пулями, лучами, взрывами и проверкой попаданий.
    """

    def __init__(self):
        self.bullet_pool = ObjectPool(Bullet, initial_size=100)
        self.lasers = []
        self.flames = []
        self.explosions = []
        # События попаданий забирает WorldRenderer и превращает в
        # короткие искры/дым. Очередь отделяет логику боя от рендера.
        self.impact_events = []

        # Статистика
        self.total_kills = 0
        self.total_buildings_lost = 0

    def fire_bullet(self, data: dict):
        """Создать пулю из данных выстрела."""
        bullet = self.bullet_pool.acquire()
        bullet.init(data)
        return bullet

    def fire_laser(self, data: dict):
        """Создать лазерный луч."""
        beam = LaserBeam()
        beam.init(data)
        self.lasers.append(beam)
        return beam

    def fire_flame(self, data: dict):
        """Создать зону огня."""
        flame = FlameZone()
        flame.init(data)
        self.flames.append(flame)
        return flame

    def create_explosion(self, x, y, radius, damage=0):
        """Создать визуальный взрыв."""
        exp = Explosion()
        exp.init(x, y, radius, damage)
        self.explosions.append(exp)
        return exp

    def update(self, dt: float, targets: list, buildings: list,
               grid=None, tree_manager=None, pollution_system=None):
        """
        Обновление всей боёвки.
        targets: список мицелидов/врагов
        buildings: список зданий (для AoE)
        """
        # Обновляем пули
        for bullet in self.bullet_pool.get_active()[:]:
            bullet.update(dt)
            if not bullet.alive:
                self.bullet_pool.release(bullet)
                continue

            # Проверяем попадание в мицелидов
            hit = self._check_bullet_hit(bullet, targets)
            if hit:
                if bullet.explosive:
                    self._do_explosion(
                        bullet.x, bullet.y,
                        bullet.explosion_radius,
                        bullet.damage,
                        targets, buildings, grid, tree_manager, pollution_system
                    )
                continue

            # Проверяем попадание в дерево (пуля НЕ проходит сквозь деревья)
            if tree_manager:
                tree = tree_manager.get_tree_hit(bullet.x, bullet.y)
                if tree is not None:
                    wood = tree.take_damage(bullet.damage)
                    if bullet.explosive:
                        self._do_explosion(
                            bullet.x, bullet.y,
                            bullet.explosion_radius,
                            bullet.damage,
                            targets, buildings, grid, tree_manager,
                            pollution_system
                        )
                    elif random.random() < 0.15:
                        tree.ignite()
                    self._record_impact(bullet.x, bullet.y)
                    bullet.alive = False
                    continue

            # Проверяем попадание в здание-преграду (вода пули не останавливает)
            if grid:
                tx = int(bullet.x // TILE_SIZE)
                ty = int(bullet.y // TILE_SIZE)
                building = grid.get_building_at(tx, ty)
                if (building and building is not bullet.source
                        and not hasattr(building, 'accept_item')
                        and not self._flies_over(bullet, building)):
                    # Попали в здание-преграду
                    if bullet.explosive:
                        self._do_explosion(
                            bullet.x, bullet.y,
                            bullet.explosion_radius,
                            bullet.damage,
                            targets, buildings, grid, tree_manager, pollution_system
                        )
                    self._record_impact(bullet.x, bullet.y)
                    bullet.alive = False

        # Обновляем лазеры
        for laser in self.lasers[:]:
            laser.update(dt)
            if not laser.alive:
                self.lasers.remove(laser)

        # Обновляем пламя
        for flame in self.flames[:]:
            flame.update(dt)
            if not flame.alive:
                self.flames.remove(flame)
                continue
            # AoE урон от пламени
            self._do_flame_damage(flame, dt, targets, tree_manager, grid)

        # Обновляем взрывы
        for exp in self.explosions[:]:
            exp.update(dt)
            if not exp.alive:
                self.explosions.remove(exp)

    @staticmethod
    def _flies_over(bullet, building) -> bool:
        """Турель стоит выше стены и стреляет поверх неё.

        Иначе оборона за собственной стеной бесполезна: пули гаснут в
        кладке, не долетев до врага.
        """
        return (bullet.owner == 'turret'
                and building.item_type == ItemType.WALL)

    def _record_impact(self, x: float, y: float):
        """Поставить визуальный эффект попадания в очередь рендера."""
        if len(self.impact_events) < 64:
            self.impact_events.append((x, y))

    def _check_bullet_hit(self, bullet, targets) -> bool:
        """Проверить попадание пули в цель.

        Small mobile parasites keep a compact hit box, while a physical colony
        core exposes its real larger hit radius.  The former fixed 12px test
        made an organic settlement look solid but shoot through most of it.
        """
        for target in targets:
            if not getattr(target, 'alive', False):
                continue
            tx = getattr(target, 'x', 0)
            ty = getattr(target, 'y', 0)
            hit_radius = float(getattr(
                target, 'hit_radius',
                getattr(target, 'body_radius', 8) + 4,
            ))
            d = distance_sq(bullet.x, bullet.y, tx, ty)
            if d < hit_radius * hit_radius:
                target.take_damage(bullet.damage, source=bullet)
                self._record_impact(bullet.x, bullet.y)
                bullet.alive = False
                if not target.alive:
                    self.total_kills += 1
                return True
        return False

    def _do_explosion(self, x, y, radius, damage, targets, buildings,
                      grid, tree_manager, pollution_system):
        """Взрыв с AoE."""
        self.create_explosion(x, y, radius, damage)

        r_sq = radius ** 2

        # Урон по мицелидам
        for target in targets:
            if not getattr(target, 'alive', False):
                continue
            d = distance_sq(x, y, target.x, target.y)
            if d < r_sq:
                # Урон убывает с расстоянием
                frac = 1.0 - (math.sqrt(d) / radius)
                target.take_damage(damage * frac)
                if not target.alive:
                    self.total_kills += 1

        # Урон по зданиям
        for building in buildings:
            if not getattr(building, 'alive', False):
                continue
            bx, by = building.get_center_world()
            d = distance_sq(x, y, bx, by)
            if d < r_sq:
                frac = 1.0 - (math.sqrt(d) / radius)
                building.take_damage(damage * frac * 0.5)
                if not building.alive:
                    self.total_buildings_lost += 1

        # Поджигаем деревья
        if tree_manager:
            trees = tree_manager.get_trees_in_radius(x, y, radius)
            for tree in trees:
                if random.random() < 0.5:
                    tree.ignite()

        # Загрязнение от взрыва
        if pollution_system and grid:
            tx = int(x // TILE_SIZE)
            ty = int(y // TILE_SIZE)
            grid.add_pollution(tx, ty, 20)

    def _do_flame_damage(self, flame, dt, targets, tree_manager, grid):
        """Урон по всей струе огня, поджог и копоть в точке попадания."""
        damage = flame.damage * dt
        for target in targets:
            if not getattr(target, 'alive', False):
                continue
            if flame.covers(target.x, target.y):
                target.take_damage(damage)
                if not target.alive:
                    self.total_kills += 1

        x, y = flame.get_hit_point()
        # Нормировка на 60 кадров/с: эффект не должен зависеть от FPS.
        ticks = dt * 60.0

        # Поджигаем деревья
        if tree_manager:
            ignite_chance = 1.0 - 0.9 ** ticks
            for tree in tree_manager.get_trees_in_radius(x, y, flame.aoe_radius):
                if random.random() < ignite_chance:
                    tree.ignite()

        # Загрязнение
        if grid:
            tx = int(x // TILE_SIZE)
            ty = int(y // TILE_SIZE)
            grid.add_pollution(tx, ty, 3 * ticks)

    def render(self, surface: pygame.Surface, camera):
        """Отрисовка всех снарядов и эффектов."""
        self._render_bullets(surface, camera)
        self._render_lasers(surface, camera)
        self._render_flames(surface, camera)
        self._render_explosions(surface, camera)

    def _render_bullets(self, surface, camera):
        for bullet in self.bullet_pool.get_active():
            if not bullet.alive:
                continue
            sx, sy = camera.world_to_screen(bullet.x, bullet.y)
            if not (0 <= sx <= surface.get_width() and 0 <= sy <= surface.get_height()):
                continue

            # Трейл
            if len(bullet.trail) >= 2:
                screen_trail = []
                for tx, ty in bullet.trail:
                    tsx, tsy = camera.world_to_screen(tx, ty)
                    screen_trail.append((int(tsx), int(tsy)))
                if len(screen_trail) >= 2:
                    trail_color = Colors.TANK_SHELL_TRAIL if bullet.explosive else Colors.BULLET_TRACER
                    pygame.draw.lines(surface, trail_color,
                                      False, screen_trail,
                                      max(1, int(camera.zoom)))

            # Точка пули
            r = max(1, int(2 * camera.zoom))
            color = Colors.TANK_SHELL_TRAIL if bullet.explosive else Colors.BULLET_TRACER
            pygame.draw.circle(surface, color, (int(sx), int(sy)), r)

    def _render_lasers(self, surface, camera):
        for laser in self.lasers:
            if not laser.alive:
                continue
            sx1, sy1 = camera.world_to_screen(laser.x1, laser.y1)
            sx2, sy2 = camera.world_to_screen(laser.x2, laser.y2)

            # Основной луч
            beam_w = max(1, int(2 * camera.zoom))
            pygame.draw.line(surface, Colors.LASER_BEAM,
                             (int(sx1), int(sy1)), (int(sx2), int(sy2)),
                             beam_w)

            # Свечение (более толстая полупрозрачная линия)
            glow_w = max(3, int(6 * camera.zoom))
            alpha = int(255 * (1.0 - laser.timer / laser.duration))
            glow_surf = pygame.Surface(
                (abs(int(sx2 - sx1)) + glow_w * 2,
                 abs(int(sy2 - sy1)) + glow_w * 2),
                pygame.SRCALPHA
            )
            min_x = min(int(sx1), int(sx2))
            min_y = min(int(sy1), int(sy2))
            pygame.draw.line(glow_surf,
                             (*Colors.LASER_BEAM[:3], min(255, alpha // 2)),
                             (int(sx1) - min_x + glow_w,
                              int(sy1) - min_y + glow_w),
                             (int(sx2) - min_x + glow_w,
                              int(sy2) - min_y + glow_w),
                             glow_w)
            surface.blit(glow_surf, (min_x - glow_w, min_y - glow_w))

            # Импакт на цели
            impact_r = max(3, int(8 * camera.zoom))
            pygame.draw.circle(surface, Colors.LASER_BEAM,
                               (int(sx2), int(sy2)), impact_r)

    def _render_flames(self, surface, camera):
        for flame in self.flames:
            if not flame.alive:
                continue
            sx, sy = camera.world_to_screen(flame.x, flame.y)
            hit = flame.get_hit_point()
            hsx, hsy = camera.world_to_screen(hit[0], hit[1])

            # Конус пламени
            num_particles = 8
            for i in range(num_particles):
                t = (i + 1) / num_particles
                spread = random.uniform(-0.4, 0.4)
                dist = flame.range * t * camera.zoom
                fx = int(sx + math.cos(flame.angle + spread) * dist)
                fy = int(sy + math.sin(flame.angle + spread) * dist)
                r = max(2, int((num_particles - i) * camera.zoom * 0.8))
                color = Colors.FIRE if i < num_particles // 2 else Colors.FIRE_TIP
                pygame.draw.circle(surface, color, (fx, fy), r)

    def _render_explosions(self, surface, camera):
        for exp in self.explosions:
            if not exp.alive:
                continue
            sx, sy = camera.world_to_screen(exp.x, exp.y)
            sr = max(3, int(exp.radius * camera.zoom))
            frac = exp.timer / exp.duration

            # Внешнее кольцо
            alpha = int(255 * (1.0 - frac))
            exp_surf = pygame.Surface((sr * 2, sr * 2), pygame.SRCALPHA)

            # Ядро (яркий жёлтый -> красный -> дым)
            if frac < 0.3:
                core_color = (*Colors.FIRE_TIP[:3], alpha)
            elif frac < 0.6:
                core_color = (*Colors.FIRE[:3], alpha)
            else:
                core_color = (*Colors.SMOKE[:3], alpha // 2)

            pygame.draw.circle(exp_surf, core_color, (sr, sr), sr)

            # Внешнее кольцо (красное)
            ring_alpha = max(0, alpha - 50)
            pygame.draw.circle(exp_surf, (200, 80, 30, ring_alpha),
                               (sr, sr), sr, max(2, sr // 4))

            surface.blit(exp_surf, (int(sx) - sr, int(sy) - sr))

    def get_stats(self) -> dict:
        return {
            'active_bullets': len(self.bullet_pool.get_active()),
            'active_lasers': len(self.lasers),
            'active_flames': len(self.flames),
            'active_explosions': len(self.explosions),
            'total_kills': self.total_kills,
            'buildings_lost': self.total_buildings_lost,
        }

    def clear_all(self):
        self.bullet_pool.release_all()
        self.lasers.clear()
        self.flames.clear()
        self.explosions.clear()
        self.impact_events.clear()
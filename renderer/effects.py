"""
renderer/effects.py — УЛУЧШЕННАЯ система частиц.
"""
import math
import random
import pygame
from config import Colors
from renderer.primitives import draw_glow


class Particle:
    __slots__ = ('x', 'y', 'vx', 'vy', 'life', 'max_life',
                 'color', 'size', 'alive', 'gravity', 'type', 'rotation', 'rot_speed')

    def __init__(self):
        self.reset()

    def reset(self):
        self.x = self.y = self.vx = self.vy = 0.0
        self.life = self.max_life = 1.0
        self.color = (200, 200, 200)
        self.size = 3.0
        self.alive = False
        self.gravity = 0.0
        self.type = 'circle'  # 'circle', 'spark', 'smoke'
        self.rotation = 0.0
        self.rot_speed = 0.0

    def update(self, dt):
        if not self.alive:
            return
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vy += self.gravity * dt
        self.rotation += self.rot_speed * dt
        self.life -= dt
        if self.life <= 0:
            self.alive = False


class ParticleSystem:
    """Улучшенная система частиц."""

    def __init__(self, max_particles=300):
        self.particles = [Particle() for _ in range(max_particles)]
        self.density = 1.0

    def emit_smoke(self, x, y, count=3):
        """Дым с градиентом."""
        count = max(1, int(count * self.density))
        for p in self.particles:
            if not p.alive and count > 0:
                p.alive = True
                p.type = 'smoke'
                p.x = x + random.uniform(-5, 5)
                p.y = y + random.uniform(-5, 5)
                p.vx = random.uniform(-10, 10)
                p.vy = random.uniform(-40, -20)
                p.life = random.uniform(0.8, 1.8)
                p.max_life = p.life
                # Дым от тёмного к светлому
                shade = random.randint(60, 100)
                p.color = (shade, shade, shade)
                p.size = random.uniform(3, 7)
                p.gravity = -10
                p.rot_speed = random.uniform(-1, 1)
                count -= 1

    def emit_sparks(self, x, y, count=5):
        """Яркие искры."""
        count = max(1, int(count * self.density))
        for p in self.particles:
            if not p.alive and count > 0:
                p.alive = True
                p.type = 'spark'
                p.x = x
                p.y = y
                angle = random.uniform(0, math.pi * 2)
                speed = random.uniform(80, 200)
                p.vx = math.cos(angle) * speed
                p.vy = math.sin(angle) * speed
                p.life = random.uniform(0.1, 0.5)
                p.max_life = p.life
                p.color = random.choice([Colors.ELECTRICITY_SPARK, Colors.FIRE_TIP, (255, 255, 200)])
                p.size = random.uniform(2, 4)
                p.gravity = 150
                p.rotation = angle
                count -= 1

    def emit_muzzle(self, x, y, angle, count=4):
        """Вспышка выстрела: искры вперёд + дымок."""
        count = max(1, int(count * self.density))
        for p in self.particles:
            if not p.alive and count > 0:
                p.alive = True
                p.type = 'spark'
                p.x = x
                p.y = y
                spread = random.uniform(-0.35, 0.35)
                speed = random.uniform(120, 260)
                p.vx = math.cos(angle + spread) * speed
                p.vy = math.sin(angle + spread) * speed
                p.life = random.uniform(0.06, 0.18)
                p.max_life = p.life
                p.color = random.choice([(255, 240, 160), (255, 200, 80),
                                         (255, 255, 220)])
                p.size = random.uniform(2, 3.5)
                p.gravity = 0
                p.rotation = angle + spread
                count -= 1
        # Дымок из дула
        self.emit_smoke(x + math.cos(angle) * 6, y + math.sin(angle) * 6,
                        count=1)

    def emit_shell(self, x, y, angle):
        """Вылетающая гильза: жёлтая искра вбок с гравитацией."""
        for p in self.particles:
            if not p.alive:
                p.alive = True
                p.type = 'spark'
                p.x = x
                p.y = y
                perp = angle + math.pi / 2
                speed = random.uniform(60, 110)
                p.vx = math.cos(perp) * speed
                p.vy = math.sin(perp) * speed - 30
                p.life = random.uniform(0.25, 0.45)
                p.max_life = p.life
                p.color = (240, 200, 60)
                p.size = random.uniform(1.5, 2.5)
                p.gravity = 220
                p.rotation = perp
                return

    def emit_impact(self, x, y, count=5):
        """Попадание пули: искры + дымок + пылинки."""
        count = max(1, int(count * self.density))
        for p in self.particles:
            if not p.alive and count > 0:
                p.alive = True
                p.type = 'spark'
                p.x = x
                p.y = y
                a = random.uniform(0, math.pi * 2)
                speed = random.uniform(40, 160)
                p.vx = math.cos(a) * speed
                p.vy = math.sin(a) * speed
                p.life = random.uniform(0.1, 0.35)
                p.max_life = p.life
                p.color = random.choice([(255, 220, 120), (200, 200, 200),
                                         (255, 160, 60)])
                p.size = random.uniform(1.5, 3)
                p.gravity = 120
                p.rotation = a
                count -= 1
        self.emit_smoke(x, y, count=1)

    def emit_fire(self, x, y, count=4):
        """Огонь с мерцанием."""
        count = max(1, int(count * self.density))
        for p in self.particles:
            if not p.alive and count > 0:
                p.alive = True
                p.type = 'fire'
                p.x = x + random.uniform(-10, 10)
                p.y = y
                p.vx = random.uniform(-20, 20)
                p.vy = random.uniform(-80, -40)
                p.life = random.uniform(0.4, 1.0)
                p.max_life = p.life
                colors = [Colors.FIRE, Colors.FIRE_TIP, Colors.ORANGE_GLOW, (255, 200, 50)]
                p.color = random.choice(colors)
                p.size = random.uniform(3, 8)
                p.gravity = -30
                p.rot_speed = random.uniform(-5, 5)
                count -= 1

    def clear(self):
        """Сбросить короткоживущие частицы при низком качестве."""
        for p in self.particles:
            p.alive = False

    def update(self, dt):
        for p in self.particles:
            p.update(dt)

    def render(self, surface, camera):
        for p in self.particles:
            if not p.alive:
                continue
            sx, sy = camera.world_to_screen(p.x, p.y)
            if not (-50 <= sx <= surface.get_width() + 50 and
                    -50 <= sy <= surface.get_height() + 50):
                continue

            frac = p.life / p.max_life
            alpha = int(255 * frac)
            size = max(1, int(p.size * camera.zoom))

            if p.type == 'smoke':
                # Дым — растущий и выцветающий
                grow = 1.0 + (1.0 - frac) * 0.5
                size = int(size * grow)
                ps = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
                pygame.draw.circle(ps, (*p.color, int(alpha * 0.6)), (size, size), size)
                surface.blit(ps, (int(sx) - size, int(sy) - size))

            elif p.type == 'spark':
                # Искры — вытянутые линии
                length = max(2, int(p.size * 2))
                end_x = int(sx - math.cos(p.rotation) * length)
                end_y = int(sy - math.sin(p.rotation) * length)
                pygame.draw.line(surface, (*p.color, alpha), (int(sx), int(sy)),
                               (end_x, end_y), max(1, size // 2))

            elif p.type == 'fire':
                # Огонь — свечение
                draw_glow(surface, (int(sx), int(sy)), size * 2, p.color, frac * 0.7)
                pygame.draw.circle(surface, (*p.color, alpha), (int(sx), int(sy)), size)

            else:
                # Обычная частица
                ps = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
                pygame.draw.circle(ps, (*p.color, alpha), (size, size), size)
                surface.blit(ps, (int(sx) - size, int(sy) - size))
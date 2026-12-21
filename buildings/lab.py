"""
buildings/lab.py — Лаборатория 2x2.
Потребляет научные пакеты, двигает прогресс исследования.
"""
import math
import random
import pygame
from config import (
    Colors, Direction, ItemType, TILE_SIZE, MAX_STACK_SIZE, LAB_SPEED, LAB_POWER
)
from buildings.building_base import Building
from utils import draw_progress_bar


class Lab(Building):
    """
    Лаборатория 2x2. Принимает колбы, проводит исследования.
    """

    ACCEPTED_PACKS = (
        ItemType.SCIENCE_PACK_RED,
        ItemType.SCIENCE_PACK_GREEN,
        ItemType.SCIENCE_PACK_BLUE,
        ItemType.SCIENCE_PACK_GRAY,
        ItemType.SCIENCE_PACK_PURPLE,
        ItemType.SCIENCE_PACK_YELLOW,
    )

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.LAB, tx, ty, rotation)
        self.max_health = 250.0
        self.health = 250.0
        self.power_consumption = LAB_POWER
        self.pollution_rate = 0.5

        # Буферы колб
        self.pack_buffer = {}  # {pack_type: count}
        self.pack_max = MAX_STACK_SIZE

        # Исследование
        self.research_speed = LAB_SPEED
        self.research_progress = 0.0
        self.is_researching = False

        # Текущее исследование (ссылка из ResearchSystem)
        self.current_research = None
        # Какие типы колб ещё нужны для текущего исследования
        # (заполняется из game.py; None = использовать все из cost)
        self._needed_pack_types = None

        # Таймер потребления колб (один цикл за _consume_interval секунд)
        self._consume_timer = 0.0
        self._consume_interval = 1.0

        # Анимация
        self._glow_timer = 0.0
        self._bubble_positions = []

    def accept_input(self, item_type: str) -> bool:
        if item_type not in self.ACCEPTED_PACKS:
            return False
        current = self.pack_buffer.get(item_type, 0)
        if current >= self.pack_max:
            return False
        self.pack_buffer[item_type] = current + 1
        return True

    def set_research(self, research_data: dict):
        """Установить текущее исследование (без сброса прогресса при том же ключе)."""
        new_key = (research_data or {}).get('key')
        old_key = (self.current_research or {}).get('key')
        self.current_research = research_data
        if new_key != old_key:
            # Новое исследование — сбрасываем локальный прогресс цикла
            self.research_progress = 0.0
            self._consume_timer = 0.0
            self.is_researching = False
            self._needed_pack_types = None

    def _get_required_pack_types(self):
        """Типы колб, которые нужно потреблять в текущем цикле."""
        cost = (self.current_research or {}).get('cost', {})
        if self._needed_pack_types is None:
            return list(cost.keys())
        return [p for p in cost.keys() if p in self._needed_pack_types]

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        self._glow_timer += dt

        if self.power_satisfaction < 0.1:
            self.is_working = False
            self.is_researching = False
            self.warning = "Нет электричества"
            return

        if self.current_research is None:
            self.is_working = False
            self.is_researching = False
            self.warning = "Нет исследования"
            return

        # Проверяем наличие нужных колб
        required = self._get_required_pack_types()
        if not required:
            # Нечего потреблять
            self.is_working = False
            self.is_researching = False
            return

        has_all = True
        for pack_type in required:
            if self.pack_buffer.get(pack_type, 0) <= 0:
                has_all = False
                break

        if not has_all:
            self.is_working = False
            self.is_researching = False
            self.warning = "Нет колб"
            return

        # Исследуем!
        self.is_working = True
        self.is_researching = True
        effective = dt * self.power_satisfaction

        # Таймер цикла потребления колб
        self._consume_timer += effective * self.research_speed

        # Визуальный прогресс цикла (до следующего потребления)
        self.research_progress = min(
            1.0, self._consume_timer / max(0.01, self._consume_interval)
        )
        self.work_progress = self.research_progress

    def consume_packs(self, pack_types=None) -> bool:
        """
        Потребить одну порцию колб для исследования.
        Вызывается из game.py, когда лаборатория готова к циклу.
        pack_types: какие типы потреблять (если None — все нужные из cost).
        Возвращает True если колбы потреблены.
        """
        if self.current_research is None:
            return False
        if self._consume_timer < self._consume_interval:
            return False

        if pack_types is None:
            pack_types = self._get_required_pack_types()
        pack_types = list(pack_types)
        if not pack_types:
            return False

        for pack_type in pack_types:
            if self.pack_buffer.get(pack_type, 0) < 1:
                return False
        for pack_type in pack_types:
            self.pack_buffer[pack_type] = self.pack_buffer.get(pack_type, 0) - 1
        self._consume_timer = 0.0
        self.research_progress = 0.0
        self.work_progress = 0.0
        return True

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, (180, 180, 200), (isx, isy, sw, sh))
            return

        # Корпус (светлый, научный)
        pygame.draw.rect(surface, (160, 160, 180),
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        cx = isx + sw // 2
        cy = isy + sh // 2

        # Колба (пробирка)
        flask_w = max(3, sw // 4)
        flask_h = max(5, sh // 2)
        flask_x = cx - flask_w // 2
        flask_y = cy - flask_h // 3

        pygame.draw.rect(surface, (200, 200, 220),
                         (flask_x, flask_y, flask_w, flask_h))
        # Горлышко
        neck_w = max(1, flask_w // 2)
        pygame.draw.rect(surface, (200, 200, 220),
                         (cx - neck_w // 2, flask_y - max(2, flask_h // 4),
                          neck_w, max(2, flask_h // 4)))

        # Жидкость в колбе (цвет текущего исследования)
        if self.is_working:
            liquid_h = int(flask_h * 0.6)
            liquid_color = (220, 50, 40) if self.pack_buffer.get(
                ItemType.SCIENCE_PACK_RED, 0) > 0 else (40, 200, 50)
            pygame.draw.rect(surface, liquid_color,
                             (flask_x + 1,
                              flask_y + flask_h - liquid_h - 1,
                              flask_w - 2, liquid_h))

            # Пузырьки
            if flask_w > 4 and liquid_h > 2 and random.random() < 0.3:
                bx = flask_x + random.randint(2, flask_w - 2)
                by = flask_y + flask_h - random.randint(2, liquid_h)
                pygame.draw.circle(surface, (255, 255, 255),
                                   (bx, by), max(1, int(camera.zoom)))

        # Свечение при исследовании
        if self.is_researching and sw > 12:
            glow_alpha = int(60 + 40 * math.sin(self._glow_timer * 4))
            glow_r = max(3, sw // 3)
            glow_surf = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
            pygame.draw.circle(glow_surf, (100, 150, 255, min(255, glow_alpha)),
                               (glow_r, glow_r), glow_r)
            surface.blit(glow_surf, (cx - glow_r, cy - glow_r))

        # Рамка
        pygame.draw.rect(surface, (140, 140, 160), (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

        # Прогресс
        if self.is_researching and sw > 12:
            bar_w = sw - 8
            bar_h = max(2, int(3 * camera.zoom))
            draw_progress_bar(surface, isx + 4, isy + sh - bar_h - 3,
                              bar_w, bar_h, self.work_progress,
                              (100, 150, 255))

    def to_dict(self):
        d = super().to_dict()
        d['packs'] = dict(self.pack_buffer)
        d['progress'] = round(self.research_progress, 3)
        d['consume_timer'] = round(self._consume_timer, 3)
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.pack_buffer = data.get('packs', {})
        self.research_progress = data.get('progress', 0.0)
        self._consume_timer = data.get('consume_timer', 0.0)

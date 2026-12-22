"""
buildings/rocket_silo.py — Ракетная шахта 5x5.
Финальная цель: собрать ракету, запустить, пережить осаду.
"""
import math
import pygame
from config import Colors, Direction, ItemType, TILE_SIZE
from buildings.building_base import Building


# Компоненты ракеты
ROCKET_COMPONENTS = {
    'rocket_fuel': {'name': 'Ракетное топливо', 'needed': 100, 'color': (220, 120, 30)},
    'lightweight_structure': {'name': 'Лёгкие конструкции', 'needed': 100, 'color': (180, 200, 210)},
    'rocket_control': {'name': 'Процессоры управления', 'needed': 100, 'color': (50, 200, 50)},
}

# Рецепты компонентов (для сборочных автоматов)
ROCKET_RECIPES = {
    'rocket_fuel': {
        'ingredients': {ItemType.CRUDE_OIL: 5, ItemType.COAL: 2},
        'result_count': 1,
        'time': 5.0,
        'building': 'assembler',
    },
    'lightweight_structure': {
        'ingredients': {ItemType.COPPER_PLATE: 5, ItemType.STEEL_PLATE: 5},
        'result_count': 1,
        'time': 8.0,
        'building': 'assembler',
    },
    'rocket_control': {
        'ingredients': {ItemType.CIRCUIT_RED: 5, ItemType.CIRCUIT_GREEN: 10},
        'result_count': 1,
        'time': 10.0,
        'building': 'assembler',
    },
}


class RocketSilo(Building):
    """
    Ракетная шахта 5x5. Финальное здание.

    Фазы:
    1. BUILDING — Загрузка компонентов ракеты
    2. READY — Ракета собрана, ждёт запуска
    3. COUNTDOWN — Обратный отсчёт (180 сек), осада кусак
    4. LAUNCHED — Ракета улетела, победа!
    """

    PHASE_BUILDING = 'building'
    PHASE_READY = 'ready'
    PHASE_COUNTDOWN = 'countdown'
    PHASE_LAUNCHED = 'launched'

    COUNTDOWN_DURATION = 180.0  # 3 минуты

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.WALL, tx, ty, rotation)
        # Переопределяем тип и размер
        self.item_type = 'rocket_silo'
        self._base_w = 5
        self._base_h = 5
        self.max_health = 5000.0
        self.health = 5000.0
        self.power_consumption = 500.0  # Огромное потребление
        self.pollution_rate = 0.0

        # Компоненты
        self.components = {
            'rocket_fuel': 0,
            'lightweight_structure': 0,
            'rocket_control': 0,
        }

        # Фаза
        self.phase = self.PHASE_BUILDING

        # Обратный отсчёт
        self.countdown_timer = self.COUNTDOWN_DURATION
        self.siege_active = False
        self.victory_shown = False  # экран победы показывается один раз

        # Анимация
        self._build_anim = 0.0
        self._rocket_y_offset = 0.0
        self._launch_speed = 0.0
        self._particles = []

    def accept_input(self, item_type: str) -> bool:
        """Принимает компоненты ракеты."""
        if self.phase != self.PHASE_BUILDING:
            return False

        for comp_key, comp_info in ROCKET_COMPONENTS.items():
            # Маппинг item_type к компонентам (упрощённо)
            if item_type == comp_key:
                if self.components[comp_key] < comp_info['needed']:
                    self.components[comp_key] += 1
                    if self._is_rocket_complete():
                        self.phase = self.PHASE_READY
                    return True
        return False

    def add_component(self, component_key: str, amount: int = 1) -> bool:
        """Добавить компонент ракеты напрямую."""
        if self.phase != self.PHASE_BUILDING:
            return False
        if component_key not in self.components:
            return False
        info = ROCKET_COMPONENTS[component_key]
        current = self.components[component_key]
        if current >= info['needed']:
            return False
        self.components[component_key] = min(info['needed'], current + amount)

        # Проверяем готовность
        if self._is_rocket_complete():
            self.phase = self.PHASE_READY
        return True

    def _is_rocket_complete(self) -> bool:
        """Все компоненты загружены?"""
        for comp_key, comp_info in ROCKET_COMPONENTS.items():
            if self.components.get(comp_key, 0) < comp_info['needed']:
                return False
        return True

    def get_completion_fraction(self) -> float:
        """Общий прогресс сборки [0..1]."""
        total = 0
        needed = 0
        for comp_key, comp_info in ROCKET_COMPONENTS.items():
            total += self.components.get(comp_key, 0)
            needed += comp_info['needed']
        return total / needed if needed > 0 else 0

    def launch_rocket(self):
        """Начать обратный отсчёт!"""
        if self.phase != self.PHASE_READY:
            return
        self.phase = self.PHASE_COUNTDOWN
        self.countdown_timer = self.COUNTDOWN_DURATION
        self.siege_active = True
        self.pollution_rate = 1000.0  # МАКСИМАЛЬНОЕ загрязнение!

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""
        self._build_anim += dt

        if self.phase == self.PHASE_BUILDING:
            self.is_working = True
            frac = self.get_completion_fraction()
            self.work_progress = frac
            if frac < 1.0:
                self.warning = f"Сборка: {int(frac * 100)}%"

        elif self.phase == self.PHASE_READY:
            self.is_working = False
            self.warning = "РАКЕТА ГОТОВА! Нажмите ЗАПУСК"
            self.pollution_rate = 0.0

        elif self.phase == self.PHASE_COUNTDOWN:
            self.is_working = True
            self.countdown_timer -= dt
            remaining = max(0, self.countdown_timer)
            minutes = int(remaining // 60)
            seconds = int(remaining % 60)
            self.warning = f"ОТСЧЁТ: {minutes:02d}:{seconds:02d}"
            self.work_progress = 1.0 - (remaining / self.COUNTDOWN_DURATION)

            if self.countdown_timer <= 0:
                self.phase = self.PHASE_LAUNCHED
                self.siege_active = False
                self.pollution_rate = 0.0
                self._launch_speed = 50.0

        elif self.phase == self.PHASE_LAUNCHED:
            self._rocket_y_offset -= self._launch_speed * dt
            self._launch_speed += 200 * dt  # Ускорение
            self.is_working = False

    def is_countdown_active(self) -> bool:
        return self.phase == self.PHASE_COUNTDOWN

    def is_launched(self) -> bool:
        return self.phase == self.PHASE_LAUNCHED

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 10:
            pygame.draw.rect(surface, Colors.STEEL, (isx, isy, sw, sh))
            return

        # Шахта (глубокий тёмный прямоугольник)
        pygame.draw.rect(surface, (30, 28, 26),
                         (isx + 2, isy + 2, sw - 4, sh - 4))

        # Стальные стенки шахты
        wall_w = max(2, sw // 10)
        wall_color = Colors.STEEL_DARK
        pygame.draw.rect(surface, wall_color,
                         (isx, isy, wall_w, sh))
        pygame.draw.rect(surface, wall_color,
                         (isx + sw - wall_w, isy, wall_w, sh))
        pygame.draw.rect(surface, wall_color,
                         (isx, isy, sw, wall_w))
        pygame.draw.rect(surface, wall_color,
                         (isx, isy + sh - wall_w, sw, wall_w))

        # Ракета (если есть прогресс)
        frac = self.get_completion_fraction()
        if frac > 0 or self.phase in (self.PHASE_READY,
                                       self.PHASE_COUNTDOWN,
                                       self.PHASE_LAUNCHED):
            self._draw_rocket(surface, isx, isy, sw, sh, frac, camera)

        # Жёлто-чёрные предупреждающие полоски
        stripe_h = max(1, sh // 20)
        for i in range(0, sw, stripe_h * 2):
            pygame.draw.rect(surface, Colors.YELLOW_WARN,
                             (isx + i, isy + sh - stripe_h, stripe_h, stripe_h))
            pygame.draw.rect(surface, (30, 30, 30),
                             (isx + i + stripe_h, isy + sh - stripe_h,
                              stripe_h, stripe_h))

        # Рамка
        border_color = Colors.RED_WARN if self.siege_active else Colors.STEEL
        pygame.draw.rect(surface, border_color, (isx, isy, sw, sh),
                         max(2, int(3 * camera.zoom)))

        # Обратный отсчёт (большой текст)
        if self.phase == self.PHASE_COUNTDOWN and sw > 30:
            remaining = max(0, self.countdown_timer)
            minutes = int(remaining // 60)
            seconds = int(remaining % 60)
            from utils import create_font, draw_text
            font = create_font(max(10, int(16 * camera.zoom)), bold=True)
            draw_text(surface, f"{minutes:02d}:{seconds:02d}",
                      isx + sw // 2, isy + sh // 2,
                      font, Colors.RED_WARN, anchor="center")

    def _draw_rocket(self, surface, sx, sy, sw, sh, frac, camera):
        """Рисуем ракету внутри шахты."""
        rocket_w = max(6, sw // 4)
        rocket_h = max(10, int(sh * 0.7 * frac))
        rx = sx + sw // 2 - rocket_w // 2
        ry = sy + sh // 2 - rocket_h // 2

        # Смещение при запуске
        if self.phase == self.PHASE_LAUNCHED:
            ry += int(self._rocket_y_offset * camera.zoom)
            if ry + rocket_h < sy:
                return  # Улетела за экран

        # Обтекатель (носовой конус)
        nose_h = max(3, rocket_h // 4)
        pygame.draw.polygon(surface, (220, 220, 230), [
            (rx, ry + nose_h),
            (rx + rocket_w // 2, ry),
            (rx + rocket_w, ry + nose_h),
        ])

        # Корпус
        pygame.draw.rect(surface, (200, 200, 210),
                         (rx, ry + nose_h, rocket_w, rocket_h - nose_h))

        # Красная полоса
        stripe_y = ry + nose_h + (rocket_h - nose_h) // 3
        pygame.draw.rect(surface, Colors.RED_WARN,
                         (rx, stripe_y, rocket_w, max(2, rocket_h // 10)))

        # Стабилизаторы
        fin_h = max(3, rocket_h // 6)
        fin_w = max(2, rocket_w // 3)
        fin_y = ry + rocket_h - fin_h
        pygame.draw.polygon(surface, Colors.STEEL, [
            (rx, fin_y + fin_h),
            (rx - fin_w, fin_y + fin_h),
            (rx, fin_y),
        ])
        pygame.draw.polygon(surface, Colors.STEEL, [
            (rx + rocket_w, fin_y + fin_h),
            (rx + rocket_w + fin_w, fin_y + fin_h),
            (rx + rocket_w, fin_y),
        ])

        # Пламя двигателей (при отсчёте/запуске)
        if self.phase in (self.PHASE_COUNTDOWN, self.PHASE_LAUNCHED):
            import random
            flame_y = ry + rocket_h
            for i in range(5):
                fx = rx + rocket_w // 2 + random.randint(-rocket_w // 2, rocket_w // 2)
                fy = flame_y + random.randint(0, max(3, rocket_h // 3))
                fr = max(2, (5 - i) * int(max(1, camera.zoom)))
                color = Colors.FIRE if i < 3 else Colors.FIRE_TIP
                pygame.draw.circle(surface, color, (fx, fy), fr)

        # Прогресс компонентов (три полоски)
        if self.phase == self.PHASE_BUILDING and sw > 30:
            bar_x = sx + 5
            bar_y = sy + 5
            bar_w = max(3, sw // 5)
            bar_h = max(2, int(3 * camera.zoom))
            from utils import draw_progress_bar
            for i, (comp_key, comp_info) in enumerate(ROCKET_COMPONENTS.items()):
                comp_frac = self.components.get(comp_key, 0) / comp_info['needed']
                draw_progress_bar(surface,
                                  bar_x, bar_y + i * (bar_h + 2),
                                  bar_w, bar_h, comp_frac,
                                  comp_info['color'])

    def to_dict(self):
        d = super().to_dict()
        d['components'] = dict(self.components)
        d['phase'] = self.phase
        d['countdown'] = round(self.countdown_timer, 1)
        d['victory_shown'] = self.victory_shown
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.components = data.get('components', {
            'rocket_fuel': 0,
            'lightweight_structure': 0,
            'rocket_control': 0,
        })
        self.phase = data.get('phase', self.PHASE_BUILDING)
        self.countdown_timer = data.get('countdown', self.COUNTDOWN_DURATION)
        self.victory_shown = bool(data.get('victory_shown', False))
        if self.phase == self.PHASE_COUNTDOWN:
            self.siege_active = True
            self.pollution_rate = 1000.0
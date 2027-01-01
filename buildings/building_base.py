"""
buildings/building_base.py — Базовый класс для всех зданий.
Определяет общий интерфейс: размер, поворот, здоровье, энергия, загрязнение.
"""
import pygame
from config import (
    TILE_SIZE, BUILDING_SIZES, Direction, Colors, ItemType
)
from utils import draw_progress_bar


class Building:
    """
    Абстрактный базовый класс здания.

    Все здания наследуют от него и реализуют:
    - update(dt, grid, power_grid) — логика работы
    - render_building(surface, camera) — отрисовка геометрией
    - on_removed() — очистка при сносе
    """

    def __init__(self, item_type: str, tx: int = 0, ty: int = 0,
                 rotation: int = Direction.NORTH):
        # Идентификация
        self.item_type = item_type

        # Позиция на сетке (левый верхний угол)
        self.tx = tx
        self.ty = ty

        # Поворот
        self.rotation = rotation

        # Размер из конфига
        base_size = BUILDING_SIZES.get(item_type, (1, 1))
        self._base_w = base_size[0]
        self._base_h = base_size[1]

        # Здоровье
        self.health = 100.0
        self.max_health = 100.0
        self.alive = True

        # Энергия
        self.power_consumption = 0.0    # kW потребление
        self.power_production = 0.0     # kW производство
        self.powered = True             # Подключено ли к сети
        self.power_satisfaction = 1.0   # 0.0..1.0, как хорошо снабжается

        # Работа
        self.is_working = False         # Работает ли прямо сейчас
        self.work_progress = 0.0        # Прогресс текущей операции [0..1]

        # Загрязнение
        self.pollution_rate = 0.0       # Единиц загрязнения в секунду

        # Статус (для UI)
        self.status_text = ""
        self.warning = ""               # "Нет ресурсов", "Нет энергии" и т.д.

        # Визуальная анимация
        self._anim_timer = 0.0

    def get_size(self) -> tuple:
        """Размер с учётом поворота (w, h) в тайлах."""
        if self.rotation in (Direction.EAST, Direction.WEST):
            return self._base_h, self._base_w
        return self._base_w, self._base_h

    def get_pixel_rect(self) -> pygame.Rect:
        """Прямоугольник здания в мировых пикселях."""
        w, h = self.get_size()
        return pygame.Rect(
            self.tx * TILE_SIZE,
            self.ty * TILE_SIZE,
            w * TILE_SIZE,
            h * TILE_SIZE,
        )

    def get_center_world(self) -> tuple:
        """Центр здания в мировых пикселях."""
        w, h = self.get_size()
        cx = (self.tx + w / 2) * TILE_SIZE
        cy = (self.ty + h / 2) * TILE_SIZE
        return cx, cy

    def get_center_tile(self) -> tuple:
        """Центр здания в координатах тайлов."""
        w, h = self.get_size()
        return self.tx + w // 2, self.ty + h // 2

    def get_tiles(self) -> list:
        """Список всех тайлов, которые занимает здание."""
        w, h = self.get_size()
        tiles = []
        for dy in range(h):
            for dx in range(w):
                tiles.append((self.tx + dx, self.ty + dy))
        return tiles

    def take_damage(self, amount: float, source=None):
        """Получить урон."""
        self.health -= amount
        if self.health <= 0:
            self.health = 0
            self.alive = False
            self.is_working = False

    def repair(self, amount: float):
        """Починить здание."""
        self.health = min(self.max_health, self.health + amount)
        if self.health > 0:
            self.alive = True

    def update(self, dt: float, grid=None, power_grid=None):
        """
        Базовое обновление. Переопределяется дочерними классами.
        """
        if not self.alive:
            self.is_working = False
            return

        self._anim_timer += dt

        # Проверка энергоснабжения
        if self.power_consumption > 0 and not self.powered:
            self.is_working = False
            self.warning = "Нет электричества"
            return

    def on_removed(self):
        """Вызывается при сносе здания. Переопределяется."""
        self.alive = False
        self.is_working = False

    def render(self, surface: pygame.Surface, camera):
        """Полная отрисовка: здание + оверлеи."""
        if not self.alive:
            return

        rect = self.get_pixel_rect()
        if not camera.is_rect_visible(rect.x, rect.y, rect.w, rect.h):
            return

        # Отрисовка самого здания (переопределяется)
        self.render_building(surface, camera)

        # Полоска здоровья (если повреждено)
        if self.health < self.max_health:
            self._render_health_bar(surface, camera)

        # Индикатор работы / предупреждение
        if camera.zoom > 0.4:
            self._render_status(surface, camera)

    def render_building(self, surface: pygame.Surface, camera):
        """
        Отрисовка здания геометрией.
        ПЕРЕОПРЕДЕЛЯЕТСЯ каждым дочерним классом.
        Базовая реализация — простой прямоугольник.
        """
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)

        # Базовый прямоугольник
        screen_rect = pygame.Rect(int(sx), int(sy), sw, sh)
        pygame.draw.rect(surface, Colors.STEEL_DARK, screen_rect)
        pygame.draw.rect(surface, Colors.STEEL, screen_rect, max(1, int(2 * camera.zoom)))

    def _render_health_bar(self, surface, camera):
        """Полоска здоровья."""
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)

        bar_w = sw
        bar_h = max(2, int(3 * camera.zoom))
        bar_x = int(sx)
        bar_y = int(sy) - bar_h - 2

        frac = self.health / self.max_health
        color = Colors.UI_HEALTH_GREEN if frac > 0.3 else Colors.UI_HEALTH_RED
        draw_progress_bar(surface, bar_x, bar_y, bar_w, bar_h, frac, color)

    def _render_status(self, surface, camera):
        """Индикатор статуса (работает/предупреждение)."""
        if not self.warning:
            return

        cx, cy = self.get_center_world()
        sx, sy = camera.world_to_screen(cx, cy)
        rect = self.get_pixel_rect()
        sh = int(rect.h * camera.zoom)

        from utils import create_font, draw_text
        font = create_font(max(7, int(8 * camera.zoom)))
        draw_text(surface, self.warning,
                  int(sx), int(sy) + sh // 2 + 4,
                  font, Colors.RED_WARN, anchor="center")

    def render_ghost(self, surface: pygame.Surface, camera,
                     tx: int, ty: int, can_place: bool):
        """
        Отрисовка призрака здания при размещении.
        Зелёный — можно поставить, красный — нельзя.
        """
        w, h = self.get_size()
        px = tx * TILE_SIZE
        py = ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        sw = int(w * TILE_SIZE * camera.zoom)
        sh = int(h * TILE_SIZE * camera.zoom)

        ghost_color = (50, 200, 50, 80) if can_place else (200, 50, 50, 80)
        border_color = (50, 200, 50) if can_place else (200, 50, 50)

        ghost_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
        ghost_surf.fill(ghost_color)
        surface.blit(ghost_surf, (int(sx), int(sy)))
        pygame.draw.rect(surface, border_color,
                         (int(sx), int(sy), sw, sh), max(1, int(2 * camera.zoom)))

        # Стрелка направления (для конвейеров и т.д.)
        if self.rotation != Direction.NORTH:
            self._render_direction_arrow(surface, camera, tx, ty, w, h)

    def _render_direction_arrow(self, surface, camera, tx, ty, w, h):
        """Стрелка направления при размещении."""
        cx = (tx + w / 2) * TILE_SIZE
        cy = (ty + h / 2) * TILE_SIZE
        sx, sy = camera.world_to_screen(cx, cy)
        arrow_len = int(TILE_SIZE * 0.4 * camera.zoom)

        dx, dy = Direction.DELTA[self.rotation]
        end_x = int(sx + dx * arrow_len)
        end_y = int(sy + dy * arrow_len)

        pygame.draw.line(surface, Colors.YELLOW_WARN,
                         (int(sx), int(sy)), (end_x, end_y),
                         max(1, int(2 * camera.zoom)))

    def to_dict(self) -> dict:
        """Базовая сериализация."""
        return {
            'type': self.item_type,
            'tx': self.tx,
            'ty': self.ty,
            'rotation': self.rotation,
            'health': round(self.health, 1),
            'is_working': self.is_working,
        }

    def load_from_dict(self, data: dict):
        """Базовая десериализация.

        Значения из сейва/сети проверяются: строка или NaN в ``health``,
        ``rotation`` вне 0..3 и дробный ``tx`` иначе ломают грид и рендер
        (например, стрелка направления берёт ``Direction.DELTA[rotation]``).
        """
        if not isinstance(data, dict):
            return
        from utils import safe_float, safe_int
        self.tx = safe_int(data.get('tx', self.tx), self.tx)
        self.ty = safe_int(data.get('ty', self.ty), self.ty)
        rotation = safe_int(data.get('rotation', Direction.NORTH),
                            Direction.NORTH)
        self.rotation = rotation if rotation in Direction.DELTA \
            else Direction.NORTH
        health = safe_float(data.get('health', self.max_health),
                            self.max_health)
        self.health = max(0.0, min(float(self.max_health), health))
        self.is_working = bool(data.get('is_working', False))
        self.alive = self.health > 0

    def __repr__(self):
        return f"{self.__class__.__name__}({self.item_type} at {self.tx},{self.ty})"
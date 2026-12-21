"""
buildings/drill.py — Буровые установки: твердотопливная (1x1) и электрическая (2x2).
Добывают ресурс из тайла под ними и выкладывают на конвейер/в здание.
"""
import math
import pygame
from config import (
    Colors, Direction, ItemType, TileType, TILE_SIZE, MAX_STACK_SIZE,
    DRILL_BURNER_SPEED, DRILL_ELECTRIC_SPEED, DRILL_POWER_CONSUMPTION
)
from buildings.building_base import Building


class DrillBurner(Building):
    """
    Твердотопливная буровая установка 1x1.
    Потребляет уголь из своего внутреннего инвентаря.
    Добывает ресурс из тайла под собой.
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.DRILL_BURNER, tx, ty, rotation)
        self.max_health = 150.0
        self.health = 150.0
        self.speed = DRILL_BURNER_SPEED  # Единиц ресурса в секунду
        self.pollution_rate = 5.0        # Загрязнение

        # Внутренний буфер топлива
        self.fuel = 0.0          # Остаток горящего топлива
        self.fuel_max = MAX_STACK_SIZE
        self.fuel_buffer = []     # Уголь до начала сжигания
        self.fuel_burn_rate = 0.1  # Единиц топлива в секунду

        # Выходной буфер (добытый ресурс)
        self.output_buffer = []
        self.output_max = MAX_STACK_SIZE

        # Таймер добычи
        self.mine_timer = 0.0
        self.mine_interval = 1.0 / self.speed  # Секунд на одну единицу

        # Тип ресурса, который добывается
        self.mining_resource = None

        # Визуальная анимация
        self._drill_angle = 0.0

    def accept_input(self, item_type: str) -> bool:
        """Queue coal for the next powered mining work interval."""
        if item_type == ItemType.COAL and len(self.fuel_buffer) < self.fuel_max:
            self.fuel_buffer.append(item_type)
            return True
        return False

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""

        # Определяем тип ресурса под буром
        if grid:
            tile = grid.get_tile(self.tx, self.ty)
            if tile and tile.is_resource() and tile.resource_amount > 0:
                resource_map = {
                    TileType.COAL: ItemType.COAL,
                    TileType.IRON: ItemType.IRON_ORE,
                    TileType.COPPER: ItemType.COPPER_ORE,
                }
                self.mining_resource = resource_map.get(tile.tile_type)
            else:
                self.mining_resource = None
                self.is_working = False
                self.warning = "Нет ресурсов"
                return

        # A full output must not pull fuel out of the recoverable queue,
        # but still try to clear the output so the drill never deadlocks.
        if len(self.output_buffer) >= self.output_max:
            self._try_output(grid)
            if len(self.output_buffer) >= self.output_max:
                self.is_working = False
                self.warning = "Выход заблокирован"
                return

        # Load queued fuel only when a valid resource and output slot exist.
        if self.fuel <= 0 and self.fuel_buffer:
            self.fuel_buffer.pop(0)
            self.fuel = 1.0
        if self.fuel <= 0:
            self._try_output(grid)
            self.is_working = False
            self.warning = "Нет топлива"
            return

        # Работаем!
        self.is_working = True
        self.fuel = max(0.0, self.fuel - self.fuel_burn_rate * dt)

        self.mine_timer += dt
        self._drill_angle += dt * 3.0  # Анимация

        if self.mine_timer >= self.mine_interval:
            self.mine_timer -= self.mine_interval

            # Добываем
            if grid and self.mining_resource:
                tile = grid.get_tile(self.tx, self.ty)
                if tile:
                    mined = tile.deplete(1)
                    if mined > 0:
                        self.output_buffer.append(self.mining_resource)

        # Передаём на конвейер/здание впереди
        self._try_output(grid)

    def _try_output(self, grid):
        """Попытаться выложить добытый ресурс на конвейер впереди."""
        if not self.output_buffer:
            return

        if grid is None:
            return

        dx, dy = Direction.DELTA[self.rotation]
        front_tx = self.tx + dx
        front_ty = self.ty + dy
        target = grid.get_building_at(front_tx, front_ty)

        if target is not None:
            item = self.output_buffer[0]
            transferred = False
            if hasattr(target, 'accept_item'):
                transferred = target.accept_item(item)
            elif hasattr(target, 'accept_input'):
                transferred = target.accept_input(item)

            if transferred:
                self.output_buffer.pop(0)

    def render_building(self, surface, camera):
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)
        isx, isy = int(sx), int(sy)

        if s < 4:
            pygame.draw.rect(surface, Colors.RUST, (isx, isy, s, s))
            return

        # Основание (ржавый металл)
        pygame.draw.rect(surface, Colors.RUST_DARK, (isx + 1, isy + 1, s - 2, s - 2))

        # Сверло (вращающийся элемент)
        cx = isx + s // 2
        cy = isy + s // 2
        drill_r = max(2, s // 4)

        if self.is_working:
            # Вращение
            angle = self._drill_angle
            for i in range(3):
                a = angle + i * 2.094  # 120 градусов
                dx = int(math.cos(a) * drill_r)
                dy = int(math.sin(a) * drill_r)
                pygame.draw.line(surface, Colors.STEEL_LIGHT,
                                 (cx, cy), (cx + dx, cy + dy),
                                 max(1, int(2 * camera.zoom)))

        # Центральная точка
        pygame.draw.circle(surface, Colors.STEEL, (cx, cy),
                           max(2, drill_r // 2))

        # Рамка
        pygame.draw.rect(surface, Colors.RUST, (isx, isy, s, s),
                         max(1, int(camera.zoom)))

        # Индикатор топлива (маленькая полоска внизу)
        if s > 8:
            bar_w = s - 4
            bar_h = max(1, int(2 * camera.zoom))
            fuel_frac = min(1.0, max(0.0, self.fuel))
            from utils import draw_progress_bar
            draw_progress_bar(surface, isx + 2, isy + s - bar_h - 2,
                              bar_w, bar_h, fuel_frac, Colors.ORANGE_GLOW)

    def to_dict(self):
        d = super().to_dict()
        d['fuel'] = round(self.fuel, 2)
        d['fuel_buffer'] = self.fuel_buffer.copy()
        d['output'] = self.output_buffer.copy()
        d['mining_resource'] = self.mining_resource
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.fuel = data.get('fuel', 0.0)
        self.fuel_buffer = data.get('fuel_buffer', [])
        self.output_buffer = data.get('output', [])
        self.mining_resource = data.get('mining_resource')


class DrillElectric(Building):
    """
    Электрическая буровая установка 2x2.
    Добывает в 2 раза быстрее, работает на электричестве.
    Охватывает зону чуть больше своего размера (добывает из 3x3).
    """

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(ItemType.DRILL_ELECTRIC, tx, ty, rotation)
        self.max_health = 250.0
        self.health = 250.0
        self.speed = DRILL_ELECTRIC_SPEED
        self.power_consumption = DRILL_POWER_CONSUMPTION  # kW
        self.pollution_rate = 3.0  # Меньше чем у твердотопливного

        self.output_buffer = []
        self.output_max = MAX_STACK_SIZE

        self.mine_timer = 0.0
        self.mine_interval = 1.0 / self.speed

        self.mining_resource = None
        self._drill_angle = 0.0

        # Зона добычи: 3x3 вокруг центра (5x5 с перекрытием)
        self.mining_offsets = []
        for dy in range(-1, 3):
            for dx in range(-1, 3):
                self.mining_offsets.append((dx, dy))

    def update(self, dt, grid=None, power_grid=None):
        super().update(dt, grid, power_grid)
        if not self.alive:
            return

        self.warning = ""

        # Проверка энергии
        if self.power_satisfaction < 0.1:
            self.is_working = False
            self.warning = "Нет электричества"
            return

        # Выход заполнен? Всё равно пробуем выгрузить, чтобы не было дедлока.
        if len(self.output_buffer) >= self.output_max:
            self._try_output(grid)
            if len(self.output_buffer) >= self.output_max:
                self.is_working = False
                self.warning = "Выход заблокирован"
                return

        # Ищем ресурс в зоне добычи
        resource_tile = self._find_resource_tile(grid)
        if resource_tile is None:
            self.is_working = False
            self.warning = "Нет ресурсов"
            return

        self.is_working = True
        effective_speed = dt * self.power_satisfaction
        self.mine_timer += effective_speed
        self._drill_angle += effective_speed * 4.0

        if self.mine_timer >= self.mine_interval:
            self.mine_timer -= self.mine_interval
            mined = resource_tile.deplete(1)
            if mined > 0:
                resource_map = {
                    TileType.COAL: ItemType.COAL,
                    TileType.IRON: ItemType.IRON_ORE,
                    TileType.COPPER: ItemType.COPPER_ORE,
                }
                item = resource_map.get(resource_tile.tile_type)
                if item:
                    self.output_buffer.append(item)

        self._try_output(grid)

    def _find_resource_tile(self, grid):
        """Найти ресурсный тайл в зоне добычи."""
        if grid is None:
            return None
        for dx, dy in self.mining_offsets:
            ttx = self.tx + dx
            tty = self.ty + dy
            tile = grid.get_tile(ttx, tty)
            if tile and tile.is_resource() and tile.resource_amount > 0:
                return tile
        return None

    def _try_output(self, grid):
        if not self.output_buffer or grid is None:
            return
        dx, dy = Direction.DELTA[self.rotation]
        w, h = self.get_size()
        # Выход — вся передняя грань
        for offset in range(max(w, h)):
            if abs(dx) > 0:
                front_tx = self.tx + (w if dx > 0 else -1)
                front_ty = self.ty + offset
            else:
                front_tx = self.tx + offset
                front_ty = self.ty + (h if dy > 0 else -1)

            target = grid.get_building_at(front_tx, front_ty)
            if target is not None:
                item = self.output_buffer[0]
                transferred = False
                if hasattr(target, 'accept_item'):
                    transferred = target.accept_item(item)
                elif hasattr(target, 'accept_input'):
                    transferred = target.accept_input(item)
                if transferred:
                    self.output_buffer.pop(0)
                    return

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, Colors.STEEL, (isx, isy, sw, sh))
            return

        # Основание
        pygame.draw.rect(surface, Colors.STEEL_DARK,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        # Вращающееся сверло
        cx = isx + sw // 2
        cy = isy + sh // 2
        drill_r = max(3, min(sw, sh) // 3)

        if self.is_working:
            for i in range(4):
                a = self._drill_angle + i * 1.5708
                dx = int(math.cos(a) * drill_r)
                dy = int(math.sin(a) * drill_r)
                pygame.draw.line(surface, Colors.STEEL_LIGHT,
                                 (cx, cy), (cx + dx, cy + dy),
                                 max(1, int(2 * camera.zoom)))
            # Искры при работе
            import random
            if random.random() < 0.3:
                spark_x = cx + random.randint(-drill_r, drill_r)
                spark_y = cy + random.randint(-drill_r, drill_r)
                pygame.draw.circle(surface, Colors.ELECTRICITY_SPARK,
                                   (spark_x, spark_y), max(1, int(camera.zoom)))

        # Центр
        pygame.draw.circle(surface, Colors.STEEL, (cx, cy),
                           max(2, drill_r // 2))

        # Жёлтые полоски (индустриальный стиль)
        stripe_w = max(1, int(2 * camera.zoom))
        for i in range(0, sw, max(4, sw // 4)):
            pygame.draw.line(surface, Colors.YELLOW_WARN,
                             (isx + i, isy), (isx + i, isy + 3),
                             stripe_w)

        # Рамка
        pygame.draw.rect(surface, Colors.STEEL, (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))

        # Молния (символ электричества)
        if sw > 16:
            bolt_x = isx + 4
            bolt_y = isy + 4
            bs = max(2, sw // 8)
            pygame.draw.polygon(surface, Colors.ELECTRICITY_SPARK, [
                (bolt_x, bolt_y),
                (bolt_x + bs * 2, bolt_y),
                (bolt_x + bs, bolt_y + bs),
                (bolt_x + bs * 2, bolt_y + bs),
                (bolt_x, bolt_y + bs * 3),
                (bolt_x + bs, bolt_y + bs * 2 - 1),
                (bolt_x, bolt_y + bs * 2 - 1),
            ])

    def to_dict(self):
        d = super().to_dict()
        d['output'] = self.output_buffer.copy()
        return d

    def load_from_dict(self, data):
        super().load_from_dict(data)
        self.output_buffer = data.get('output', [])
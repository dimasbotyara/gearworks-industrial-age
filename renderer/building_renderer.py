"""
renderer/building_renderer.py — УЛУЧШЕННЫЙ централизованный рендер зданий.
Разделяет здания на нижний слой (плоские) и верхний слой (объёмные).
Использует детализированные примитивы из renderer/primitives.py.
Управляет LOD, culling и превью строительства.
"""
import pygame
import math
from config import (
    Colors, TILE_SIZE, Direction, PLACEABLE_SIZES, VEHICLE_SIZES,
    ItemType
)
from renderer.primitives import *
from buildings.conveyor import Conveyor, Splitter
from buildings.inserter import Inserter
from buildings.pipes import Pipe
from buildings.rails import Rail
from buildings.walls import Wall
from buildings.drill import DrillBurner, DrillElectric
from buildings.furnace import FurnaceStone, FurnaceElectric
from buildings.assembler import Assembler
from buildings.storage import Storage
from buildings.chest import Chest
from buildings.sign import Sign
from buildings.boiler import Boiler
from buildings.steam_turbine import SteamTurbine
from buildings.turrets import GunTurret, LaserTurret, FlameTurret
from entities.vehicle_sprites import draw_vehicle
from entities.items import get_item_name, ITEM_ICON_COLORS
from utils import draw_text, create_font, draw_progress_bar


# Здания нижнего слоя (рисуются ПОД деревьями и сущностями)
LOWER_LAYER_TYPES = (Conveyor, Splitter, Pipe, Rail)


class BuildingRenderer:
    """
    Улучшенный рендерер зданий с детализацией:
    - Culling: не рисуем здания вне экрана
    - LOD: упрощённая отрисовка при большом отдалении
    - Два слоя: нижний (плоские) и верхний (объёмные)
    - Детализированная графика с использованием примитивов
    """

    def __init__(self, game):
        self.game = game
        self.font_tiny = create_font(10)
        self._anim_time = 0.0  # Общий таймер анимаций

    def refresh_fonts(self):
        """Пересоздать шрифты после смены масштаба UI."""
        self.font_tiny = create_font(10)

    def update_animations(self, dt):
        """Обновление таймера анимаций (вызывать из Game.update)."""
        self._anim_time += dt

    def render_lower_layer(self, surface: pygame.Surface, camera):
        """Отрисовка нижнего слоя: конвейеры, трубы, рельсы."""
        count = 0
        for chunk in self.game.grid.active_chunks:
            for building in chunk.buildings:
                if not building.alive:
                    continue
                if not isinstance(building, LOWER_LAYER_TYPES):
                    continue

                rect = building.get_pixel_rect()
                if not camera.is_rect_visible(rect.x, rect.y, rect.w, rect.h):
                    continue

                self._render_building_detailed(building, surface, camera)
                count += 1
        return count

    def render_upper_layer(self, surface: pygame.Surface, camera) -> int:
        """Отрисовка верхнего слоя: все остальные здания."""
        count = 0
        low_q = self.game.settings.get('low_quality_mode', False)

        for chunk in self.game.grid.active_chunks:
            for building in chunk.buildings:
                if not building.alive:
                    continue
                if isinstance(building, LOWER_LAYER_TYPES):
                    continue

                rect = building.get_pixel_rect()
                if not camera.is_rect_visible(rect.x, rect.y, rect.w, rect.h):
                    continue

                # LOD: при сильном отдалении — упрощённый рендер
                pixel_size = int(max(rect.w, rect.h) * camera.zoom)
                if low_q and pixel_size < 8:
                    self._render_lod_minimal(surface, camera, building)
                elif pixel_size < 4:
                    self._render_lod_dot(surface, camera, building)
                else:
                    self._render_building_detailed(building, surface, camera)

                count += 1

        return count

    def _render_building_detailed(self, building, surface, camera):
        """Детализированный рендер по типу здания."""
        rect = building.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        screen_rect = pygame.Rect(int(sx), int(sy), sw, sh)

        # Тень (только для больших зданий и при нормальном зуме)
        if camera.zoom > 0.4 and min(sw, sh) > 16:
            draw_shadow(surface, screen_rect, offset=(2, 2), blur=4)

        # Специфичный рендер по типу
        if isinstance(building, Conveyor):
            self._render_conveyor(building, surface, camera, screen_rect)
        elif isinstance(building, Inserter):
            self._render_inserter(building, surface, camera, screen_rect)
        elif isinstance(building, Pipe):
            self._render_pipe(building, surface, camera, screen_rect)
        elif isinstance(building, (DrillBurner, DrillElectric)):
            self._render_drill(building, surface, camera, screen_rect)
        elif isinstance(building, (FurnaceStone, FurnaceElectric)):
            self._render_furnace(building, surface, camera, screen_rect)
        elif isinstance(building, Assembler):
            self._render_assembler(building, surface, camera, screen_rect)
        elif isinstance(building, Storage):
            self._render_storage(building, surface, camera, screen_rect)
        elif isinstance(building, (Chest, Sign)):
            building.render_building(surface, camera)
        elif isinstance(building, Boiler):
            self._render_boiler(building, surface, camera, screen_rect)
        elif isinstance(building, SteamTurbine):
            self._render_turbine(building, surface, camera, screen_rect)
        elif isinstance(building, (GunTurret, LaserTurret, FlameTurret)):
            self._render_turret(building, surface, camera, screen_rect)
        elif isinstance(building, Wall):
            self._render_wall(building, surface, camera, screen_rect)
        else:
            # Дефолтный рендер (красивая металлическая коробка)
            self._render_default(building, surface, camera, screen_rect)

    # ================================================================
    # СПЕЦИАЛИЗИРОВАННЫЕ РЕНДЕРЫ ПО ТИПАМ
    # ================================================================

    def _render_conveyor(self, building, surface, camera, rect):
        """Детализированный конвейер с анимацией."""
        is_fast = (building.item_type == ItemType.CONVEYOR_FAST)

        # Анимация движения
        speed = building.speed / 60.0 if hasattr(building, 'speed') else 1.0
        anim_offset = (self._anim_time * speed) % 1.0 if building.is_working else 0

        draw_conveyor_belt(surface, rect, building.rotation,
                          speed=speed, anim_offset=anim_offset, fast=is_fast)

    def _render_inserter(self, building, surface, camera, rect):
        """Детализированный манипулятор."""
        # Основание
        draw_beveled_rect(surface, rect, Colors.STEEL,
                         bevel_size=max(1, int(2 * camera.zoom)))

        # Рука
        cx, cy = rect.center
        arm_length = int(min(rect.width, rect.height) * 0.8)

        # Анимация: extension зависит от прогресса работы
        extension = 0.5
        if building.is_working:
            extension = 0.5 + 0.3 * math.sin(self._anim_time * 5)

        # Угол руки = направление + анимация
        dx, dy = Direction.DELTA[building.rotation]
        base_angle = math.atan2(dy, dx)

        draw_inserter_arm(surface, (cx, cy), arm_length, base_angle,
                         extension=extension, color=Colors.YELLOW_WARN)

    def _render_pipe(self, building, surface, camera, rect):
        """Детализированная труба."""
        pipe_width = max(3, int(rect.width * 0.6))
        cx, cy = rect.center

        # Горизонтальная или вертикальная
        if building.rotation in (Direction.NORTH, Direction.SOUTH):
            start = (cx, rect.top)
            end = (cx, rect.bottom)
        else:
            start = (rect.left, cy)
            end = (rect.right, cy)

        # Жидкость внутри (если есть)
        fluid_color = None
        flow = 0.0
        fluid_type = getattr(building, 'fluid_type', None)
        fluid_amount = getattr(building, 'fluid_amount', 0.0)
        if fluid_type and fluid_amount > 0 and fluid_type != 'none':
            ft = str(fluid_type).lower()
            if 'water' in ft:
                fluid_color = Colors.WATER
            elif 'steam' in ft:
                fluid_color = Colors.STEAM
            elif 'oil' in ft or 'gas' in ft:
                fluid_color = Colors.CRUDE_OIL

            flow = (self._anim_time * 0.5) % 1.0 if building.is_working else 0

        draw_pipe_segment(surface, start, end, pipe_width,
                         color=Colors.STEEL, fluid_color=fluid_color, flow=flow)

    def _render_drill(self, building, surface, camera, rect):
        """Дрель с вращающейся головкой."""
        # Корпус
        draw_metal_plate(surface, rect, Colors.RUST, rivets=True)

        # Вращающаяся головка
        cx, cy = rect.center
        head_radius = int(min(rect.width, rect.height) * 0.35)
        rotation = self._anim_time * 3 if building.is_working else 0

        draw_drill_head(surface, (cx, cy), head_radius,
                       rotation=rotation, active=building.is_working)

        # Индикатор питания
        if isinstance(building, DrillElectric):
            led_x = rect.right - int(8 * camera.zoom)
            led_y = rect.top + int(8 * camera.zoom)
            led_r = max(2, int(3 * camera.zoom))
            draw_led_indicator(surface, (led_x, led_y), led_r,
                              on=building.powered)

    def _render_furnace(self, building, surface, camera, rect):
        """Печь с огнём."""
        # Корпус
        is_electric = isinstance(building, FurnaceElectric)
        color = Colors.STEEL if is_electric else Colors.RUST_DARK
        draw_metal_plate(surface, rect, color, rivets=True)

        # Огонь внутри (если работает)
        if building.is_working and not is_electric:
            fire_intensity = 0.5 + 0.5 * math.sin(self._anim_time * 8)
            draw_furnace_fire(surface, rect, intensity=fire_intensity,
                            anim=self._anim_time)

        # Прогресс плавки (полоска сверху)
        if building.work_progress > 0 and camera.zoom > 0.5:
            bar_w = int(rect.width * 0.8)
            bar_h = max(2, int(4 * camera.zoom))
            bar_x = rect.centerx - bar_w // 2
            bar_y = rect.top + int(4 * camera.zoom)
            draw_progress_bar(surface, bar_x, bar_y, bar_w, bar_h,
                            building.work_progress, Colors.ORANGE_GLOW)

    def _render_assembler(self, building, surface, camera, rect):
        """Сборочный цех."""
        # Корпус
        draw_beveled_rect(surface, rect, Colors.STEEL_DARK,
                         bevel_size=max(2, int(3 * camera.zoom)))

        # Шестерня (анимация при работе)
        cx, cy = rect.center
        gear_r = int(min(rect.width, rect.height) * 0.3)
        rotation = self._anim_time * 2 if building.is_working else 0
        draw_gear(surface, (cx, cy), gear_r, teeth=8,
                 color=Colors.YELLOW_WARN, rotation=rotation)

        # Прогресс крафта
        if building.work_progress > 0 and camera.zoom > 0.5:
            prog_r = int(min(rect.width, rect.height) * 0.45)
            draw_progress_ring(surface, (cx, cy), prog_r,
                             building.work_progress, thickness=max(2, int(3 * camera.zoom)),
                             color=Colors.UI_ENERGY_YELLOW)

    def _render_storage(self, building, surface, camera, rect):
        """Склад."""
        # Деревянный корпус
        draw_gradient_rect(surface, rect, Colors.RUST_LIGHT, Colors.RUST_DARK)
        pygame.draw.rect(surface, Colors.STEEL_DARK, rect, max(1, int(2 * camera.zoom)))

        # Иконка заполнения
        if hasattr(building, 'inventory'):
            fill = building.inventory.get_fill_percent()
            if fill > 0:
                fill_h = int(rect.height * fill * 0.6)
                fill_rect = pygame.Rect(
                    rect.left + int(rect.width * 0.2),
                    rect.bottom - int(rect.height * 0.1) - fill_h,
                    int(rect.width * 0.6),
                    fill_h
                )
                pygame.draw.rect(surface, Colors.YELLOW_WARN, fill_rect)

    def _render_boiler(self, building, surface, camera, rect):
        """Котёл."""
        draw_metal_plate(surface, rect, Colors.RUST, rivets=True)

        # Огонь (если топливо есть)
        if building.is_working:
            fire_rect = rect.inflate(-int(rect.width * 0.4), -int(rect.height * 0.4))
            intensity = 0.6 + 0.4 * math.sin(self._anim_time * 6)
            draw_furnace_fire(surface, fire_rect, intensity=intensity, anim=self._anim_time)

        # Труба пара (верх)
        if building.is_working and rect.height > 20:
            pipe_x = rect.centerx
            pipe_y = rect.top
            pipe_w = max(4, int(8 * camera.zoom))
            pygame.draw.rect(surface, Colors.STEEL,
                           (pipe_x - pipe_w // 2, pipe_y - int(10 * camera.zoom),
                            pipe_w, int(10 * camera.zoom)))

    def _render_turbine(self, building, surface, camera, rect):
        """Паровая турбина."""
        draw_metal_plate(surface, rect, Colors.STEEL, rivets=True)

        # Вращающаяся турбина
        cx, cy = rect.center
        turbine_r = int(min(rect.width, rect.height) * 0.35)
        rotation = self._anim_time * 5 if building.is_working else 0

        # Лопасти турбины
        num_blades = 6
        for i in range(num_blades):
            angle = rotation + (i * 2 * math.pi / num_blades)
            x1 = cx + int(math.cos(angle) * turbine_r)
            y1 = cy + int(math.sin(angle) * turbine_r)
            x2 = cx - int(math.cos(angle) * turbine_r * 0.3)
            y2 = cy - int(math.sin(angle) * turbine_r * 0.3)
            pygame.draw.line(surface, Colors.STEEL_LIGHT, (x1, y1), (x2, y2),
                           max(2, int(4 * camera.zoom)))

        # Центральная ось
        pygame.draw.circle(surface, Colors.STEEL_DARK, (cx, cy),
                          max(3, int(turbine_r * 0.3)))

    def _render_turret(self, building, surface, camera, rect):
        """Турель."""
        # База
        draw_beveled_rect(surface, rect, Colors.STEEL_DARK,
                         bevel_size=max(2, int(3 * camera.zoom)), raised=False)

        # Башня (поворачивается к цели)
        cx, cy = rect.center
        turret_r = int(min(rect.width, rect.height) * 0.4)

        # Угол к цели
        if hasattr(building, 'target') and building.target:
            dx = building.target.x - (building.tx * TILE_SIZE + TILE_SIZE // 2)
            dy = building.target.y - (building.ty * TILE_SIZE + TILE_SIZE // 2)
            angle = math.atan2(dy, dx)
        else:
            angle = 0

        # Башня
        pygame.draw.circle(surface, Colors.STEEL, (cx, cy), turret_r)
        pygame.draw.circle(surface, Colors.STEEL_DARK, (cx, cy), turret_r, 2)

        # Ствол/луч
        barrel_len = int(turret_r * 1.5)
        end_x = cx + int(math.cos(angle) * barrel_len)
        end_y = cy + int(math.sin(angle) * barrel_len)

        if isinstance(building, LaserTurret):
            # Лазерная пушка
            pygame.draw.line(surface, Colors.LASER_BEAM, (cx, cy), (end_x, end_y),
                           max(2, int(4 * camera.zoom)))
        else:
            # Обычный ствол
            pygame.draw.line(surface, Colors.STEEL_DARK, (cx, cy), (end_x, end_y),
                           max(3, int(5 * camera.zoom)))

        # Индикатор цели
        has_target = hasattr(building, 'target') and building.target and building.target.alive
        led_r = max(2, int(3 * camera.zoom))
        draw_led_indicator(surface, (rect.right - led_r * 2, rect.top + led_r * 2),
                          led_r, on=has_target,
                          color_on=Colors.LED_RED, color_off=Colors.LED_OFF)

    def _render_wall(self, building, surface, camera, rect):
        """Стена."""
        # Каменная текстура
        draw_gradient_rect(surface, rect, (140, 140, 135), (110, 110, 105))

        # Трещины (если повреждено)
        if building.health < building.max_health * 0.5:
            # Рисуем трещины
            crack_color = (80, 80, 75)
            if rect.width > 8 and rect.height > 8:
                pygame.draw.line(surface, crack_color,
                               rect.topleft, rect.bottomright, 1)
                pygame.draw.line(surface, crack_color,
                               (rect.left + rect.width // 3, rect.top),
                               (rect.left + rect.width // 3, rect.bottom), 1)

    def _render_default(self, building, surface, camera, rect):
        """Дефолтный рендер для неизвестных типов."""
        color = ITEM_ICON_COLORS.get(building.item_type, Colors.STEEL)
        draw_metal_plate(surface, rect, color, rivets=True)

        # Индикатор работы
        if building.is_working:
            cx, cy = rect.center
            glow_r = int(min(rect.width, rect.height) * 0.2)
            draw_glow(surface, (cx, cy), glow_r, Colors.ORANGE_GLOW, 0.5)

    # ================================================================
    # LOD РЕНДЕРЫ
    # ================================================================

    def _render_lod_minimal(self, surface, camera, building):
        """Минимальный LOD: цветной прямоугольник."""
        rect = building.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = max(2, int(rect.w * camera.zoom))
        sh = max(2, int(rect.h * camera.zoom))
        color = ITEM_ICON_COLORS.get(building.item_type, Colors.STEEL)
        pygame.draw.rect(surface, color, (int(sx), int(sy), sw, sh))

    def _render_lod_dot(self, surface, camera, building):
        """Самый простой LOD: одна точка."""
        cx, cy = building.get_center_world()
        sx, sy = camera.world_to_screen(cx, cy)
        color = ITEM_ICON_COLORS.get(building.item_type, Colors.STEEL)
        pygame.draw.circle(surface, color, (int(sx), int(sy)), 2)

    # ================================================================
    # GHOST (ПРЕВЬЮ СТРОИТЕЛЬСТВА)
    # ================================================================

    def render_ghost(self, surface, camera, item_type, tx, ty,
                     rotation, can_place, reason):
        """
        Превью строительства с полной визуализацией:
        - Полупрозрачный силуэт здания
        - Зелёный/красный оверлей
        - Подсветка занятых тайлов
        - Стрелка направления
        - Зона покрытия (для ЛЭП)
        - Радиус добычи (для буров)
        """
        size = PLACEABLE_SIZES.get(item_type, (1, 1))
        w, h = size
        if rotation in (Direction.EAST, Direction.WEST):
            w, h = h, w

        px = tx * TILE_SIZE
        py = ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        sw = int(w * TILE_SIZE * camera.zoom)
        sh = int(h * TILE_SIZE * camera.zoom)

        isx, isy = int(sx), int(sy)

        # ---- Подсветка тайлов под зданием ----
        for dy in range(h):
            for dx in range(w):
                ttx, tty = tx + dx, ty + dy
                tile = self.game.grid.get_tile(ttx, tty)
                tpx = ttx * TILE_SIZE
                tpy = tty * TILE_SIZE
                tsx, tsy = camera.world_to_screen(tpx, tpy)
                ts = int(TILE_SIZE * camera.zoom)

                if tile:
                    occupied = (ttx, tty) in self.game.grid.buildings_map
                    if tile.is_water and item_type != ItemType.WATER_PUMP:
                        tile_color = (50, 50, 200, 50)  # Синий = вода
                    elif occupied:
                        tile_color = (200, 50, 50, 60)  # Красный = занято
                    else:
                        tile_color = (50, 200, 50, 40)  # Зелёный = свободно

                    tile_surf = pygame.Surface((ts, ts), pygame.SRCALPHA)
                    tile_surf.fill(tile_color)
                    surface.blit(tile_surf, (int(tsx), int(tsy)))

        # ---- Основной силуэт ----
        ghost_alpha = 80 if can_place else 60
        ghost_color = (50, 200, 50, ghost_alpha) if can_place else (200, 50, 50, ghost_alpha)
        border_color = (50, 200, 50) if can_place else (200, 50, 50)

        ghost_surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
        ghost_surf.fill(ghost_color)

        if item_type in VEHICLE_SIZES:
            # Машина видна целиком: понятно, куда она встанет носом
            ddx, ddy = Direction.DELTA[rotation]
            heading = math.atan2(ddy, ddx)
            draw_vehicle(ghost_surf, item_type, sw / 2, sh / 2,
                         heading, heading, camera.zoom)
            ghost_surf.set_alpha(190 if can_place else 110)
        else:
            # Рисуем упрощённый силуэт здания
            icon_color = ITEM_ICON_COLORS.get(item_type, Colors.STEEL)
            inner_color = (*icon_color, ghost_alpha + 40)
            margin = max(2, sw // 8)
            pygame.draw.rect(ghost_surf, inner_color,
                             (margin, margin, sw - margin * 2, sh - margin * 2))

        surface.blit(ghost_surf, (isx, isy))

        # Рамка
        pygame.draw.rect(surface, border_color,
                         (isx, isy, sw, sh), 2)

        # ---- Стрелка направления ----
        cx = isx + sw // 2
        cy = isy + sh // 2
        arrow_len = min(sw, sh) // 3
        ddx, ddy = Direction.DELTA[rotation]
        end_x = cx + ddx * arrow_len
        end_y = cy + ddy * arrow_len

        # Стрелка с наконечником
        pygame.draw.line(surface, Colors.YELLOW_WARN,
                         (cx, cy), (int(end_x), int(end_y)), 2)
        # Наконечник
        perp_x, perp_y = -ddy, ddx
        head_size = max(3, arrow_len // 3)
        points = [
            (int(end_x), int(end_y)),
            (int(end_x - ddx * head_size + perp_x * head_size // 2),
             int(end_y - ddy * head_size + perp_y * head_size // 2)),
            (int(end_x - ddx * head_size - perp_x * head_size // 2),
             int(end_y - ddy * head_size - perp_y * head_size // 2)),
        ]
        pygame.draw.polygon(surface, Colors.YELLOW_WARN, points)

        # ---- Зона покрытия ЛЭП ----
        if item_type in (ItemType.POWER_POLE_SMALL, ItemType.POWER_POLE_BIG,
                         ItemType.SUBSTATION):
            from config import (
                POWER_POLE_SMALL_SUPPLY_RADIUS,
                POWER_POLE_BIG_SUPPLY_RADIUS,
                SUBSTATION_SUPPLY_RADIUS
            )
            radius_map = {
                ItemType.POWER_POLE_SMALL: POWER_POLE_SMALL_SUPPLY_RADIUS,
                ItemType.POWER_POLE_BIG: POWER_POLE_BIG_SUPPLY_RADIUS,
                ItemType.SUBSTATION: SUBSTATION_SUPPLY_RADIUS,
            }
            supply_r = radius_map.get(item_type, 3)
            pixel_r = int(supply_r * TILE_SIZE * camera.zoom)

            if pixel_r > 5:
                area_surf = pygame.Surface(
                    (pixel_r * 2, pixel_r * 2), pygame.SRCALPHA
                )
                pygame.draw.circle(area_surf, (100, 180, 255, 25),
                                   (pixel_r, pixel_r), pixel_r)
                pygame.draw.circle(area_surf, (100, 180, 255, 60),
                                   (pixel_r, pixel_r), pixel_r, 1)
                surface.blit(area_surf, (cx - pixel_r, cy - pixel_r))

        # ---- Зона добычи для буров ----
        if item_type in (ItemType.DRILL_BURNER, ItemType.DRILL_ELECTRIC):
            drill_r = 1 if item_type == ItemType.DRILL_BURNER else 2
            pixel_r = int((drill_r + 0.5) * TILE_SIZE * camera.zoom)
            if pixel_r > 5:
                area_surf = pygame.Surface(
                    (pixel_r * 2, pixel_r * 2), pygame.SRCALPHA
                )
                pygame.draw.circle(area_surf, (255, 200, 50, 20),
                                   (pixel_r, pixel_r), pixel_r)
                pygame.draw.circle(area_surf, (255, 200, 50, 50),
                                   (pixel_r, pixel_r), pixel_r, 1)
                surface.blit(area_surf, (cx - pixel_r, cy - pixel_r))

        # ---- Радиус турели ----
        if item_type in (ItemType.TURRET_GUN, ItemType.TURRET_LASER,
                         ItemType.TURRET_FLAME):
            from config import TURRET_RANGE
            turret_r = int(TURRET_RANGE * TILE_SIZE * camera.zoom)
            if turret_r > 10:
                area_surf = pygame.Surface(
                    (turret_r * 2, turret_r * 2), pygame.SRCALPHA
                )
                pygame.draw.circle(area_surf, (255, 50, 50, 15),
                                   (turret_r, turret_r), turret_r)
                pygame.draw.circle(area_surf, (255, 50, 50, 40),
                                   (turret_r, turret_r), turret_r, 1)
                surface.blit(area_surf, (cx - turret_r, cy - turret_r))

        # ---- Название и статус ----
        name = get_item_name(item_type)
        draw_text(surface, name, isx, isy - 18,
                  self.font_tiny, Colors.UI_TEXT, anchor="topleft")
        if not can_place:
            draw_text(surface, reason, isx, isy + sh + 4,
                      self.font_tiny, Colors.RED_WARN, anchor="topleft")
        else:
            draw_text(surface, "[R] Поворот", isx, isy + sh + 4,
                      self.font_tiny, Colors.UI_TEXT_DIM, anchor="topleft")
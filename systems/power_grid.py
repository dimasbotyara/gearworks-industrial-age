"""
systems/power_grid.py — Энергосеть: столбы ЛЭП, подстанции,
провисающие провода Безье, расчёт нагрузки.
"""
import math
import pygame
from config import (
    Colors, ItemType, TILE_SIZE, Direction,
    POWER_POLE_SMALL_SUPPLY_RADIUS, POWER_POLE_SMALL_WIRE_REACH,
    POWER_POLE_BIG_SUPPLY_RADIUS, POWER_POLE_BIG_WIRE_REACH,
    SUBSTATION_SUPPLY_RADIUS, SUBSTATION_WIRE_REACH,
)
from buildings.building_base import Building
from utils import distance_tile, catenary_points, tile_to_world_center


class PowerPole(Building):
    """
    Базовый столб ЛЭП. Наследуется малым, большим и подстанцией.
    Каждый столб имеет:
    - supply_radius: зона снабжения (здания получают энергию)
    - wire_reach: максимальная длина провода до другого столба
    - connections: список связанных столбов
    """

    def __init__(self, item_type, tx=0, ty=0, rotation=Direction.NORTH,
                 supply_radius=3, wire_reach=7):
        super().__init__(item_type, tx, ty, rotation)
        self.supply_radius = supply_radius
        self.wire_reach = wire_reach
        self.connections = []  # Список PowerPole
        self.max_connections = 4

        # Энергостатистика (заполняется PowerGrid)
        self.network_id = -1

    def can_connect(self, other: 'PowerPole') -> bool:
        """Может ли соединиться с другим столбом."""
        if other is self:
            return False
        if other in self.connections:
            return False
        if len(self.connections) >= self.max_connections:
            return False
        if len(other.connections) >= other.max_connections:
            return False
        dist = distance_tile(self.tx, self.ty, other.tx, other.ty)
        max_reach = min(self.wire_reach, other.wire_reach)
        return dist <= max_reach

    def connect(self, other: 'PowerPole') -> bool:
        """Соединить два столба проводом."""
        if not self.can_connect(other):
            return False
        self.connections.append(other)
        other.connections.append(self)
        return True

    def disconnect(self, other: 'PowerPole'):
        """Отсоединить."""
        if other in self.connections:
            self.connections.remove(other)
        if self in other.connections:
            other.connections.remove(self)

    def on_removed(self):
        # Отсоединяем от всех
        for pole in self.connections[:]:
            self.disconnect(pole)
        super().on_removed()

    def get_supply_tiles(self) -> list:
        """Все тайлы в зоне снабжения."""
        tiles = []
        r = self.supply_radius
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r:
                    tiles.append((self.tx + dx, self.ty + dy))
        return tiles

    def render_building(self, surface, camera):
        """Отрисовка столба (переопределяется)."""
        pass

    def render_wires(self, surface, camera):
        """Отрисовка проводов к связанным столбам."""
        my_wx, my_wy = tile_to_world_center(self.tx, self.ty)
        my_sx, my_sy = camera.world_to_screen(my_wx, my_wy)

        for other in self.connections:
            # Рисуем провод только от "меньшего" к "большему" (избегаем дублей)
            if id(self) > id(other):
                continue

            ow_x, ow_y = tile_to_world_center(other.tx, other.ty)
            o_sx, o_sy = camera.world_to_screen(ow_x, ow_y)

            # Провисающий провод
            sag = max(5, int(15 * camera.zoom))
            dist = math.sqrt((my_sx - o_sx) ** 2 + (my_sy - o_sy) ** 2)
            segments = max(6, int(dist / 20))
            points = catenary_points(
                int(my_sx), int(my_sy) - int(6 * camera.zoom),
                int(o_sx), int(o_sy) - int(6 * camera.zoom),
                sag=sag, segments=segments
            )

            if len(points) >= 2:
                wire_w = max(1, int(camera.zoom))
                # Цвет зависит от нагрузки сети
                pygame.draw.lines(surface, Colors.WIRE_ACTIVE,
                                  False, points, wire_w)

    def to_dict(self):
        d = super().to_dict()
        d['connections'] = [(p.tx, p.ty) for p in self.connections]
        return d


class SmallPowerPole(PowerPole):
    """Малый деревянный столб ЛЭП 1x1."""

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(
            ItemType.POWER_POLE_SMALL, tx, ty, rotation,
            supply_radius=POWER_POLE_SMALL_SUPPLY_RADIUS,
            wire_reach=POWER_POLE_SMALL_WIRE_REACH,
        )
        self.max_health = 60.0
        self.health = 60.0
        self.max_connections = 2

    def render_building(self, surface, camera):
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)
        isx, isy = int(sx), int(sy)

        if s < 3:
            pygame.draw.rect(surface, Colors.POWER_POLE_WOOD,
                             (isx, isy, s, s))
            return

        cx = isx + s // 2
        cy = isy + s // 2

        # Деревянный столб
        pole_w = max(1, s // 6)
        pole_h = max(4, s * 3 // 4)
        pygame.draw.rect(surface, Colors.POWER_POLE_WOOD,
                         (cx - pole_w // 2, cy - pole_h // 2,
                          pole_w, pole_h))

        # Перекладина
        cross_w = max(3, s // 2)
        cross_h = max(1, int(2 * camera.zoom))
        pygame.draw.rect(surface, Colors.POWER_POLE_WOOD,
                         (cx - cross_w // 2, cy - pole_h // 2 + 2,
                          cross_w, cross_h))

        # Изоляторы
        iso_r = max(1, int(camera.zoom))
        pygame.draw.circle(surface, Colors.ELECTRICITY_SPARK,
                           (cx - cross_w // 2 + 2,
                            cy - pole_h // 2 + 2), iso_r)
        pygame.draw.circle(surface, Colors.ELECTRICITY_SPARK,
                           (cx + cross_w // 2 - 2,
                            cy - pole_h // 2 + 2), iso_r)


class BigPowerPole(PowerPole):
    """Большой стальной столб ЛЭП 1x1. Огромная дальность провода."""

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(
            ItemType.POWER_POLE_BIG, tx, ty, rotation,
            supply_radius=POWER_POLE_BIG_SUPPLY_RADIUS,
            wire_reach=POWER_POLE_BIG_WIRE_REACH,
        )
        self.max_health = 150.0
        self.health = 150.0
        self.max_connections = 4

    def render_building(self, surface, camera):
        px = self.tx * TILE_SIZE
        py = self.ty * TILE_SIZE
        sx, sy = camera.world_to_screen(px, py)
        s = int(TILE_SIZE * camera.zoom)
        isx, isy = int(sx), int(sy)

        if s < 3:
            pygame.draw.rect(surface, Colors.POWER_POLE_STEEL,
                             (isx, isy, s, s))
            return

        cx = isx + s // 2
        cy = isy + s // 2

        # Стальная решётчатая конструкция
        pole_h = max(5, s)
        top_y = cy - pole_h // 2

        # Две ноги (трапеция)
        foot_spread = max(1, s // 3)
        pygame.draw.line(surface, Colors.POWER_POLE_STEEL,
                         (cx - foot_spread, isy + s - 2),
                         (cx - 1, top_y),
                         max(1, int(camera.zoom)))
        pygame.draw.line(surface, Colors.POWER_POLE_STEEL,
                         (cx + foot_spread, isy + s - 2),
                         (cx + 1, top_y),
                         max(1, int(camera.zoom)))

        # Перекладины
        num_cross = 3
        for i in range(num_cross):
            frac = (i + 1) / (num_cross + 1)
            cross_y = int(top_y + pole_h * frac)
            spread = int(foot_spread * (1 - frac * 0.5))
            pygame.draw.line(surface, Colors.STEEL_DARK,
                             (cx - spread, cross_y),
                             (cx + spread, cross_y),
                             max(1, int(camera.zoom)))

        # Верхняя площадка с изоляторами
        top_w = max(3, s // 2)
        pygame.draw.rect(surface, Colors.STEEL,
                         (cx - top_w // 2, top_y - 1,
                          top_w, max(2, int(2 * camera.zoom))))

        # Искры
        if s > 8:
            pygame.draw.circle(surface, Colors.ELECTRICITY_SPARK,
                               (cx, top_y - 1), max(1, int(camera.zoom)))


class Substation(PowerPole):
    """Подстанция 2x2. Гигантская зона покрытия."""

    def __init__(self, tx=0, ty=0, rotation=Direction.NORTH):
        super().__init__(
            ItemType.SUBSTATION, tx, ty, rotation,
            supply_radius=SUBSTATION_SUPPLY_RADIUS,
            wire_reach=SUBSTATION_WIRE_REACH,
        )
        self.max_health = 300.0
        self.health = 300.0
        self.max_connections = 6

    def render_building(self, surface, camera):
        rect = self.get_pixel_rect()
        sx, sy = camera.world_to_screen(rect.x, rect.y)
        sw = int(rect.w * camera.zoom)
        sh = int(rect.h * camera.zoom)
        isx, isy = int(sx), int(sy)

        if sw < 6:
            pygame.draw.rect(surface, Colors.SUBSTATION,
                             (isx, isy, sw, sh))
            return

        # Корпус трансформатора
        pygame.draw.rect(surface, Colors.STEEL_DARK,
                         (isx + 1, isy + 1, sw - 2, sh - 2))

        cx = isx + sw // 2
        cy = isy + sh // 2

        # Обмотки (круги)
        coil_r = max(3, min(sw, sh) // 4)
        pygame.draw.circle(surface, Colors.SUBSTATION, (cx, cy), coil_r)
        pygame.draw.circle(surface, Colors.STEEL, (cx, cy), coil_r, 2)

        # Изоляторы сверху
        for i in range(3):
            ix = isx + (i + 1) * sw // 4
            iy = isy + 3
            pygame.draw.rect(surface, (180, 150, 100),
                             (ix - 1, iy, 3, max(2, sh // 6)))
            pygame.draw.circle(surface, Colors.ELECTRICITY_SPARK,
                               (ix, iy), max(1, int(camera.zoom)))

        # Молния
        if sw > 16:
            bs = max(1, sw // 12)
            bx = cx - bs
            by = cy - bs * 2
            pygame.draw.polygon(surface, Colors.ELECTRICITY_SPARK, [
                (bx, by), (bx + bs * 2, by),
                (bx + bs, by + bs),
                (bx + bs * 2, by + bs),
                (bx, by + bs * 3),
                (bx + bs, by + bs * 2),
                (bx, by + bs * 2),
            ])

        # Рамка
        pygame.draw.rect(surface, Colors.SUBSTATION,
                         (isx, isy, sw, sh),
                         max(1, int(2 * camera.zoom)))


class PowerGrid:
    """
    Глобальная система энергоснабжения.
    Объединяет столбы в сети, рассчитывает баланс,
    распределяет энергию по зданиям.
    """

    def __init__(self, grid):
        self.grid = grid
        self.poles = []       # Все столбы
        self.networks = []    # Список сетей [{poles, producers, consumers, ...}]
        self._dirty = True
        self._update_timer = 0.0
        self._update_interval = 0.5
        self.infinite_power = False  # чит: бесконечная энергия

    def add_pole(self, pole: PowerPole):
        """Добавить столб и автоматически подключить к ближайшим."""
        self.poles.append(pole)
        self._auto_connect(pole)
        self._dirty = True

    def _auto_connect(self, pole: PowerPole):
        """Подключить столб к ближайшему столбу каждой сети в радиусе.

        Второй провод в ту же сеть ничего не даёт, но занимает разъём:
        три столба рядом замыкались в треугольник, и четвёртый уже не
        мог подключиться.
        """
        linked = self._component_ids(pole)
        for other in sorted(self.poles, key=lambda p: (
                (p.tx - pole.tx) ** 2 + (p.ty - pole.ty) ** 2)):
            if id(other) not in linked and pole.connect(other):
                linked = self._component_ids(pole)

    @staticmethod
    def _component_ids(pole: PowerPole) -> set:
        """id всех столбов, связанных проводами с данным (включая его)."""
        seen = {id(pole)}
        stack = [pole]
        while stack:
            for other in stack.pop().connections:
                if id(other) not in seen:
                    seen.add(id(other))
                    stack.append(other)
        return seen

    def remove_pole(self, pole: PowerPole):
        """Удалить столб."""
        # Grid.remove_building мог уже вызвать on_removed и оборвать провода,
        # поэтому берём всех, до кого столб дотягивался.
        neighbours = [
            other for other in self.poles
            if other is not pole and distance_tile(
                pole.tx, pole.ty, other.tx, other.ty
            ) <= min(pole.wire_reach, other.wire_reach)
        ]
        pole.on_removed()
        if pole in self.poles:
            self.poles.remove(pole)
        # Соседи, до которых хватает провода, соединяются напрямую.
        for other in neighbours:
            self._auto_connect(other)
        self._dirty = True

    def rebuild_networks(self):
        """
        Перестроить сети (flood fill по связям столбов).
        Каждая связная компонента = одна сеть.
        """
        self.networks.clear()
        visited = set()

        for pole in self.poles:
            if id(pole) in visited:
                continue

            # BFS
            network_poles = []
            queue = [pole]
            while queue:
                current = queue.pop(0)
                if id(current) in visited:
                    continue
                visited.add(id(current))
                network_poles.append(current)
                for connected in current.connections:
                    if id(connected) not in visited:
                        queue.append(connected)

            if network_poles:
                network = {
                    'poles': network_poles,
                    'supply_tiles': set(),
                    'total_production': 0.0,
                    'total_consumption': 0.0,
                    'satisfaction': 1.0,
                }
                # Собираем зону покрытия
                for p in network_poles:
                    p.network_id = len(self.networks)
                    for tile in p.get_supply_tiles():
                        network['supply_tiles'].add(tile)

                self.networks.append(network)

        self._dirty = False

    def update(self, dt: float):
        """Обновление энергосети."""
        self._update_timer += dt
        if self._update_timer < self._update_interval:
            return
        self._update_timer = 0.0

        if self._dirty:
            self.rebuild_networks()

        # Чит «бесконечная энергия»: каждый потребитель получает полную мощность,
        # даже без столбов и генераторов.
        if self.infinite_power:
            for building in self.grid.all_buildings:
                if building.power_consumption > 0:
                    building.powered = True
                    building.power_satisfaction = 1.0
            return

        # Рассчитываем баланс для каждой сети
        best_satisfaction = {}
        for network in self.networks:
            total_prod = 0.0
            total_cons = 0.0

            # Сканируем все здания в зоне покрытия (без двойного учёта многотайловых)
            seen_buildings = set()
            powered_buildings = []
            for tile_pos in network['supply_tiles']:
                building = self.grid.get_building_at(tile_pos[0], tile_pos[1])
                if building is None:
                    continue
                if id(building) in seen_buildings:
                    continue
                seen_buildings.add(id(building))

                if building.power_production > 0:
                    # Производитель
                    prod = getattr(building, 'current_output',
                                   building.power_production)
                    total_prod += prod
                if building.power_consumption > 0:
                    total_cons += building.power_consumption
                    powered_buildings.append(building)

            network['total_production'] = total_prod
            network['total_consumption'] = total_cons

            # Удовлетворённость (0..1)
            if total_cons > 0:
                satisfaction = min(1.0, total_prod / total_cons)
            else:
                satisfaction = 1.0
            network['satisfaction'] = satisfaction

            # Применяем лучшую удовлетворённость при пересечении зон сетей
            for building in powered_buildings:
                prev = best_satisfaction.get(id(building))
                if prev is None or satisfaction > prev[1]:
                    best_satisfaction[id(building)] = (building, satisfaction)

        for building, satisfaction in best_satisfaction.values():
            building.powered = True
            building.power_satisfaction = satisfaction

        # Здания вне сети — обесточены
        for building in self.grid.all_buildings:
            if building.power_consumption > 0 and id(building) not in best_satisfaction:
                building.powered = False
                building.power_satisfaction = 0.0

    def is_powered(self, tx: int, ty: int) -> bool:
        """Запитана ли клетка."""
        if self.infinite_power:
            return True
        for network in self.networks:
            if (tx, ty) in network['supply_tiles']:
                return True
        return False

    def get_network_stats(self) -> list:
        """Статистика сетей для HUD."""
        stats = []
        for i, net in enumerate(self.networks):
            stats.append({
                'id': i,
                'production': net['total_production'],
                'consumption': net['total_consumption'],
                'satisfaction': net['satisfaction'],
                'poles': len(net['poles']),
            })
        return stats

    def render(self, surface, camera, show_areas=False):
        """Отрисовка проводов и опциональных зон покрытия."""
        # Провода
        for pole in self.poles:
            if camera.is_rect_visible(
                    pole.tx * TILE_SIZE - pole.wire_reach * TILE_SIZE,
                    pole.ty * TILE_SIZE - pole.wire_reach * TILE_SIZE,
                    pole.wire_reach * TILE_SIZE * 2,
                    pole.wire_reach * TILE_SIZE * 2):
                pole.render_wires(surface, camera)

        # Зоны покрытия (если включено в настройках)
        if show_areas:
            for pole in self.poles:
                self._render_supply_area(surface, camera, pole)

    def _render_supply_area(self, surface, camera, pole):
        """Отрисовка зоны снабжения столба."""
        cx, cy = tile_to_world_center(pole.tx, pole.ty)
        sx, sy = camera.world_to_screen(cx, cy)
        sr = int(pole.supply_radius * TILE_SIZE * camera.zoom)

        if sr < 3:
            return

        area_surf = pygame.Surface((sr * 2, sr * 2), pygame.SRCALPHA)
        pygame.draw.circle(area_surf, (100, 180, 220, 25),
                           (sr, sr), sr)
        pygame.draw.circle(area_surf, (100, 180, 220, 60),
                           (sr, sr), sr, 1)
        surface.blit(area_surf, (int(sx) - sr, int(sy) - sr))

    def to_dict(self) -> dict:
        connections = []
        visited = set()
        for pole in self.poles:
            for other in pole.connections:
                key = (min(id(pole), id(other)), max(id(pole), id(other)))
                if key not in visited:
                    visited.add(key)
                    connections.append({
                        'from': (pole.tx, pole.ty),
                        'to': (other.tx, other.ty),
                    })
        return {'connections': connections}

    def load_connections(self, data: dict):
        """Восстановить связи после загрузки."""
        pole_map = {}
        for pole in self.poles:
            pole_map[(pole.tx, pole.ty)] = pole

        if not isinstance(data, dict):
            self._dirty = True
            return
        connections = data.get('connections', [])
        if not isinstance(connections, (list, tuple)):
            self._dirty = True
            return
        def _pos(value):
            if not isinstance(value, (list, tuple)) or len(value) != 2:
                return None
            coords = []
            for component in value:
                if isinstance(component, bool):
                    return None
                if isinstance(component, int):
                    coords.append(component)
                elif isinstance(component, float) and component.is_integer():
                    coords.append(int(component))
                elif isinstance(component, str):
                    try:
                        coords.append(int(component.strip(), 10))
                    except ValueError:
                        return None
                else:
                    return None
            return tuple(coords)

        for conn in connections:
            if not isinstance(conn, dict):
                continue
            from_pos = _pos(conn.get('from'))
            to_pos = _pos(conn.get('to'))
            if from_pos is None or to_pos is None:
                continue
            p1 = pole_map.get(from_pos)
            p2 = pole_map.get(to_pos)
            if p1 and p2:
                p1.connect(p2)
        self._dirty = True
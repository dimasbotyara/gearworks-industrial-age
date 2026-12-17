"""
world/grid.py — Глобальная сетка мира.
Главный интерфейс для работы с тайлами, чанками и зданиями.
Оптимизирован: чанки хранятся в dict, активируются по дистанции от игрока.
"""
import pygame
from config import (
    TILE_SIZE, CHUNK_SIZE, CHUNK_PIXEL_SIZE, WORLD_SIZE_CHUNKS,
    WORLD_SIZE_TILES, TileType, Colors, BUILDING_SIZES
)
from world.chunk import Chunk
from world.tile import Tile
from utils import tile_to_chunk, chunk_to_tile, world_to_tile


class Grid:
    """
    Мировая сетка. Хранит все чанки, предоставляет единый API
    для доступа к тайлам, установки/сноса зданий.

    chunks: dict {(cx, cy): Chunk}
    buildings_map: dict {(tx, ty): Building} — для всех тайлов под зданием
    """

    def __init__(self, settings: dict = None):
        self.settings = settings or {}
        self.chunks: dict = {}

        # Быстрый доступ: (tx, ty) -> Building
        self.buildings_map: dict = {}

        # Все здания в мире (список)
        self.all_buildings: list = []

        # Все деревья
        self.all_trees: list = []

        # Активные чанки (обновляются каждый тик)
        self.active_chunks: list = []

        # Render distance (в чанках от игрока)
        self.render_distance = settings.get('render_distance', 3)

        # Параметры отображения
        self.show_grid = settings.get('show_grid', True)
        self.show_pollution = settings.get('show_pollution', True)
        self.low_quality = settings.get('low_quality_mode', False)

        # Соседние чанки для диффузии загрязнения
        self._neighbor_cache: dict = {}
        self._neighbor_dirty = True

    # =========================================================
    # ДОСТУП К ЧАНКАМ
    # =========================================================
    def get_chunk(self, cx: int, cy: int) -> Chunk:
        """Получить чанк (создать если нет)."""
        key = (cx, cy)
        if key not in self.chunks:
            chunk = Chunk(cx, cy)
            self.chunks[key] = chunk
        return self.chunks[key]

    def get_chunk_at_tile(self, tx: int, ty: int) -> Chunk:
        """Получить чанк по координатам тайла."""
        cx, cy = tile_to_chunk(tx, ty)
        return self.get_chunk(cx, cy)

    def chunk_exists(self, cx: int, cy: int) -> bool:
        return (cx, cy) in self.chunks

    # =========================================================
    # ДОСТУП К ТАЙЛАМ
    # =========================================================
    def get_tile(self, tx: int, ty: int) -> Tile:
        """Получить тайл по его координатам."""
        if not self.is_valid_tile(tx, ty):
            return None
        cx, cy = tile_to_chunk(tx, ty)
        chunk = self.get_chunk(cx, cy)
        lx = tx - cx * CHUNK_SIZE
        ly = ty - cy * CHUNK_SIZE
        return chunk.get_tile(lx, ly)

    def get_tile_at_world(self, wx: float, wy: float) -> Tile:
        """Получить тайл по мировым пиксельным координатам."""
        tx = int(wx // TILE_SIZE)
        ty = int(wy // TILE_SIZE)
        return self.get_tile(tx, ty)

    def is_valid_tile(self, tx: int, ty: int) -> bool:
        """Проверить, что координаты тайла в пределах мира."""
        return 0 <= tx < WORLD_SIZE_TILES and 0 <= ty < WORLD_SIZE_TILES

    def is_passable(self, tx: int, ty: int) -> bool:
        """Проходима ли клетка для игрока."""
        tile = self.get_tile(tx, ty)
        if tile is None:
            return False
        return tile.is_passable()

    def is_passable_for_biter(self, tx: int, ty: int) -> bool:
        """Проходима ли клетка для кусак."""
        tile = self.get_tile(tx, ty)
        if tile is None:
            return False
        return tile.is_passable_for_biter()

    def set_tile_type(self, tx: int, ty: int, tile_type: int,
                      resource_amount: int = 0):
        """Установить тип тайла."""
        if not self.is_valid_tile(tx, ty):
            return
        cx, cy = tile_to_chunk(tx, ty)
        chunk = self.get_chunk(cx, cy)
        lx = tx - cx * CHUNK_SIZE
        ly = ty - cy * CHUNK_SIZE
        chunk.set_tile_type(lx, ly, tile_type, resource_amount)

    # =========================================================
    # ЗДАНИЯ
    # =========================================================
    def can_place_building(self, tx: int, ty: int,
                           item_type: str, rotation: int = 0) -> tuple:
        """
        Проверить, можно ли поставить здание с данным типом.
        Возвращает (can_place: bool, reason: str)
        """
        size = BUILDING_SIZES.get(item_type, (1, 1))
        w, h = size
        # Учитываем поворот
        if rotation in (1, 3):
            w, h = h, w

        for dy in range(h):
            for dx in range(w):
                ttx, tty = tx + dx, ty + dy
                if not self.is_valid_tile(ttx, tty):
                    return False, "Выход за границы карты"
                tile = self.get_tile(ttx, tty)
                if tile is None:
                    return False, "Ошибка карты"
                if tile.is_water:
                    # Водяной насос — исключение (ставится на воду)
                    from config import ItemType
                    if item_type != ItemType.WATER_PUMP:
                        return False, "Нельзя строить на воде"
                if (ttx, tty) in self.buildings_map:
                    return False, "Место занято другим зданием"

        # Специальные условия
        from config import ItemType
        if item_type == ItemType.WATER_PUMP:
            tile = self.get_tile(tx, ty)
            if tile and not tile.is_water:
                return False, "Насос ставится только на воду"
        if item_type == ItemType.PUMPJACK:
            tile = self.get_tile(tx, ty)
            if tile and tile.tile_type != TileType.OIL:
                return False, "Нефтевышка ставится только на нефть"

        return True, "OK"

    def place_building(self, building, tx: int, ty: int) -> bool:
        """
        Разместить здание на сетке.
        building — объект здания (Building subclass).
        tx, ty — левый верхний угол.
        """
        can, reason = self.can_place_building(tx, ty, building.item_type,
                                               building.rotation)
        if not can:
            return False

        building.tx = tx
        building.ty = ty
        w, h = building.get_size()

        for dy in range(h):
            for dx in range(w):
                ttx, tty = tx + dx, ty + dy
                tile = self.get_tile(ttx, tty)
                if tile:
                    tile.building = building
                self.buildings_map[(ttx, tty)] = building
                # Регистрируем здание в чанке
                cx, cy = tile_to_chunk(ttx, tty)
                chunk = self.get_chunk(cx, cy)
                chunk.add_building(building)

        self.all_buildings.append(building)
        self._neighbor_dirty = True
        return True

    def remove_building(self, tx: int, ty: int) -> object:
        """
        Снести здание в точке (tx, ty).
        Возвращает объект здания или None.
        """
        building = self.buildings_map.get((tx, ty))
        if building is None:
            return None

        bx, by = building.tx, building.ty
        w, h = building.get_size()

        for dy in range(h):
            for dx in range(w):
                ttx, tty = bx + dx, by + dy
                tile = self.get_tile(ttx, tty)
                if tile:
                    tile.building = None
                self.buildings_map.pop((ttx, tty), None)
                cx, cy = tile_to_chunk(ttx, tty)
                if (cx, cy) in self.chunks:
                    self.chunks[(cx, cy)].remove_building(building)

        if building in self.all_buildings:
            self.all_buildings.remove(building)

        building.on_removed()
        self._neighbor_dirty = True
        return building

    def get_building_at(self, tx: int, ty: int):
        """Получить здание по координатам тайла."""
        return self.buildings_map.get((tx, ty))

    def get_building_at_world(self, wx: float, wy: float):
        """Получить здание по мировым координатам."""
        tx = int(wx // TILE_SIZE)
        ty = int(wy // TILE_SIZE)
        return self.get_building_at(tx, ty)

    # =========================================================
    # ЗАГРЯЗНЕНИЕ
    # =========================================================
    def add_pollution(self, tx: int, ty: int, amount: float):
        """Добавить загрязнение на тайл."""
        if not self.is_valid_tile(tx, ty):
            return
        cx, cy = tile_to_chunk(tx, ty)
        chunk = self.get_chunk(cx, cy)
        lx = tx - cx * CHUNK_SIZE
        ly = ty - cy * CHUNK_SIZE
        chunk.add_pollution(lx, ly, amount)

    def get_pollution_at(self, tx: int, ty: int) -> float:
        """Получить уровень загрязнения тайла."""
        tile = self.get_tile(tx, ty)
        return tile.pollution if tile else 0.0

    def get_most_polluted_chunk(self) -> tuple:
        """Найти чанк с наибольшим загрязнением (для ИИ кусак)."""
        best_chunk = None
        best_val = 0.0
        for key, chunk in self.chunks.items():
            if chunk.total_pollution > best_val:
                best_val = chunk.total_pollution
                best_chunk = chunk
        return best_chunk

    # =========================================================
    # ДЕРЕВЬЯ
    # =========================================================
    def add_tree(self, tree):
        self.all_trees.append(tree)
        cx, cy = tile_to_chunk(int(tree.wx // TILE_SIZE),
                                int(tree.wy // TILE_SIZE))
        if self.chunk_exists(cx, cy):
            self.chunks[(cx, cy)].add_tree(tree)

    def remove_tree(self, tree):
        if tree in self.all_trees:
            self.all_trees.remove(tree)
        cx, cy = tile_to_chunk(int(tree.wx // TILE_SIZE),
                                int(tree.wy // TILE_SIZE))
        if (cx, cy) in self.chunks:
            self.chunks[(cx, cy)].remove_tree(tree)

    # =========================================================
    # ОБНОВЛЕНИЕ
    # =========================================================
    def update_active_chunks(self, player_tx: int, player_ty: int):
        """
        Обновить список активных чанков на основе позиции игрока.
        Только активные чанки обновляются каждый кадр.
        """
        player_cx, player_cy = tile_to_chunk(player_tx, player_ty)
        rd = self.render_distance + 1  # +1 чтобы обновлять чуть больше чем видно

        new_active = []
        for dx in range(-rd, rd + 1):
            for dy in range(-rd, rd + 1):
                cx, cy = player_cx + dx, player_cy + dy
                if (0 <= cx < WORLD_SIZE_CHUNKS and
                        0 <= cy < WORLD_SIZE_CHUNKS):
                    chunk = self.get_chunk(cx, cy)
                    chunk.is_active = True
                    new_active.append(chunk)

        # Деактивируем старые
        for chunk in self.active_chunks:
            if chunk not in new_active:
                chunk.is_active = False

        self.active_chunks = new_active
        self._rebuild_neighbor_cache()

    def _rebuild_neighbor_cache(self):
        """Перестроить кэш соседних чанков для диффузии загрязнения."""
        if not self._neighbor_dirty:
            return
        self._neighbor_cache = {}
        for key, chunk in self.chunks.items():
            self._neighbor_cache[key] = chunk
        self._neighbor_dirty = False

    def update(self, dt: float, player_tx: int, player_ty: int):
        """Главное обновление сетки."""
        self.update_active_chunks(player_tx, player_ty)

        for chunk in self.active_chunks:
            chunk.update(dt, self._neighbor_cache)

    # =========================================================
    # РЕНДЕР
    # =========================================================
    # Бюджет обновления уже отрисованных чанков. Пустые поверхности,
    # появившиеся после быстрого зума, строятся все сразу: иначе на экране
    # появлялись коричневые заглушки и видимые чанки моргали.
    REBUILD_BUDGET_PER_FRAME = 8

    def render(self, surface: pygame.Surface, camera):
        """Отрисовать все видимые чанки без мигания при зуме."""
        min_cx, min_cy, max_cx, max_cy = camera.get_visible_chunk_range()
        visible_chunks = []
        for cy in range(min_cy, max_cy):
            for cx in range(min_cx, max_cx):
                if 0 <= cx < WORLD_SIZE_CHUNKS and 0 <= cy < WORLD_SIZE_CHUNKS:
                    visible_chunks.append(self.get_chunk(cx, cy))

        # Старые поверхности можно обновлять порциями. Но если чанк ещё ни
        # разу не был построен, откладывать его нельзя: заглушка заметна при
        # каждом резком отдалении. Поэтому резервируем бюджет под все такие
        # чанки, а обычные dirty-обновления по-прежнему ограничены.
        missing_surfaces = sum(
            1 for chunk in visible_chunks if chunk._surface is None
        )
        budget = self.REBUILD_BUDGET_PER_FRAME + missing_surfaces

        for chunk in visible_chunks:
            needs_rebuild = chunk._dirty or chunk._surface is None
            allow = budget > 0
            if needs_rebuild and allow:
                budget -= 1
            chunk.render(
                surface, camera,
                show_grid=self.show_grid,
                show_pollution=self.show_pollution,
                low_quality=self.low_quality,
                grid=self,
                allow_rebuild=allow,
            )

    # =========================================================
    # СЕРИАЛИЗАЦИЯ
    # =========================================================
    def to_dict(self) -> dict:
        """Сериализация всей сетки."""
        chunks_data = {}
        for key, chunk in self.chunks.items():
            # Сохраняем только чанки с нестандартным содержимым
            chunk_dict = chunk.to_dict()
            if chunk_dict.get('tiles'):
                chunks_data[f"{key[0]},{key[1]}"] = chunk_dict
        return {'chunks': chunks_data}

    def load_from_dict(self, data: dict):
        """Загрузить состояние сетки из словаря."""
        for key_str, chunk_data in data.get('chunks', {}).items():
            cx, cy = map(int, key_str.split(','))
            chunk = Chunk.from_dict(chunk_data)
            self.chunks[(cx, cy)] = chunk
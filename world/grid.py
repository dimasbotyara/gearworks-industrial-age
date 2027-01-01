"""
world/grid.py — Глобальная сетка мира.
Главный интерфейс для работы с тайлами, чанками и зданиями.
Оптимизирован: чанки хранятся в dict, активируются по дистанции от игрока.
"""
import time
from collections import OrderedDict

import pygame
from config import (
    TILE_SIZE, CHUNK_SIZE, CHUNK_PIXEL_SIZE, WORLD_SIZE_CHUNKS,
    WORLD_SIZE_TILES, TileType, Colors, PLACEABLE_SIZES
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

        # Physical organic colony cores use a separate index: they block
        # players and construction without pretending to be player buildings.
        self.parasite_structures_map: dict = {}
        self.parasite_structures: list = []

        # Sparse index for the minimap and slow biomass recovery. Never scan
        # the million-tile world just to find the few infected cells.
        self.biomass_tiles: set[tuple[int, int]] = set()

        # Все здания в мире (список)
        self.all_buildings: list = []

        # Все деревья
        self.all_trees: list = []

        # Активные чанки (обновляются каждый тик)
        self.active_chunks: list = []

        # Render distance (в чанках от игрока)
        self.render_distance = self.settings.get('render_distance', 3)

        # Параметры отображения
        self.last_rebuilds = 0
        self.last_composites = 0
        self.last_prefetched = 0
        self.show_grid = self.settings.get('show_grid', True)
        self.show_pollution = self.settings.get('show_pollution', True)
        self.low_quality = self.settings.get('low_quality_mode', False)

        # Соседние чанки для диффузии загрязнения
        self._neighbor_cache: dict = {}
        self._neighbor_dirty = True

        # Gradually cache a one-screen halo around the viewport. This avoids
        # a burst of hundreds of tile redraws when zooming out, while keeping
        # the next ring of terrain ready in the background.
        self._prefetch_key = None
        self._prefetch_queue: list[tuple[int, int]] = []
        self._prefetch_cursor = 0
        # Pixel surfaces are kept under a world-wide budget, rather than
        # retaining a full 1 MiB terrain image for every visited chunk.
        self._render_cache_lru = OrderedDict()
        self._render_cache_bytes = 0

    # =========================================================
    # ДОСТУП К ЧАНКАМ
    # =========================================================
    def invalidate_render_cache(self):
        """Перестроить кэш отрисовки всех загруженных чанков.

        Нужно при смене визуальных настроек (низкое качество, сетка,
        загрязнение): иначе уже построенные чанки продолжают показывать
        старую картинку до первого изменения тайла.
        """
        for chunk in self.chunks.values():
            chunk.mark_dirty()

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
        """Проходима ли клетка для игрока (здания и ядра колоний solid)."""
        tile = self.get_tile(tx, ty)
        if tile is None:
            return False
        return (tile.is_passable() and
                (tx, ty) not in self.parasite_structures_map)

    def is_passable_for_biter(self, tx: int, ty: int) -> bool:
        """Проходима ли клетка для мицелидов.

        Player buildings are obstacles for pathing and can therefore be
        attacked instead of silently walked through. Colony cores are left
        passable to their own spawnlings so they cannot deadlock in a pod.
        """
        tile = self.get_tile(tx, ty)
        if tile is None:
            return False
        return tile.is_passable_for_biter() and tile.building is None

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
    # БИОМАССА И ОРГАНИЧЕСКИЕ СТРУКТУРЫ
    # =========================================================
    def set_biomass(self, tx: int, ty: int, amount: float) -> bool:
        """Set living biomass and invalidate only its owning chunk."""
        tile = self.get_tile(tx, ty)
        if tile is None:
            return False
        changed = tile.set_biomass(amount)
        if not changed:
            return False
        key = (tx, ty)
        if tile.biomass > 0.001:
            self.biomass_tiles.add(key)
        else:
            self.biomass_tiles.discard(key)
        self.get_chunk_at_tile(tx, ty).mark_dirty()
        return True

    def get_biomass_at(self, tx: int, ty: int) -> float:
        tile = self.get_tile(tx, ty)
        return getattr(tile, 'biomass', 0.0) if tile else 0.0

    def iter_biomass_tiles(self):
        for tx, ty in tuple(self.biomass_tiles):
            tile = self.get_tile(tx, ty)
            if tile is not None and getattr(tile, 'biomass', 0.0) > 0.001:
                yield tx, ty, tile.biomass
            else:
                self.biomass_tiles.discard((tx, ty))

    def replace_biomass_snapshot(self, cells) -> int:
        """Apply an authoritative sparse biomass snapshot.

        Biomass is transient terrain state rather than a colony-radius
        approximation.  Replacing the sparse index (instead of merely adding
        cells) removes land that is already reclaiming on the host as well.
        This keeps joining and long-running multiplayer clients visually and
        mechanically in step with the authoritative world.
        """
        incoming = {}
        for cell in cells or ():
            if not isinstance(cell, (list, tuple)) or len(cell) < 3:
                continue
            try:
                tx, ty = int(cell[0]), int(cell[1])
                amount = max(0.0, min(1.0, float(cell[2])))
            except (TypeError, ValueError):
                continue
            if self.is_valid_tile(tx, ty) and amount > 0.001:
                incoming[(tx, ty)] = amount

        for tx, ty in tuple(self.biomass_tiles):
            if (tx, ty) not in incoming:
                self.set_biomass(tx, ty, 0.0)
        for (tx, ty), amount in incoming.items():
            self.set_biomass(tx, ty, amount)
        return len(incoming)

    def sync_biomass_from_grid_data(self, data: dict) -> bool:
        """Extract biomass from a serialized grid without replacing terrain.

        A multiplayer world is generated from the host seed, so replacing its
        whole grid during connection would discard local runtime structures.
        This helper pulls out only the host-owned biomass cells.  Older world
        snapshots without a biomass field are deliberately ignored.
        """
        if not isinstance(data, dict):
            return False
        # New snapshots provide an explicit sparse list even when the host has
        # no biomass at all. That makes an empty list authoritative rather
        # than indistinguishable from an old pre-biomass save.
        if 'biomass' in data:
            self.replace_biomass_snapshot(data.get('biomass', []))
            return True

        # Older saves encoded the state only inside changed tile records.
        cells = []
        found_biomass_field = False
        chunks = data.get('chunks', {})
        if not isinstance(chunks, dict):
            return False
        for chunk_data in chunks.values():
            if not isinstance(chunk_data, dict):
                continue
            for tile_data in chunk_data.get('tiles', []):
                if not isinstance(tile_data, dict) or 'biomass' not in tile_data:
                    continue
                found_biomass_field = True
                cells.append((
                    tile_data.get('tx'), tile_data.get('ty'),
                    tile_data.get('biomass', 0.0),
                ))
        if not found_biomass_field:
            return False
        self.replace_biomass_snapshot(cells)
        return True

    def register_parasite_structure(self, structure) -> set:
        """Register physical colony-core tiles as collidable world solids."""
        self.unregister_parasite_structure(structure)
        registered = set()
        for tx, ty in structure.get_structure_tiles():
            tile = self.get_tile(tx, ty)
            if tile is None or tile.is_water or tile.building is not None:
                continue
            owner = self.parasite_structures_map.get((tx, ty))
            if owner is not None and owner is not structure:
                continue
            self.parasite_structures_map[(tx, ty)] = structure
            registered.add((tx, ty))
        structure._registered_tiles = registered
        if structure not in self.parasite_structures:
            self.parasite_structures.append(structure)
        return registered

    def unregister_parasite_structure(self, structure) -> None:
        for key in tuple(getattr(structure, '_registered_tiles', set())):
            if self.parasite_structures_map.get(key) is structure:
                self.parasite_structures_map.pop(key, None)
        structure._registered_tiles = set()
        if structure in self.parasite_structures:
            self.parasite_structures.remove(structure)

    def clear_parasite_structures(self) -> None:
        self.parasite_structures_map.clear()
        self.parasite_structures.clear()

    def get_parasite_structure_at(self, tx: int, ty: int):
        return self.parasite_structures_map.get((tx, ty))

    # =========================================================
    # ЗДАНИЯ
    # =========================================================
    def can_place_building(self, tx: int, ty: int,
                           item_type: str, rotation: int = 0) -> tuple:
        """
        Проверить, можно ли поставить здание с данным типом.
        Возвращает (can_place: bool, reason: str)
        """
        size = PLACEABLE_SIZES.get(item_type, (1, 1))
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
                if (ttx, tty) in self.parasite_structures_map:
                    return False, "Место занято органическим сооружением колонии"

        # Специальные условия
        from config import ItemType
        if item_type == ItemType.WATER_PUMP:
            tile = self.get_tile(tx, ty)
            if tile and not tile.is_water:
                return False, "Насос ставится только на воду"
        if item_type == ItemType.PUMPJACK:
            has_oil = False
            for dy in range(h):
                for dx in range(w):
                    tile = self.get_tile(tx + dx, ty + dy)
                    if tile and tile.tile_type == TileType.OIL:
                        has_oil = True
                        break
                if has_oil:
                    break
            if not has_oil:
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
        """Найти чанк с наибольшим загрязнением (для ИИ мицелидов)."""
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

    def get_trees_near(self, wx: float, wy: float, radius: float = 0.0):
        """Деревья из ближних чанков (для коллизий игрока и пуль).

        Возвращает деревья чанка и его соседей: чанк — 512 пикселей, поэтому
        окрестности в один чанк гарантированно покрывают радиус роста игрока
        и радиус ствола любого дерева.
        """
        cx = int(wx // CHUNK_PIXEL_SIZE)
        cy = int(wy // CHUNK_PIXEL_SIZE)
        chunks = self.chunks
        span = 1
        if radius > CHUNK_PIXEL_SIZE:
            span += int(radius // CHUNK_PIXEL_SIZE)
        result = []
        for dcx in range(-span, span + 1):
            for dcy in range(-span, span + 1):
                chunk = chunks.get((cx + dcx, cy + dcy))
                if chunk is not None and chunk.trees:
                    result.extend(chunk.trees)
        return result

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
    # Visible surfaces are rebuilt incrementally; a short-lived flat fallback
    # is cheaper than freezing the entire frame after a large zoom-out.
    REBUILD_BUDGET_PER_FRAME = 8
    # Бюджет времени на фоновую достройку гало: один чанк с плотной рудой
    # стоит несколько миллисекунд, поэтому офскрин-чанки достраиваются не
    # дольше этого лимита за кадр (видимые — по счётчику выше).
    REBUILD_TIME_BUDGET = 0.006
    PREFETCH_BUDGET_PER_FRAME = 1
    RENDER_CACHE_BYTES_LIMIT = 384 * 1024 * 1024
    # A polluted chunk can need both the base and a composited surface.
    PREFETCH_RESERVE_BYTES = CHUNK_PIXEL_SIZE * CHUNK_PIXEL_SIZE * 8

    def _track_render_cache(self, chunk):
        size = chunk.render_cache_bytes()
        old_size = self._render_cache_lru.pop(chunk, 0)
        self._render_cache_bytes += size - old_size
        if size:
            self._render_cache_lru[chunk] = size

    def _evict_render_cache(self, visible):
        # Never evict visible chunks: an unusually large viewport may exceed
        # the budget, but should not endlessly rebuild or lose visual detail.
        for chunk in list(self._render_cache_lru):
            if self._render_cache_bytes <= self.RENDER_CACHE_BYTES_LIMIT:
                break
            if chunk in visible:
                continue
            self._render_cache_bytes -= self._render_cache_lru.pop(chunk)
            chunk.release_render_cache()

    def render(self, surface: pygame.Surface, camera):
        """Draw visible chunks and incrementally cache a one-screen halo."""
        self.last_rebuilds = 0
        self.last_composites = 0
        self.last_prefetched = 0
        min_cx, min_cy, max_cx, max_cy = camera.get_visible_chunk_range()
        visible_chunks = []
        for cy in range(min_cy, max_cy):
            for cx in range(min_cx, max_cx):
                if 0 <= cx < WORLD_SIZE_CHUNKS and 0 <= cy < WORLD_SIZE_CHUNKS:
                    visible_chunks.append(self.get_chunk(cx, cy))

        # Prioritize chunks nearest the camera so a zoom-out fills the central
        # view first rather than spending its rebuild budget in a corner.
        visible_chunks.sort(key=lambda chunk:
            (chunk.world_x + CHUNK_PIXEL_SIZE / 2 - camera.x) ** 2 +
            (chunk.world_y + CHUNK_PIXEL_SIZE / 2 - camera.y) ** 2
        )
        budget = self.REBUILD_BUDGET_PER_FRAME
        for chunk in visible_chunks:
            # Дешёвая пересборка тинта загрязнения бюджет не тратит — она не
            # рисует рельеф. Бюджет нужен только для дорогих перестроек.
            expensive = chunk.needs_base_rebuild(self.show_grid, self.low_quality)
            needs_rebuild = chunk._dirty or chunk._surface is None
            if expensive:
                allow = budget > 0
                if allow:
                    budget -= 1
                    self.last_rebuilds += 1
            else:
                allow = True
                if needs_rebuild:
                    self.last_composites += 1
            chunk.render(
                surface, camera,
                show_grid=self.show_grid,
                show_pollution=self.show_pollution,
                low_quality=self.low_quality,
                grid=self,
                allow_rebuild=allow,
            )
            self._track_render_cache(chunk)

        visible_set = set(visible_chunks)
        self._evict_render_cache(visible_set)

        # Build one nearby off-screen chunk per frame. The halo is one viewport
        # wide on every side (roughly a 3x3-screen cached neighborhood), but
        # remains lazy and never competes with visible chunks for their budget.
        view_key = (min_cx, min_cy, max_cx, max_cy)
        if view_key != self._prefetch_key:
            self._prefetch_key = view_key
            margin_x = max(1, max_cx - min_cx)
            margin_y = max(1, max_cy - min_cy)
            candidates = []
            for cy in range(max(0, min_cy - margin_y),
                            min(WORLD_SIZE_CHUNKS, max_cy + margin_y)):
                for cx in range(max(0, min_cx - margin_x),
                                min(WORLD_SIZE_CHUNKS, max_cx + margin_x)):
                    if min_cx <= cx < max_cx and min_cy <= cy < max_cy:
                        continue
                    chunk = self.get_chunk(cx, cy)
                    if chunk._dirty or chunk._surface is None:
                        distance = ((chunk.world_x + CHUNK_PIXEL_SIZE / 2 - camera.x) ** 2 +
                                    (chunk.world_y + CHUNK_PIXEL_SIZE / 2 - camera.y) ** 2)
                        candidates.append((distance, cx, cy))
            candidates.sort()
            self._prefetch_queue = [(cx, cy) for _, cx, cy in candidates]
            self._prefetch_cursor = 0

        # Фоновая достройка гало не должна отнимать кадровое время: один
        # плотный рудный чанк может стоить несколько миллисекунд.
        deadline = time.perf_counter() + self.REBUILD_TIME_BUDGET
        prefetched = 0
        while (prefetched < self.PREFETCH_BUDGET_PER_FRAME and
               self._prefetch_cursor < len(self._prefetch_queue) and
               time.perf_counter() < deadline):
            cx, cy = self._prefetch_queue[self._prefetch_cursor]
            chunk = self.get_chunk(cx, cy)
            if chunk._dirty or chunk._surface is None:
                # Do not keep prefetching and evicting the same halo forever
                # once the budget is full. Visible chunks always take priority.
                if (self._render_cache_bytes + self.PREFETCH_RESERVE_BYTES >
                        self.RENDER_CACHE_BYTES_LIMIT):
                    break
                chunk._rebuild_surface(
                    self.show_grid, self.show_pollution, self.low_quality, self
                )
                chunk._dirty = False
                self._track_render_cache(chunk)
                self._evict_render_cache(visible_set)
                self.last_prefetched += 1
                prefetched += 1
            self._prefetch_cursor += 1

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
        return {
            'chunks': chunks_data,
            # Explicit sparse state lets a multiplayer join distinguish an
            # empty host territory from an older save with no biomass field.
            'biomass': [
                [tx, ty, round(strength, 3)]
                for tx, ty, strength in self.iter_biomass_tiles()
            ],
        }

    def load_from_dict(self, data: dict):
        """Загрузить состояние сетки из словаря."""
        if not isinstance(data, dict):
            data = {}
        self.chunks.clear()
        self._render_cache_lru.clear()
        self._render_cache_bytes = 0
        self._prefetch_key = None
        self._prefetch_queue = []
        self._prefetch_cursor = 0
        self.buildings_map.clear()
        self.all_buildings.clear()
        self.all_trees.clear()
        self.clear_parasite_structures()
        self.biomass_tiles.clear()
        self._neighbor_dirty = True
        chunks = data.get('chunks', {})
        if not isinstance(chunks, dict):
            chunks = {}
        for key_str, chunk_data in chunks.items():
            if not isinstance(chunk_data, dict):
                continue
            try:
                cx, cy = map(int, str(key_str).split(','))
            except (TypeError, ValueError):
                # Битый ключ чанка не должен ронять загрузку остальных.
                continue
            try:
                chunk = Chunk.from_dict(chunk_data, cx=cx, cy=cy)
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            self.chunks[(cx, cy)] = chunk
            for row in chunk.tiles:
                for tile in row:
                    if getattr(tile, 'biomass', 0.0) > 0.001:
                        self.biomass_tiles.add((tile.tx, tile.ty))
        # Version-3 grid saves include an explicit sparse list; it is exact
        # even when all biomass has just reclaimed. Older saves retain the
        # tile-record fallback populated above.
        if isinstance(data, dict) and 'biomass' in data:
            self.replace_biomass_snapshot(data.get('biomass', []))

"""
world/world_gen.py — Процедурная генерация мира.
Жилы ресурсов через шум Перлина, вода с глубиной, леса, колонии мицелидов.
"""
import logging
import math
import random
import time
from config import (
    TileType, BiomeType, CHUNK_SIZE, WORLD_SIZE_TILES, WORLD_SIZE_CHUNKS,
    WORLD_GEN, Colors, TILE_SIZE, TREE_WORLD_STUMP_CHANCE, COLONY_LEVELS,
    SOLID_ORES
)
from core.console import log_success
from world.grid import Grid
from utils import NUMPY_VERSION, SimpleNoise, numpy_noise2d


logger = logging.getLogger("gearworks.worldgen")


class WorldGenerator:
    def __init__(self, seed: int = None):
        self.seed = seed if seed is not None else random.randint(0, 999999)
        random.seed(self.seed)
        self.noise = SimpleNoise(self.seed)
        self.rng = random.Random(self.seed)

        center = WORLD_SIZE_TILES // 2
        self.spawn_x = center
        self.spawn_y = center
        self.spawn_clear_radius = 30
        # Клетки, куда залежам нельзя (деревья, ядра колоний).
        self._blocked_tiles = frozenset()

        # Один маленький редкий зелёный оазис на карту. Центр и размер
        # зависят от seed, поэтому мультиплеер и сохранения видят ту же
        # зону, а рядом со стартом она не появляется.
        self.green_biome_center = self._choose_green_biome_center()
        self.green_biome_radius = self.rng.randint(
            WORLD_GEN['green_biome_radius_min'],
            WORLD_GEN['green_biome_radius_max'],
        )
        self.green_biome_phase = self.seed * 0.00073

    def _choose_green_biome_center(self) -> tuple:
        margin = max(70, WORLD_GEN['green_biome_radius_max'] + 12)
        for _ in range(100):
            tx = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            ty = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            if math.hypot(tx - self.spawn_x, ty - self.spawn_y) > 180:
                return tx, ty
        return (
            max(margin, self.spawn_x - 220),
            max(margin, self.spawn_y - 150),
        )

    def _green_biome_strength(self, tx: int, ty: int) -> float:
        """Плавная органичная маска зелёного биома (0..1)."""
        cx, cy = self.green_biome_center
        distance = math.hypot(tx - cx, ty - cy)
        radius = self.green_biome_radius
        # Плавная волна слегка «рвёт» край, но не создаёт квадратных
        # ступеней и не требует ещё одного дорогого шума на миллион тайлов.
        phase = self.green_biome_phase
        edge_noise = 0.5 + 0.5 * math.sin(
            tx * 0.055 + math.sin(ty * 0.031 + phase) * 1.7 + phase
        )
        effective_radius = radius * (0.90 + edge_noise * 0.20)
        fade = max(10.0, radius * 0.28)
        value = (effective_radius + fade - distance) / fade
        value = max(0.0, min(1.0, value))
        # Smoothstep — цвет земли мягко возвращается к коричневому.
        return value * value * (3.0 - 2.0 * value)

    def _apply_biomes(self, grid: Grid):
        """Назначить биомам плавную маску до генерации воды и ресурсов.

        Зелёный оазис маленький, поэтому маску считаем только для чанков,
        которые вообще попадают в его зону влияния. Для остальных тайлов
        смесь равна нулю — это их значение по умолчанию, поэтому цвет земли,
        посчитанный при создании тайла, уже правильный: пересчитывать его
        миллион раз незачем.
        """
        center_x, center_y = self.green_biome_center
        radius = self.green_biome_radius
        fade = max(10.0, radius * 0.28)
        # effective_radius <= radius * 1.10, дальше значение обрезается в 0.
        max_reach = radius * 1.10 + fade
        max_reach_sq = max_reach * max_reach

        for cx in range(WORLD_SIZE_CHUNKS):
            for cy in range(WORLD_SIZE_CHUNKS):
                chunk = grid.get_chunk(cx, cy)
                chunk_x0 = cx * CHUNK_SIZE
                chunk_y0 = cy * CHUNK_SIZE
                chunk_x1 = chunk_x0 + CHUNK_SIZE - 1
                chunk_y1 = chunk_y0 + CHUNK_SIZE - 1
                gap_x = 0
                if center_x < chunk_x0:
                    gap_x = chunk_x0 - center_x
                elif center_x > chunk_x1:
                    gap_x = center_x - chunk_x1
                gap_y = 0
                if center_y < chunk_y0:
                    gap_y = chunk_y0 - center_y
                elif center_y > chunk_y1:
                    gap_y = center_y - chunk_y1
                if gap_x * gap_x + gap_y * gap_y > max_reach_sq:
                    continue

                strength = self._green_biome_strength
                for ly in range(CHUNK_SIZE):
                    row = chunk.tiles[ly]
                    ty = chunk_y0 + ly
                    for lx in range(CHUNK_SIZE):
                        tx = chunk_x0 + lx
                        tile = row[lx]
                        dx = tx - center_x
                        dy = ty - center_y
                        if dx * dx + dy * dy > max_reach_sq:
                            tile.biome_blend = 0.0
                            tile.biome = BiomeType.NORMAL
                            continue
                        blend = strength(tx, ty)
                        tile.biome_blend = blend
                        tile.biome = (
                            BiomeType.GREEN if blend >= 0.55
                            else BiomeType.NORMAL
                        )
                        # Tile сохраняет пиксельную фактуру обычной земли,
                        # а сам вычисляет только плавный сдвиг палитры биома.
                        tile.color = tile._pick_color()

    def generate(self, grid: Grid, progress_callback=None) -> dict:
        started_at = time.perf_counter()
        logger.info(
            "Starting world generation: seed=%d, size=%d x %d tiles "
            "(%d x %d chunks).",
            self.seed, WORLD_SIZE_TILES, WORLD_SIZE_TILES,
            WORLD_SIZE_CHUNKS, WORLD_SIZE_CHUNKS,
        )
        logger.info(
            "Noise backend: %s.",
            f"numpy {NUMPY_VERSION}" if NUMPY_VERSION
            else "pure Python (install numpy for a faster start)",
        )

        def progress(value, log_message, ui_message=None):
            percent = int(value * 100)
            logger.info("World generation: %s (%d%%).", log_message, percent)
            if progress_callback:
                progress_callback(value, ui_message or log_message)

        progress(0.0, "Initializing world chunks", "Инициализация чанков...")
        self._init_chunks(grid)

        progress(0.05, "Applying biome layout", "Настройка биомов...")
        self._apply_biomes(grid)

        progress(0.1, "Generating lakes", "Генерация озёр...")
        self._generate_water(grid)

        progress(0.2, "Calculating water depth", "Расчёт глубины воды...")
        self._calculate_water_depth(grid)

        progress(0.3, "Generating coal deposits", "Генерация жил угля...")
        self._generate_resource_veins(grid, TileType.COAL,
                                       WORLD_GEN['coal_clusters'],
                                       scale=0.08, threshold=0.62)
        self._generate_linear_ore_veins(
            grid, TileType.COAL,
            max(1, WORLD_GEN['coal_clusters'] // 10),
        )

        progress(0.4, "Generating iron deposits", "Генерация жил железа...")
        self._generate_resource_veins(grid, TileType.IRON,
                                       WORLD_GEN['iron_clusters'],
                                       scale=0.07, threshold=0.60)
        self._generate_linear_ore_veins(
            grid, TileType.IRON,
            max(1, WORLD_GEN['iron_clusters'] // 10),
        )

        progress(0.5, "Generating copper deposits", "Генерация жил меди...")
        self._generate_resource_veins(grid, TileType.COPPER,
                                       WORLD_GEN['copper_clusters'],
                                       scale=0.09, threshold=0.63)
        self._generate_linear_ore_veins(
            grid, TileType.COPPER,
            max(1, WORLD_GEN['copper_clusters'] // 10),
        )

        progress(0.6, "Generating oil fields", "Генерация нефти...")
        self._generate_resource(grid, TileType.OIL,
                                WORLD_GEN['oil_clusters'],
                                amount_min=800, amount_max=3000)

        progress(0.65, "Planting forests", "Посадка лесов...")
        trees_data = self._generate_forests(grid)

        progress(0.8, "Seeding parasite colonies", "Засев колоний мицелидов...")
        colonies_data = self._generate_parasite_colonies(grid)

        progress(0.9, "Adding starting resources", "Генерация стартовых месторождений...")
        self._generate_start_resources(grid)

        progress(0.95, "Generating stone deposits", "Генерация залежей камня...")
        self.generate_stone(
            grid,
            [(int(tree['wx'] // TILE_SIZE), int(tree['wy'] // TILE_SIZE))
             for tree in trees_data],
            [(colony['tx'], colony['ty']) for colony in colonies_data],
        )

        progress(1.0, "World generation complete", "Мир готов!")
        log_success(
            logger,
            "World ready in %.2f seconds: spawn=(%d, %d), "
            "green biome center=(%d, %d) radius=%d, %d trees, %d parasite colonies.",
            time.perf_counter() - started_at,
            self.spawn_x, self.spawn_y,
            self.green_biome_center[0], self.green_biome_center[1],
            self.green_biome_radius, len(trees_data), len(colonies_data),
        )

        return {
            'seed': self.seed,
            'spawn_tx': self.spawn_x,
            'spawn_ty': self.spawn_y,
            'green_biome': {
                'tx': self.green_biome_center[0],
                'ty': self.green_biome_center[1],
                'radius': self.green_biome_radius,
            },
            # ``nests`` remains for save/mod compatibility; new game code
            # uses the more descriptive colonies key.
            'colonies': colonies_data,
            'nests': colonies_data,
            'trees': trees_data,
        }

    def _init_chunks(self, grid: Grid):
        for cy in range(WORLD_SIZE_CHUNKS):
            for cx in range(WORLD_SIZE_CHUNKS):
                grid.get_chunk(cx, cy)

    def _is_near_spawn(self, tx: int, ty: int) -> bool:
        dx = tx - self.spawn_x
        dy = ty - self.spawn_y
        radius = self.spawn_clear_radius
        # Сравниваем квадраты расстояний: для целых координат и целого
        # радиуса результат тот же, а math.sqrt на миллионе тайлов не нужен.
        return dx * dx + dy * dy < radius * radius

    def _water_noise(self, tx: int, ty: int) -> float:
        """Domain-warped water field with finer, broken shore detail."""
        warp_x = self.noise.noise2d(
            tx * 0.013 + 173.0, ty * 0.013 - 91.0
        )
        warp_y = self.noise.noise2d(
            tx * 0.013 - 247.0, ty * 0.013 + 319.0
        )
        wx = tx + warp_x * 8.0
        wy = ty + warp_y * 8.0
        broad = self.noise.octave_noise(
            wx * 0.04, wy * 0.04, octaves=3, persistence=0.52
        )
        shore_detail = self.noise.noise2d(
            wx * 0.105 + 41.0, wy * 0.105 - 73.0
        )
        return ((broad + 1.0) * 0.5) * 0.82 + ((shore_detail + 1.0) * 0.5) * 0.18

    # ================================================================
    # ВОДА С ГЛУБИНОЙ
    # ================================================================

    def _generate_water(self, grid: Grid):
        """Meandering lakes/channels from a domain-warped noise field.

        Если доступен numpy, поле воды считается массивами: арифметика
        повторяет скалярный ``_water_noise`` один в один, поэтому карта
        получается бит в бит прежней, но строится в разы быстрее.
        """
        threshold = WORLD_GEN.get('water_threshold', 0.72)
        green_threshold = WORLD_GEN.get('green_biome_water_threshold', 0.50)
        if self._generate_water_vectorized(grid, threshold, green_threshold):
            return
        self._generate_water_scalar(grid, threshold, green_threshold)

    def _generate_water_vectorized(self, grid: Grid, threshold: float,
                                   green_threshold: float) -> bool:
        """Посчитать воду массивами numpy. False — numpy недоступен/сбой."""
        noise2d = numpy_noise2d(self.noise)
        if noise2d is None:
            return False
        try:
            import numpy as np
        except Exception:  # pragma: no cover - numpy отсутствует
            return False
        try:
            self._fill_water_bands(grid, np, noise2d, threshold, green_threshold)
        except Exception:  # pragma: no cover - страховка на экзотике
            logger.warning(
                "Vectorised water generation failed, falling back to the "
                "pure Python path.", exc_info=True,
            )
            return False
        return True

    def _fill_water_bands(self, grid: Grid, np, noise2d, threshold: float,
                          green_threshold: float):
        """Полосы строк: меньше временных массивов — дружелюбнее к старым ПК."""
        size = WORLD_SIZE_TILES
        band_rows = CHUNK_SIZE * 4
        columns = np.arange(size, dtype=np.float64)[None, :]
        spawn_x = self.spawn_x
        spawn_y = self.spawn_y
        radius_sq = self.spawn_clear_radius * self.spawn_clear_radius
        # Радиус, дальше которого зелёный биом уже не влияет на тайлы.
        green_center_x, green_center_y = self.green_biome_center
        green_reach = (self.green_biome_radius * 1.10
                       + max(10.0, self.green_biome_radius * 0.28))
        green_reach_sq = green_reach * green_reach

        # Октавы считаем теми же множителями, что и octave_noise(...).
        octave_amplitudes = []
        amplitude = 1.0
        max_value = 0.0
        for _ in range(3):
            octave_amplitudes.append(amplitude)
            max_value += amplitude
            amplitude *= 0.52

        for band_y in range(0, size, band_rows):
            rows = min(band_rows, size - band_y)
            band = np.arange(band_y, band_y + rows, dtype=np.float64)[:, None]
            tx = np.broadcast_to(columns, (rows, size))
            ty = np.broadcast_to(band, (rows, size))

            warp_x = noise2d(tx * 0.013 + 173.0, ty * 0.013 - 91.0)
            warp_y = noise2d(tx * 0.013 - 247.0, ty * 0.013 + 319.0)
            wx = tx + warp_x * 8.0
            wy = ty + warp_y * 8.0

            noise_x = wx * 0.04
            noise_y = wy * 0.04
            total = 0.0
            frequency = 1.0
            for octave_amplitude in octave_amplitudes:
                total = total + noise2d(
                    noise_x * frequency, noise_y * frequency
                ) * octave_amplitude
                frequency *= 2.0
            broad = total / max_value
            shore_detail = noise2d(wx * 0.105 + 41.0, wy * 0.105 - 73.0)
            field = ((broad + 1.0) * 0.5) * 0.82 \
                + ((shore_detail + 1.0) * 0.5) * 0.18

            first_cy = band_y // CHUNK_SIZE
            last_cy = (band_y + rows) // CHUNK_SIZE
            # Смешивать порог с «зелёным» нужно только рядом с зелёным биомом:
            # вне его радиуса biome_blend равен нулю, и порог остаётся общим.
            nearest_y = min(max(green_center_y, band_y), band_y + rows - 1)
            dy_green = nearest_y - green_center_y
            near_green = dy_green * dy_green <= green_reach_sq
            if near_green:
                blends = np.empty((rows, size), dtype=np.float64)
                for cy in range(first_cy, last_cy):
                    offset = cy * CHUNK_SIZE - band_y
                    for cx in range(WORLD_SIZE_CHUNKS):
                        base_x = cx * CHUNK_SIZE
                        chunk_tiles = grid.get_chunk(cx, cy).tiles
                        for ly in range(CHUNK_SIZE):
                            blends[offset + ly, base_x:base_x + CHUNK_SIZE] = [
                                tile.biome_blend for tile in chunk_tiles[ly]
                            ]
                local_threshold = np.where(
                    blends >= 0.25,
                    threshold * (1.0 - blends) + green_threshold * blends,
                    threshold,
                )
            else:
                local_threshold = threshold
            dx = tx - spawn_x
            dy = ty - spawn_y
            is_dry = (dx * dx + dy * dy) < radius_sq
            water = (field > local_threshold) & ~is_dry

            for cy in range(first_cy, last_cy):
                offset = cy * CHUNK_SIZE - band_y
                water_rows = water[offset:offset + CHUNK_SIZE]
                for cx in range(WORLD_SIZE_CHUNKS):
                    base_x = cx * CHUNK_SIZE
                    block = water_rows[:, base_x:base_x + CHUNK_SIZE]
                    if not block.any():
                        continue
                    chunk = grid.get_chunk(cx, cy)
                    for ly in range(CHUNK_SIZE):
                        wet = np.flatnonzero(block[ly])
                        for lx in wet:
                            chunk.set_tile_type(int(lx), ly, TileType.WATER, 0)

    def _generate_water_scalar(self, grid: Grid, threshold: float,
                               green_threshold: float):
        """Скалярный (эталонный) путь генерации воды."""
        water_noise = self._water_noise

        # Зона вокруг спавна остаётся сухой. Если чанк целиком вне её
        # квадрата, проверять каждый тайл не нужно.
        spawn_x = self.spawn_x
        spawn_y = self.spawn_y
        radius = self.spawn_clear_radius
        clear_x0 = spawn_x - radius
        clear_x1 = spawn_x + radius
        clear_y0 = spawn_y - radius
        clear_y1 = spawn_y + radius
        is_near_spawn = self._is_near_spawn

        for cx in range(WORLD_SIZE_CHUNKS):
            for cy in range(WORLD_SIZE_CHUNKS):
                chunk = grid.get_chunk(cx, cy)
                chunk_x0 = cx * CHUNK_SIZE
                chunk_y0 = cy * CHUNK_SIZE
                chunk_x1 = chunk_x0 + CHUNK_SIZE - 1
                chunk_y1 = chunk_y0 + CHUNK_SIZE - 1
                chunk_overlaps_spawn = not (
                    chunk_x1 < clear_x0 or chunk_x0 > clear_x1
                    or chunk_y1 < clear_y0 or chunk_y0 > clear_y1
                )
                for ly in range(CHUNK_SIZE):
                    row = chunk.tiles[ly]
                    ty = chunk_y0 + ly
                    for lx in range(CHUNK_SIZE):
                        tx = chunk_x0 + lx

                        if chunk_overlaps_spawn and is_near_spawn(tx, ty):
                            continue

                        n = water_noise(tx, ty)
                        tile = row[lx]
                        local_threshold = threshold
                        if tile.biome_blend >= 0.25:
                            # В зелёном оазисе больше ручьёв и озёр,
                            # но сама зона остаётся маленькой.
                            blend = tile.biome_blend
                            local_threshold = (
                                threshold * (1.0 - blend)
                                + green_threshold * blend
                            )

                        if n > local_threshold:
                            chunk.set_tile_type(lx, ly, TileType.WATER, 0)

    def _calculate_water_depth(self, grid: Grid):
        """
        Рассчитать глубину воды для каждого водного тайла.
        Глубина = расстояние до ближайшего берега (нормализованное).
        Используем BFS-подобный подход: сначала находим берега,
        потом распространяем глубину внутрь.
        """
        max_depth_dist = 8  # Максимум тайлов до полной глубины

        # Собираем все водные тайлы и их координаты одним проходом.
        water_tiles = []
        water_coords = set()

        for cx in range(WORLD_SIZE_CHUNKS):
            base_x = cx * CHUNK_SIZE
            for cy in range(WORLD_SIZE_CHUNKS):
                chunk = grid.get_chunk(cx, cy)
                base_y = cy * CHUNK_SIZE
                for ly in range(CHUNK_SIZE):
                    row = chunk.tiles[ly]
                    ty = base_y + ly
                    for lx in range(CHUNK_SIZE):
                        tile = row[lx]
                        if tile.tile_type != TileType.WATER:
                            continue
                        water_tiles.append(tile)
                        water_coords.add((base_x + lx, ty))

        # Берега — это вода, у которой сосед не вода (или край мира).
        # Проверка по множеству координат дешевле четырёх обращений к гриду.
        shore_tiles = []
        for tile in water_tiles:
            tx = tile.tx
            ty = tile.ty
            if ((tx - 1, ty) in water_coords and (tx + 1, ty) in water_coords
                    and (tx, ty - 1) in water_coords
                    and (tx, ty + 1) in water_coords):
                tile.water_depth = -1.0  # Пока не посчитано
            else:
                tile.water_depth = 0.0
                shore_tiles.append(tile)

        # BFS от берегов внутрь
        from collections import deque
        queue = deque()
        visited = set()

        for tile in shore_tiles:
            queue.append((tile.tx, tile.ty, 0))
            visited.add((tile.tx, tile.ty))

        while queue:
            tx, ty, dist = queue.popleft()

            for ddx, ddy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                ntx, nty = tx + ddx, ty + ddy
                if (ntx, nty) in visited:
                    continue

                if (ntx, nty) not in water_coords:
                    continue
                ntile = grid.get_tile(ntx, nty)

                visited.add((ntx, nty))
                new_dist = dist + 1
                depth = min(1.0, new_dist / max_depth_dist)
                ntile.water_depth = depth
                ntile.color = ntile._get_water_color()

                if new_dist < max_depth_dist:
                    queue.append((ntx, nty, new_dist))

        # Все непосещённые водные тайлы = максимальная глубина
        for tile in water_tiles:
            if tile.water_depth < 0:
                tile.water_depth = 1.0
                tile.color = tile._get_water_color()

    # ================================================================
    # РЕСУРСНЫЕ ЖИЛЫ (через шум Перлина)
    # ================================================================

    def generate_stone(self, grid: Grid, tree_tiles=(), colony_tiles=()) -> int:
        """Разложить залежи камня поверх уже готового мира.

        Камень кладётся последним и своим генератором случайных чисел, поэтому
        остальной мир для того же сида не меняется ни на один тайл. Это же
        позволяет добавить камень в мир из старого сохранения: деревья, ядра
        колоний и всё, что построил игрок, остаются на месте.
        """
        blocked = set(tree_tiles)
        for tx, ty in colony_tiles:
            blocked.update((tx + dx, ty + dy)
                           for dy in range(-3, 4) for dx in range(-3, 4))
        main_rng = self.rng
        self.rng = random.Random(f'stone-{self.seed}')
        self._blocked_tiles = blocked
        try:
            placed = self._place_vein(
                grid, self.spawn_x + 12, self.spawn_y - 14, TileType.STONE,
                radius=5, amount=2000)
            self._generate_resource_veins(
                grid, TileType.STONE, WORLD_GEN['stone_clusters'],
                scale=0.08, threshold=0.61)
        finally:
            self.rng = main_rng
            self._blocked_tiles = frozenset()
        return placed

    def _place_resource_patch(self, grid: Grid, cx: int, cy: int,
                              tile_type: int, radius: float, amount: int,
                              scale: float = 0.08,
                              threshold: float = 0.62) -> int:
        """Place a compact deposit with a noisy, scalloped outer edge."""
        aspect = self.rng.uniform(0.90, 1.12)
        rotation = self.rng.uniform(0.0, math.tau)
        cos_a, sin_a = math.cos(rotation), math.sin(rotation)
        radius_x = radius * aspect
        radius_y = radius / aspect
        extent = math.ceil(max(radius_x, radius_y) * 1.31 + 2)
        phase = (self.seed * 0.00073 + cx * 0.137 + cy * 0.071
                 + tile_type * 0.71) % math.tau
        noise_x = tile_type * 137.5 + cx * 0.31
        noise_y = tile_type * 89.3 + cy * 0.29
        edge_roughness = 0.23 + (0.62 - threshold) * 0.5
        placed = 0

        # Границы мира обрезаем заранее, а строку тайлов текущего чанка
        # держим под рукой: прежняя пара is_valid_tile + get_tile на каждом
        # тайле патча стоила дороже самого расчёта формы жилы.
        ty_start = max(0, cy - extent)
        ty_end = min(WORLD_SIZE_TILES - 1, cy + extent)
        tx_start = max(0, cx - extent)
        tx_end = min(WORLD_SIZE_TILES - 1, cx + extent)
        for ty in range(ty_start, ty_end + 1):
            chunk_cy = ty // CHUNK_SIZE
            row_index = ty - chunk_cy * CHUNK_SIZE
            row_chunk_x = -1
            row = None
            for tx in range(tx_start, tx_end + 1):
                chunk_cx = tx // CHUNK_SIZE
                if chunk_cx != row_chunk_x:
                    row = grid.get_chunk(chunk_cx, chunk_cy).tiles[row_index]
                    row_chunk_x = chunk_cx
                tile = row[tx - chunk_cx * CHUNK_SIZE]
                if (tile.is_water or
                        tile.biome == BiomeType.GREEN or
                        tile.building is not None or
                        (tx, ty) in self._blocked_tiles or
                        tile.tile_type not in (TileType.GROUND, tile_type)):
                    continue

                dx, dy = tx + 0.5 - cx, ty + 0.5 - cy
                local_x = dx * cos_a + dy * sin_a
                local_y = -dx * sin_a + dy * cos_a
                normalized_x = local_x / radius_x
                normalized_y = local_y / radius_y
                radial = math.hypot(normalized_x, normalized_y)
                if radial > 1.31:
                    continue

                noise = self.noise.octave_noise(
                    (tx + noise_x) * scale,
                    (ty + noise_y) * scale,
                    octaves=2, persistence=0.58,
                )
                noise = max(0.0, min(1.0, (noise + 1.0) * 0.5))
                angle = math.atan2(normalized_y, normalized_x)
                scallops = (
                    0.070 * math.sin(angle * 3.0 + phase)
                    + 0.045 * math.sin(angle * 5.0 - phase * 0.73)
                    + 0.025 * math.sin(angle * 8.0 + phase * 1.31)
                )
                boundary = 1.0 + scallops + (noise - 0.5) * edge_roughness
                if radial > boundary:
                    continue

                edge_factor = max(0.0, 1.0 - (radial / boundary) ** 1.55)
                richness_noise = self.noise.octave_noise(
                    tx * 0.15 + noise_x,
                    ty * 0.15 + noise_y,
                    octaves=2, persistence=0.5,
                )
                richness = max(0.0, min(1.0, (richness_noise + 1.0) * 0.5))
                tile_amount = max(
                    100,
                    int(amount * edge_factor * (0.65 + richness * 0.7)),
                )
                grid.set_tile_type(tx, ty, tile_type, tile_amount)
                placed += 1
        return placed

    def _generate_linear_ore_veins(self, grid: Grid, tile_type: int,
                                   num_veins: int) -> int:
        """Add a small number of narrow, gently bending ore seams.

        Compact patches remain the dominant deposit shape.  This alternate
        profile is deliberately restricted to solid ores: oil fields always
        use the rounded-patch generator.
        """
        if tile_type not in SOLID_ORES:
            return 0

        amount_min = WORLD_GEN['resource_min_amount']
        amount_max = WORLD_GEN['resource_max_amount']
        placed = 0
        attempts = 0
        while placed < num_veins and attempts < num_veins * 20:
            attempts += 1
            length = self.rng.randint(16, 30)
            half_length = length / 2.0
            half_width = self.rng.uniform(1.35, 2.25)
            bend = self.rng.uniform(-1.1, 1.1)
            angle = self.rng.uniform(0.0, math.tau)
            cos_a, sin_a = math.cos(angle), math.sin(angle)
            extent = math.ceil(half_length + half_width + abs(bend) + 3)
            margin = max(20, extent + 3)
            if margin >= WORLD_SIZE_TILES // 2:
                return placed
            cx = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            cy = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            if self._is_near_spawn(cx, cy):
                continue

            amount = self.rng.randint(amount_min, amount_max)
            phase = (self.seed * 0.0011 + cx * 0.17 + cy * 0.09
                     + tile_type * 0.83) % math.tau
            noise_x = tile_type * 197.3 + cx * 0.41
            noise_y = tile_type * 113.9 + cy * 0.37
            count = 0

            for ty in range(cy - extent, cy + extent + 1):
                for tx in range(cx - extent, cx + extent + 1):
                    if not grid.is_valid_tile(tx, ty):
                        continue
                    tile = grid.get_tile(tx, ty)
                    if (tile is None or tile.is_water or
                            tile.biome == BiomeType.GREEN or
                            tile.tile_type not in (TileType.GROUND, tile_type)):
                        continue

                    dx, dy = tx + 0.5 - cx, ty + 0.5 - cy
                    along = dx * cos_a + dy * sin_a
                    across = -dx * sin_a + dy * cos_a
                    if abs(along) > half_length + half_width + 1:
                        continue

                    wiggle = (
                        bend * math.sin((along / max(1.0, half_length)) * math.pi)
                        + 0.30 * math.sin(along * 0.47 + phase)
                    )
                    across -= wiggle
                    cap_distance = max(0.0, abs(along) - half_length)
                    edge_distance = math.hypot(cap_distance, across)
                    noise = self.noise.octave_noise(
                        (tx + noise_x) * 0.14,
                        (ty + noise_y) * 0.14,
                        octaves=2, persistence=0.55,
                    )
                    noise = max(0.0, min(1.0, (noise + 1.0) * 0.5))
                    edge_wobble = (
                        0.12 * math.sin(along * 0.7 + phase)
                        + (noise - 0.5) * 0.38
                    )
                    boundary = half_width * (1.0 + edge_wobble)
                    if edge_distance > boundary:
                        continue

                    richness_noise = self.noise.octave_noise(
                        tx * 0.13 + noise_x,
                        ty * 0.13 + noise_y,
                        octaves=2, persistence=0.5,
                    )
                    richness = max(
                        0.0, min(1.0, (richness_noise + 1.0) * 0.5)
                    )
                    edge_factor = max(
                        0.0, 1.0 - (edge_distance / max(0.1, boundary)) ** 1.4
                    )
                    tile_amount = max(
                        100, int(amount * edge_factor * (0.65 + richness * 0.7))
                    )
                    grid.set_tile_type(tx, ty, tile_type, tile_amount)
                    count += 1

            if count > 0:
                placed += 1
        return placed

    def _generate_resource_veins(self, grid: Grid, tile_type: int,
                                  num_veins: int, scale: float = 0.08,
                                  threshold: float = 0.62):
        """Generate rounded ore deposits with imperfect natural outlines."""
        amount_min = WORLD_GEN['resource_min_amount']
        amount_max = WORLD_GEN['resource_max_amount']
        placed = 0
        attempts = 0
        while placed < num_veins and attempts < num_veins * 15:
            attempts += 1
            radius = self.rng.randint(
                WORLD_GEN['cluster_min_radius'] + 2,
                WORLD_GEN['cluster_max_radius'] + 4,
            )
            margin = max(20, math.ceil(radius * 1.5 + 3))
            if margin >= WORLD_SIZE_TILES // 2:
                return
            cx = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            cy = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            if self._is_near_spawn(cx, cy):
                continue

            amount = self.rng.randint(amount_min, amount_max)
            count = self._place_resource_patch(
                grid, cx, cy, tile_type, radius, amount,
                scale=scale, threshold=threshold,
            )
            if count > 0:
                placed += 1

    def _generate_resource(self, grid: Grid, tile_type: int,
                           num_clusters: int,
                           amount_min: int = None,
                           amount_max: int = None):
        """Generate compact irregular resource patches (used for oil)."""
        if amount_min is None:
            amount_min = WORLD_GEN['resource_min_amount']
        if amount_max is None:
            amount_max = WORLD_GEN['resource_max_amount']

        placed = 0
        attempts = 0
        while placed < num_clusters and attempts < num_clusters * 10:
            attempts += 1
            radius = self.rng.randint(
                WORLD_GEN['cluster_min_radius'],
                WORLD_GEN['cluster_max_radius'],
            )
            margin = max(20, math.ceil(radius * 1.5 + 3))
            cx = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            cy = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            if self._is_near_spawn(cx, cy):
                continue

            amount = self.rng.randint(amount_min, amount_max)
            count = self._place_resource_patch(
                grid, cx, cy, tile_type, radius, amount,
                scale=0.12, threshold=0.66,
            )
            if count > 0:
                placed += 1

    def _generate_start_resources(self, grid: Grid):
        """Гарантированные ресурсы рядом со спавном."""
        sx, sy = self.spawn_x, self.spawn_y
        base_amount = 2000

        # Starting deposits use the same compact, rough-edged patch profile.
        self._place_vein(grid, sx + 15, sy, TileType.COAL,
                         radius=5, amount=base_amount)
        self._place_vein(grid, sx - 15, sy - 10, TileType.IRON,
                         radius=6, amount=base_amount)
        self._place_vein(grid, sx + 10, sy + 15, TileType.COPPER,
                         radius=5, amount=base_amount)

        # A small irregular starter pond keeps the resource area walkable.
        lake_radius = 3.2
        lake_cx, lake_cy = sx - 20, sy
        lake_phase = (self.seed * 0.00073 + 1.7) % math.tau
        lake_extent = math.ceil(lake_radius * 1.35 + 2)
        for ty in range(lake_cy - lake_extent, lake_cy + lake_extent + 1):
            for tx in range(lake_cx - lake_extent, lake_cx + lake_extent + 1):
                if not grid.is_valid_tile(tx, ty):
                    continue
                dx, dy = tx + 0.5 - lake_cx, ty + 0.5 - lake_cy
                radial = math.hypot(dx, dy) / lake_radius
                angle = math.atan2(dy, dx)
                shore_noise = self.noise.octave_noise(
                    (tx + self.seed) * 0.21,
                    (ty - self.seed) * 0.21,
                    octaves=2, persistence=0.6,
                )
                shore_noise = max(0.0, min(1.0, (shore_noise + 1.0) * 0.5))
                boundary = (
                    1.0
                    + 0.075 * math.sin(angle * 3.0 + lake_phase)
                    + 0.045 * math.sin(angle * 5.0 - lake_phase * 0.7)
                    + (shore_noise - 0.5) * 0.16
                )
                if radial <= boundary:
                    grid.set_tile_type(tx, ty, TileType.WATER)
                    tile = grid.get_tile(tx, ty)
                    if tile:
                        tile.water_depth = max(
                            0.0, min(1.0, (boundary - radial) / boundary)
                        )
                        tile.color = tile._get_water_color()

    def _place_vein(self, grid: Grid, cx: int, cy: int,
                    tile_type: int, radius: int, amount: int):
        """Place an irregularly rounded starter deposit."""
        return self._place_resource_patch(
            grid, cx, cy, tile_type, radius, amount,
            scale=0.12, threshold=0.62,
        )

    def _generate_forests(self, grid: Grid) -> list:
        scale = 0.06
        normal_threshold = 0.62
        green_threshold = 0.38
        trees_data = []

        # numpy-путь: шум считается массивами, а перебор идёт только по
        # позициям, где лес в принципе возможен — но строго в прежнем
        # порядке, поэтому последовательность вызовов rng не меняется.
        forest_noise = self._forest_noise_candidates(
            grid, scale, min(normal_threshold, green_threshold)
        )
        if forest_noise is not None:
            tx_values, ty_values, noise_values = forest_noise
            for tx, ty, n in zip(tx_values, ty_values, noise_values):
                if self._is_near_spawn(tx, ty):
                    continue

                tile = grid.get_tile(tx, ty)
                if tile is None or tile.tile_type != TileType.GROUND:
                    continue

                green_strength = tile.biome_blend
                threshold = (
                    green_threshold if green_strength >= 0.25
                    else normal_threshold
                )
                if n > threshold:
                    self._append_tree(trees_data, tx, ty, green_strength)
            return trees_data

        for cx in range(WORLD_SIZE_CHUNKS):
            for cy in range(WORLD_SIZE_CHUNKS):
                for ly in range(0, CHUNK_SIZE, 3):
                    for lx in range(0, CHUNK_SIZE, 3):
                        tx = cx * CHUNK_SIZE + lx
                        ty = cy * CHUNK_SIZE + ly

                        if self._is_near_spawn(tx, ty):
                            continue

                        tile = grid.get_tile(tx, ty)
                        if tile is None or tile.tile_type != TileType.GROUND:
                            continue

                        n = self.noise.octave_noise(
                            tx * scale + 100, ty * scale + 100,
                            octaves=2, persistence=0.6
                        )
                        n = (n + 1) / 2
                        green_strength = tile.biome_blend
                        threshold = (
                            green_threshold if green_strength >= 0.25
                            else normal_threshold
                        )

                        if n > threshold:
                            self._append_tree(trees_data, tx, ty,
                                              green_strength)

        return trees_data

    def _append_tree(self, trees_data: list, tx: int, ty: int,
                     green_strength: float):
        """Разместить дерево в лесу (тот же порядок вызовов rng)."""
        # В оазисе лес заметно плотнее, но не сплошной:
        # между кронами остаются поля настоящей травы.
        skip_chance = (
            0.10 if green_strength >= 0.55
            else 0.24 if green_strength >= 0.25
            else 0.4
        )
        if self.rng.random() < skip_chance:
            return
        offset_x = self.rng.uniform(4, 28)
        offset_y = self.rng.uniform(4, 28)
        wx = tx * 32 + offset_x
        wy = ty * 32 + offset_y
        radius = self.rng.randint(
            12 if green_strength >= 0.55 else 11,
            19 if green_strength >= 0.55 else 18,
        )
        green_var = (
            self.rng.randint(0, 30)
            if green_strength >= 0.25
            else self.rng.randint(-26, 26)
        )
        trees_data.append({
            'wx': wx, 'wy': wy,
            'radius': radius, 'green_var': green_var,
            # A small, deterministic portion of the
            # generated forest starts as a real stump.
            'initial_stump': (
                self.rng.random() < TREE_WORLD_STUMP_CHANCE
            ),
        })

    def _forest_noise_candidates(self, grid: Grid, scale: float,
                                 min_threshold: float):
        """Векторизованный шум леса: массивы (tx, ty, n) по сетке посадки.

        Возвращает ``None``, если numpy недоступен: тогда работает прежний
        скалярный цикл. Позиции перечислены ровно в порядке обхода
        ``cx -> cy -> ly -> lx``, чтобы порядок вызовов rng сохранился.
        """
        noise2d = numpy_noise2d(self.noise)
        if noise2d is None:
            return None
        try:
            import numpy as np
        except Exception:  # pragma: no cover - numpy отсутствует
            return None
        try:
            chunk_ids = np.arange(WORLD_SIZE_CHUNKS, dtype=np.int64)
            local_ids = np.arange(0, CHUNK_SIZE, 3, dtype=np.int64)
            tx = (chunk_ids[:, None, None, None] * CHUNK_SIZE
                  + local_ids[None, None, None, :]).astype(np.float64)
            ty = (chunk_ids[None, :, None, None] * CHUNK_SIZE
                  + local_ids[None, None, :, None]).astype(np.float64)
            shape = (WORLD_SIZE_CHUNKS, WORLD_SIZE_CHUNKS,
                     local_ids.size, local_ids.size)
            grid_x = np.broadcast_to(tx, shape)
            grid_y = np.broadcast_to(ty, shape)

            total = 0.0
            amplitude = 1.0
            frequency = 1.0
            max_value = 0.0
            for _ in range(2):
                total = total + noise2d(
                    (grid_x * scale + 100) * frequency,
                    (grid_y * scale + 100) * frequency,
                ) * amplitude
                max_value += amplitude
                amplitude *= 0.6
                frequency *= 2.0
            noise = (total / max_value + 1) / 2

            candidates = np.flatnonzero((noise > min_threshold).ravel())
            tx_values = grid_x.ravel()[candidates]
            ty_values = grid_y.ravel()[candidates]
            noise_values = noise.ravel()[candidates]
            return (
                tx_values.astype(np.int64).tolist(),
                ty_values.astype(np.int64).tolist(),
                noise_values.tolist(),
            )
        except Exception:  # pragma: no cover - страховка на экзотике
            logger.warning(
                "Vectorised forest noise failed, falling back to the pure "
                "Python path.", exc_info=True,
            )
            return None

    def _generate_parasite_colonies(self, grid: Grid) -> list:
        num_nests = WORLD_GEN.get('parasite_colonies', WORLD_GEN['biter_nests'])
        min_dist = WORLD_GEN.get(
            'parasite_colony_min_distance', WORLD_GEN['biter_nest_min_distance']
        )
        nests_data = []
        attempts = 0

        while len(nests_data) < num_nests and attempts < num_nests * 20:
            attempts += 1
            edge_bias = self.rng.random()
            margin = 10
            size = WORLD_SIZE_TILES

            if edge_bias < 0.25:
                tx = self.rng.randint(margin, size // 4)
                ty = self.rng.randint(margin, size - margin)
            elif edge_bias < 0.5:
                tx = self.rng.randint(size * 3 // 4, size - margin)
                ty = self.rng.randint(margin, size - margin)
            elif edge_bias < 0.75:
                tx = self.rng.randint(margin, size - margin)
                ty = self.rng.randint(margin, size // 4)
            else:
                tx = self.rng.randint(margin, size - margin)
                ty = self.rng.randint(size * 3 // 4, size - margin)

            dx = tx - self.spawn_x
            dy = ty - self.spawn_y
            dist = math.sqrt(dx * dx + dy * dy)
            if dist < min_dist:
                continue

            tile = grid.get_tile(tx, ty)
            if tile is None or tile.is_water:
                continue

            too_close = False
            for nd in nests_data:
                ndx = nd['tx'] - tx
                ndy = nd['ty'] - ty
                if math.sqrt(ndx * ndx + ndy * ndy) < 40:
                    too_close = True
                    break
            if too_close:
                continue

            colony_seed = (self.seed ^ (tx * 73856093) ^ (ty * 19349663)) & 0x7FFFFFFF
            colony_rng = random.Random(colony_seed)
            roll = colony_rng.random()
            # Most colonies are young; a few are already established when the
            # engineer arrives, so the world has a readable difficulty curve.
            level = 3 if roll < 0.04 else (2 if roll < 0.24 else 1)
            nests_data.append({
                'tx': tx,
                'ty': ty,
                'seed': colony_seed,
                'level': level,
                'growth': float(COLONY_LEVELS[level]['growth_required']),
                'starting_defenders': colony_rng.randint(2, 4),
            })

        return nests_data

    # Compatibility hook for callers from pre-colony saves/tools.
    def _generate_biter_nests(self, grid: Grid) -> list:
        return self._generate_parasite_colonies(grid)

    def get_spawn_point(self) -> tuple:
        return (
            self.spawn_x * TILE_SIZE + TILE_SIZE // 2,
            self.spawn_y * TILE_SIZE + TILE_SIZE // 2,
        )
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
    WORLD_GEN, Colors, TILE_SIZE, TREE_WORLD_STUMP_CHANCE, COLONY_LEVELS
)
from core.console import log_success
from world.grid import Grid
from utils import SimpleNoise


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
        """Назначить биомам плавную маску до генерации воды и ресурсов."""
        for cx in range(WORLD_SIZE_CHUNKS):
            for cy in range(WORLD_SIZE_CHUNKS):
                chunk = grid.get_chunk(cx, cy)
                for ly in range(CHUNK_SIZE):
                    for lx in range(CHUNK_SIZE):
                        tx = cx * CHUNK_SIZE + lx
                        ty = cy * CHUNK_SIZE + ly
                        tile = chunk.tiles[ly][lx]
                        blend = self._green_biome_strength(tx, ty)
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

        progress(0.4, "Generating iron deposits", "Генерация жил железа...")
        self._generate_resource_veins(grid, TileType.IRON,
                                       WORLD_GEN['iron_clusters'],
                                       scale=0.07, threshold=0.60)

        progress(0.5, "Generating copper deposits", "Генерация жил меди...")
        self._generate_resource_veins(grid, TileType.COPPER,
                                       WORLD_GEN['copper_clusters'],
                                       scale=0.09, threshold=0.63)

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
        return math.sqrt(dx * dx + dy * dy) < self.spawn_clear_radius

    # ================================================================
    # ВОДА С ГЛУБИНОЙ
    # ================================================================

    def _generate_water(self, grid: Grid):
        """Озёра через шум Перлина."""
        scale = 0.04
        threshold = WORLD_GEN.get('water_threshold', 0.72)

        for cx in range(WORLD_SIZE_CHUNKS):
            for cy in range(WORLD_SIZE_CHUNKS):
                chunk = grid.get_chunk(cx, cy)
                for ly in range(CHUNK_SIZE):
                    for lx in range(CHUNK_SIZE):
                        tx = cx * CHUNK_SIZE + lx
                        ty = cy * CHUNK_SIZE + ly

                        if self._is_near_spawn(tx, ty):
                            continue

                        n = self.noise.octave_noise(
                            tx * scale, ty * scale,
                            octaves=3, persistence=0.5
                        )
                        n = (n + 1) / 2
                        tile = chunk.tiles[ly][lx]
                        local_threshold = threshold
                        if tile.biome_blend >= 0.25:
                            # В зелёном оазисе больше ручьёв и озёр,
                            # но сама зона остаётся маленькой.
                            green_threshold = WORLD_GEN.get(
                                'green_biome_water_threshold', 0.50
                            )
                            local_threshold = (
                                threshold * (1.0 - tile.biome_blend)
                                + green_threshold * tile.biome_blend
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

        # Собираем все водные тайлы и находим береговые
        water_tiles = []
        shore_tiles = []

        for cx in range(WORLD_SIZE_CHUNKS):
            for cy in range(WORLD_SIZE_CHUNKS):
                chunk = grid.get_chunk(cx, cy)
                for ly in range(CHUNK_SIZE):
                    for lx in range(CHUNK_SIZE):
                        tile = chunk.tiles[ly][lx]
                        if tile.tile_type != TileType.WATER:
                            continue

                        tx = cx * CHUNK_SIZE + lx
                        ty = cy * CHUNK_SIZE + ly
                        water_tiles.append(tile)

                        # Проверяем соседей — есть ли берег рядом
                        is_shore = False
                        for ddx, ddy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            ntile = grid.get_tile(tx + ddx, ty + ddy)
                            if ntile is None or ntile.tile_type != TileType.WATER:
                                is_shore = True
                                break

                        if is_shore:
                            tile.water_depth = 0.0
                            shore_tiles.append(tile)
                        else:
                            tile.water_depth = -1.0  # Пока не посчитано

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

                ntile = grid.get_tile(ntx, nty)
                if ntile is None or ntile.tile_type != TileType.WATER:
                    continue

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

    def _generate_resource_veins(self, grid: Grid, tile_type: int,
                                  num_veins: int, scale: float = 0.08,
                                  threshold: float = 0.62):
        """
        Генерация ресурсов через шум Перлина — неправильные жилы.
        Каждая жила имеет свой центр и радиус влияния.
        Шум определяет форму жилы внутри радиуса.
        """
        amount_min = WORLD_GEN['resource_min_amount']
        amount_max = WORLD_GEN['resource_max_amount']

        # Уникальное смещение шума для каждого типа ресурса
        noise_offset_x = tile_type * 137.5
        noise_offset_y = tile_type * 89.3

        placed = 0
        attempts = 0

        while placed < num_veins and attempts < num_veins * 15:
            attempts += 1

            # Случайный центр жилы
            margin = 20
            cx = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            cy = self.rng.randint(margin, WORLD_SIZE_TILES - margin)

            if self._is_near_spawn(cx, cy):
                continue

            # Радиус влияния жилы (больше чем старые кластеры)
            vein_radius = self.rng.randint(
                WORLD_GEN['cluster_min_radius'] + 2,
                WORLD_GEN['cluster_max_radius'] + 4
            )

            base_amount = self.rng.randint(amount_min, amount_max)
            count = 0

            for dy in range(-vein_radius, vein_radius + 1):
                for dx in range(-vein_radius, vein_radius + 1):
                    dist = math.sqrt(dx * dx + dy * dy)
                    if dist > vein_radius:
                        continue

                    tx = cx + dx
                    ty = cy + dy

                    if not grid.is_valid_tile(tx, ty):
                        continue

                    tile = grid.get_tile(tx, ty)
                    if tile is None or tile.is_water:
                        continue
                    # В зелёном биоме только трава, деревья и вода —
                    # рудные жилы не прорезают этот природный остров.
                    if tile.biome == BiomeType.GREEN:
                        continue

                    # Уже занято другим ресурсом
                    if tile.tile_type not in (TileType.GROUND, tile_type):
                        continue

                    # Шум определяет форму
                    n = self.noise.octave_noise(
                        (tx + noise_offset_x) * scale,
                        (ty + noise_offset_y) * scale,
                        octaves=3, persistence=0.55
                    )
                    n = (n + 1) / 2

                    # Чем ближе к центру, тем ниже порог (легче попасть)
                    dist_factor = dist / vein_radius
                    local_threshold = threshold - (1.0 - dist_factor) * 0.25

                    if n > local_threshold:
                        # Количество ресурса убывает к краям
                        edge_factor = (1.0 - dist_factor ** 1.5)
                        richness = self.noise.octave_noise(
                            tx * 0.15 + noise_offset_x,
                            ty * 0.15 + noise_offset_y,
                            octaves=2, persistence=0.5
                        )
                        richness = (richness + 1) / 2
                        jitter = 0.6 + richness * 0.8

                        amount = max(100, int(base_amount * edge_factor * jitter))
                        grid.set_tile_type(tx, ty, tile_type, amount)
                        count += 1

            if count > 0:
                placed += 1

    def _generate_resource(self, grid: Grid, tile_type: int,
                           num_clusters: int,
                           amount_min: int = None,
                           amount_max: int = None):
        """Старый метод для нефти (маленькие круглые пятна)."""
        if amount_min is None:
            amount_min = WORLD_GEN['resource_min_amount']
        if amount_max is None:
            amount_max = WORLD_GEN['resource_max_amount']

        placed = 0
        attempts = 0

        while placed < num_clusters and attempts < num_clusters * 10:
            attempts += 1
            margin = 20
            cx_tile = self.rng.randint(margin, WORLD_SIZE_TILES - margin)
            cy_tile = self.rng.randint(margin, WORLD_SIZE_TILES - margin)

            if self._is_near_spawn(cx_tile, cy_tile):
                continue

            radius = self.rng.randint(
                WORLD_GEN['cluster_min_radius'],
                WORLD_GEN['cluster_max_radius']
            )
            base_amount = self.rng.randint(amount_min, amount_max)
            count = 0

            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    dist = math.sqrt(dx * dx + dy * dy)
                    if dist > radius:
                        continue
                    tx = cx_tile + dx
                    ty = cy_tile + dy
                    if not grid.is_valid_tile(tx, ty):
                        continue
                    tile = grid.get_tile(tx, ty)
                    if tile is None or tile.is_water:
                        continue
                    if tile.biome == BiomeType.GREEN:
                        continue
                    edge_factor = 1.0 - (dist / radius) ** 2
                    jitter = self.rng.uniform(0.7, 1.3)
                    amount = max(100, int(base_amount * edge_factor * jitter))
                    grid.set_tile_type(tx, ty, tile_type, amount)
                    count += 1

            if count > 0:
                placed += 1

    def _generate_start_resources(self, grid: Grid):
        """Гарантированные ресурсы рядом со спавном."""
        sx, sy = self.spawn_x, self.spawn_y
        base_amount = 2000

        # Используем жилы даже для стартовых
        self._place_vein(grid, sx + 15, sy, TileType.COAL,
                         radius=5, amount=base_amount)
        self._place_vein(grid, sx - 15, sy - 10, TileType.IRON,
                         radius=6, amount=base_amount)
        self._place_vein(grid, sx + 10, sy + 15, TileType.COPPER,
                         radius=5, amount=base_amount)

        # Маленькое стартовое озеро — компактнее, чтобы вода не
        # доминировала вокруг первых ресурсов.
        lake_radius = 3
        for dy in range(-lake_radius, lake_radius + 1):
            for dx in range(-lake_radius, lake_radius + 1):
                dist = math.sqrt(dx * dx + dy * dy)
                if dist <= lake_radius:
                    tx, ty = sx - 20 + dx, sy + dy
                    if grid.is_valid_tile(tx, ty):
                        grid.set_tile_type(tx, ty, TileType.WATER)
                        tile = grid.get_tile(tx, ty)
                        if tile:
                            # Глубина пропорциональна расстоянию от края
                            depth = max(0.0, min(1.0,
                                (lake_radius - dist) / lake_radius))
                            tile.water_depth = depth
                            tile.color = tile._get_water_color()

    def _place_vein(self, grid: Grid, cx: int, cy: int,
                    tile_type: int, radius: int, amount: int):
        """Разместить одну жилу с неровными краями."""
        noise_off = tile_type * 200
        for dy in range(-radius - 2, radius + 3):
            for dx in range(-radius - 2, radius + 3):
                dist = math.sqrt(dx * dx + dy * dy)
                if dist > radius + 1:
                    continue

                tx, ty = cx + dx, cy + dy
                if not grid.is_valid_tile(tx, ty):
                    continue

                tile = grid.get_tile(tx, ty)
                if tile is None or tile.is_water:
                    continue
                if tile.biome == BiomeType.GREEN:
                    continue

                # Шум для неровных краёв
                n = self.noise.octave_noise(
                    (tx + noise_off) * 0.12,
                    (ty + noise_off) * 0.12,
                    octaves=2, persistence=0.6
                )
                n = (n + 1) / 2
                effective_radius = radius * (0.7 + n * 0.6)

                if dist <= effective_radius:
                    edge = 1.0 - (dist / effective_radius) ** 1.5
                    tile_amount = max(100, int(amount * edge * (0.7 + n * 0.6)))
                    grid.set_tile_type(tx, ty, tile_type, tile_amount)

    def _generate_forests(self, grid: Grid) -> list:
        scale = 0.06
        normal_threshold = 0.62
        green_threshold = 0.38
        trees_data = []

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
                            # В оазисе лес заметно плотнее, но не сплошной:
                            # между кронами остаются поля настоящей травы.
                            skip_chance = (
                                0.10 if green_strength >= 0.55
                                else 0.24 if green_strength >= 0.25
                                else 0.4
                            )
                            if self.rng.random() < skip_chance:
                                continue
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

        return trees_data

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
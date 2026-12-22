"""
save/save_system.py — Сохранение/загрузка мира в JSON.
"""
import json
import logging
import os
import time
from core.console import log_success
from paths import saves_path


SAVE_DIR = saves_path()
QUICKSAVE_FILENAME = 'quicksave.json'
logger = logging.getLogger("gearworks.save")


class SaveSystem:
    """Сохранение и загрузка полного состояния мира."""

    def __init__(self):
        os.makedirs(SAVE_DIR, exist_ok=True)

    @staticmethod
    def _save_path(filename: str) -> str:
        """Resolve a save filename while keeping it inside the save directory."""
        if (not isinstance(filename, str) or not filename
                or filename in ('.', '..') or os.path.isabs(filename)
                or '/' in filename or '\\' in filename):
            raise ValueError("save filename must be a simple filename")
        return os.path.join(SAVE_DIR, filename)

    def save(self, filename: str, game) -> bool:
        """Сохранить всё состояние мира."""
        try:
            filepath = self._save_path(filename)
            data = {
                'version': 5,
                'timestamp': time.time(),
                'seed': game.world_meta.get('seed', 0) if game.world_meta else 0,
                'spawn_tx': game.world_meta.get('spawn_tx', 512) if game.world_meta else 512,
                'spawn_ty': game.world_meta.get('spawn_ty', 512) if game.world_meta else 512,
                'world_name': getattr(game, 'world_name', 'World'),
                'world_save_filename': getattr(
                    game, 'world_save_filename', None),
                'player': game.player.to_dict(),
                'craft_queue': game.crafting.to_dict(),
                'grid': game.grid.to_dict(),
                'buildings': [b.to_dict() for b in game.grid.all_buildings],
                'trees': game.tree_manager.to_dict(),
                'pollution': game.pollution.to_dict(),
                'power': game.power_grid.to_dict(),
                'research': game.research.to_dict(),
                'biters': game.biters.to_dict(),
                'vehicles': game.vehicles.to_dict(),
                'dropped_items': (
                    game.dropped_items.to_dict()
                    if getattr(game, 'dropped_items', None) else []
                ),
                'combat_stats': game.combat.get_stats(),
                'multiplayer_inventories': dict(
                    getattr(game, 'multiplayer_inventories', {})
                ),
                # Читы привязаны к конкретному миру/сохранению, а не к игре.
                'cheats_enabled': bool(getattr(game, 'cheats_enabled', False)),
            }

            if game.rocket_silo:
                data['rocket_silo'] = game.rocket_silo.to_dict()

            # Пишем во временный файл и подменяем целиком: сбой посреди записи
            # не должен портить уже существующее сохранение.
            temp_path = filepath + '.tmp'
            try:
                with open(temp_path, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=None, ensure_ascii=False)
                os.replace(temp_path, filepath)
            finally:
                if os.path.exists(temp_path):
                    os.remove(temp_path)

            log_success(
                logger,
                "Saved game to '%s' (%d buildings, seed=%s).",
                filepath, len(data['buildings']), data.get('seed'),
            )
            return True
        except Exception:
            logger.exception("Failed to save game to '%s'.", filename)
            return False

    def load(self, filename: str, game) -> bool:
        """Загрузить состояние мира."""
        try:
            filepath = self._save_path(filename)
        except ValueError:
            logger.warning("Rejected invalid save filename: %r.", filename)
            return False
        if not os.path.exists(filepath):
            logger.warning("Save file not found: '%s'.", filepath)
            return False

        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)

            # Инициализируем мир заново
            from world.grid import Grid
            from world.trees import TreeManager
            from world.pollution import PollutionSystem
            from systems.power_grid import PowerGrid
            from systems.fluid_system import FluidSystem
            from systems.combat import CombatSystem
            from systems.biters import ParasiteManager
            from systems.research import ResearchSystem
            from systems.crafting import CraftingSystem
            from entities.player import Player
            from entities.dropped_items import DroppedItemManager
            from entities.vehicles import VehicleManager

            multiplayer_inventories = data.get('multiplayer_inventories', {})
            game.multiplayer_inventories = (
                multiplayer_inventories
                if isinstance(multiplayer_inventories, dict) else {}
            )

            game.grid = Grid(game.settings)
            game.grid.load_from_dict(data.get('grid', {}))

            # Здания регистрируют источники загрязнения при восстановлении.
            game.pollution = PollutionSystem(game.grid)

            # Восстанавливаем здания
            self._load_buildings(data.get('buildings', []), game)

            # Игрок
            pd = data.get('player', {})
            game.player = Player(pd.get('x', 512), pd.get('y', 512),
                                 pd.get('nickname', 'Engineer'))
            game.player.load_from_dict(pd)

            # Системы
            game.tree_manager = TreeManager(game.grid)
            game.tree_manager.load_from_dict(data.get('trees', []))

            game.pollution.load_from_dict(data.get('pollution', {}))

            game.power_grid = PowerGrid(game.grid)
            # Регистрируем столбы
            from systems.power_grid import SmallPowerPole, BigPowerPole, Substation
            for b in game.grid.all_buildings:
                if isinstance(b, (SmallPowerPole, BigPowerPole, Substation)):
                    game.power_grid.poles.append(b)
            game.power_grid.load_connections(data.get('power', {}))

            game.fluid_system = FluidSystem(game.grid)
            game.combat = CombatSystem()
            combat_stats = data.get('combat_stats')
            if isinstance(combat_stats, dict):
                game.combat.total_kills = int(combat_stats.get('total_kills', 0))
                game.combat.total_buildings_lost = int(
                    combat_stats.get('buildings_lost', 0)
                )
            game.biters = ParasiteManager(game.grid, game.pollution)
            game.biters.load_from_dict(data.get('biters', {}))
            game.research = ResearchSystem()
            game.research.load_from_dict(data.get('research', {}))
            game.crafting = CraftingSystem(game.research)
            game.crafting.load_from_dict(data.get('craft_queue', []))
            game.vehicles = VehicleManager()
            game.vehicles.load_from_dict(data.get('vehicles', []))

            if int(data.get('version', 0) or 0) < 5:
                self._add_stone_to_old_world(data, game)

            game.dropped_items = DroppedItemManager()
            game.dropped_items.load_from_dict(data.get('dropped_items', []))

            # Ракетная шахта (сбрасываем старую ссылку перед сканом)
            from buildings.rocket_silo import RocketSilo
            game.rocket_silo = None
            for b in game.grid.all_buildings:
                if isinstance(b, RocketSilo):
                    game.rocket_silo = b
                    break

            game.camera.snap_to(game.player.x, game.player.y)
            game.world_meta = {
                'seed': data.get('seed', 0),
                'spawn_tx': data.get('spawn_tx', 512),
                'spawn_ty': data.get('spawn_ty', 512),
            }
            game.world_name = str(data.get('world_name') or 'World')
            game.world_save_filename = self._world_filename(filename, data)

            # Читы — свойство сохранения: если в мире их не включали,
            # индикатор и плашка не появляются.
            game.set_cheats_state(bool(data.get('cheats_enabled', False)),
                                  show_banner=False)

            log_success(
                logger,
                "Loaded game from '%s' (seed=%s, %d buildings).",
                filepath, data.get('seed', 0), len(data.get('buildings', [])),
            )
            return True
        except Exception:
            logger.exception("Failed to load game from '%s'.", filepath)
            return False

    @staticmethod
    def _add_stone_to_old_world(data: dict, game):
        """Миры до пятой версии созданы без камня — разложить его сейчас."""
        from config import TILE_SIZE
        from world.world_gen import WorldGenerator

        generator = WorldGenerator(seed=data.get('seed', 0))
        generator.spawn_x = int(data.get('spawn_tx', 512))
        generator.spawn_y = int(data.get('spawn_ty', 512))
        generator.generate_stone(
            game.grid,
            [(int(tree.wx // TILE_SIZE), int(tree.wy // TILE_SIZE))
             for tree in game.tree_manager.trees],
            [(colony.tx, colony.ty) for colony in game.biters.colonies],
        )
        logger.info("Added stone deposits to a world saved before version 5.")

    def _world_filename(self, filename: str, data: dict) -> str:
        """Файл, в который мир сохраняется дальше.

        Быстрое сохранение — общий для всех миров слот: после F9 обычное
        сохранение должно идти в файл своего мира, а не в quicksave.json.
        """
        original = data.get('world_save_filename')
        if filename != QUICKSAVE_FILENAME or not original:
            return filename
        try:
            self._save_path(original)
        except ValueError:
            return filename
        return original

    def _load_buildings(self, buildings_data: list, game):
        """Восстановить здания из сохранения."""
        from core.game import BUILDING_CLASSES
        from config import Direction

        for bd in buildings_data:
            item_type = bd.get('type')
            tx = bd.get('tx', 0)
            ty = bd.get('ty', 0)
            rotation = bd.get('rotation', Direction.NORTH)

            if item_type in BUILDING_CLASSES:
                building = BUILDING_CLASSES[item_type](tx, ty, rotation)
                building.load_from_dict(bd)
                game.grid.place_building(building, tx, ty)

                if hasattr(building, 'pollution_rate') and building.pollution_rate > 0:
                    game.pollution.register_source(building)

    def get_save_list(self) -> list:
        """Список файлов сохранений."""
        saves = []
        for f in os.listdir(SAVE_DIR):
            if f.endswith('.json'):
                path = os.path.join(SAVE_DIR, f)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                saves.append({
                    'filename': f,
                    'name': os.path.splitext(f)[0].replace('_', ' '),
                    'size': stat.st_size,
                    'modified': stat.st_mtime,
                })
        saves.sort(key=lambda s: s['modified'], reverse=True)
        return saves

    def delete_save(self, filename: str):
        try:
            path = self._save_path(filename)
        except ValueError:
            logger.warning("Rejected invalid save filename: %r.", filename)
            return False
        if os.path.exists(path):
            os.remove(path)
            return True
        return False

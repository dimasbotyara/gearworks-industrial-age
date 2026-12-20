"""Нельзя строить на игроке/транспорте + автовыход из замурованного состояния.

Раньше ``Grid.can_place_building`` проверял только карту и другие здания,
поэтому здание можно было поставить ровно на себя. Клетка со зданием
непроходима, игрок 10 px внутри неё — навсегда заперт: ни сдвинуться, ни
снести (снос требует попадания в здание из мира).

Здесь проверяются три вещи:

* валидация места для всех путей постройки (локальный игрок, удалённые
  игроки, транспорт, серверный пакет BUILD);
* «спасательная сеть»: 2 секунды полной неподвижности при нажатых клавишах
  или замурованный тайл — и тело переносится на ближайшую безопасную клетку;
* жёсткий предел переноса (не больше UNSTICK_SEARCH_TILES клеток), чтобы
  механику нельзя было использовать как телепорт.
"""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import types
import unittest

import pygame

from config import DEFAULT_SETTINGS, Direction, ItemType, TILE_SIZE, TileType
from core.game import (Game, GameState, UNSTICK_DELAY_SECONDS,
                       UNSTICK_SEARCH_TILES)
from entities.inventory import ItemStack
from entities.player import Player
from entities.vehicles import Car, VehicleManager
from network.server import GameServer
from world.grid import Grid


class MemorySettings:
    def save(self, settings):
        pass


def make_game():
    settings = dict(DEFAULT_SETTINGS, language='ru', first_launch=False)
    game = Game(pygame.display.get_surface(), pygame.time.Clock(),
                settings, MemorySettings())
    game.grid = Grid(settings)
    game.player = Player(20 * TILE_SIZE + 16, 20 * TILE_SIZE + 16, 'Tester')
    game.state = GameState.PLAYING
    return game


def fill_water(grid, cx, cy, radius):
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            grid.set_tile_type(cx + dx, cy + dy, TileType.WATER)


class BuildOccupancyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((640, 480))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.game = make_game()
        self.player = self.game.player
        self.tx = int(self.player.x // TILE_SIZE)
        self.ty = int(self.player.y // TILE_SIZE)

    # ---- корень проблемы ----
    def test_grid_alone_allows_building_on_player(self):
        """Сетка сама по себе всё ещё разрешает — защита живёт выше."""
        can, _reason = self.game.grid.can_place_building(
            self.tx, self.ty, ItemType.WALL)
        self.assertTrue(can)

    def test_blocker_reports_player_on_own_tile(self):
        self.assertEqual(
            self.game.building_body_blocker(self.tx, self.ty, ItemType.WALL),
            'build_on_player')

    def test_blocker_ignores_free_tile(self):
        self.assertIsNone(
            self.game.building_body_blocker(self.tx + 3, self.ty + 3,
                                            ItemType.WALL))

    def test_blocker_sees_big_building_edge(self):
        """Игрок на краю тайла под 3x3 зданием тоже задевается."""
        self.player.x = (self.tx + 2) * TILE_SIZE + 30
        self.player.y = (self.ty + 2) * TILE_SIZE + 30
        blocker = self.game.building_body_blocker(
            self.tx, self.ty, ItemType.STEAM_TURBINE)
        self.assertEqual(blocker, 'build_on_player')

    def test_blocker_respects_rotation(self):
        """Повёрнутое здание занимает другие клетки — и проверка тоже."""
        rect_ns = self.game._footprint_rect(self.tx, self.ty,
                                            ItemType.TURRET_FLAME,
                                            Direction.NORTH)
        rect_ew = self.game._footprint_rect(self.tx, self.ty,
                                            ItemType.TURRET_FLAME,
                                            Direction.EAST)
        # 3x2 в одну сторону и 2x3 в другую.
        self.assertGreater(rect_ns[2] - rect_ns[0], rect_ns[3] - rect_ns[1])
        self.assertLess(rect_ew[2] - rect_ew[0], rect_ew[3] - rect_ew[1])

    # ---- сам обработчик постройки ----
    def test_handle_build_refuses_under_self(self):
        self.player.inventory.slots[0] = ItemStack(ItemType.WALL, 5)
        inp = self.game.input
        inp.build_item = ItemType.WALL
        inp.build_rotation = Direction.NORTH
        inp.build_ghost_tx = self.tx
        inp.build_ghost_ty = self.ty
        self.game._handle_build()
        self.assertIsNone(self.game.grid.get_building_at(self.tx, self.ty))
        self.assertTrue(self.player.inventory.has_item(ItemType.WALL))
        self.assertEqual(
            self.player.inventory.slots[0].count, 5)

    def test_handle_build_works_next_to_player(self):
        self.player.inventory.slots[0] = ItemStack(ItemType.WALL, 5)
        inp = self.game.input
        inp.build_item = ItemType.WALL
        inp.build_rotation = Direction.NORTH
        inp.build_ghost_tx = self.tx + 2
        inp.build_ghost_ty = self.ty
        self.game._handle_build()
        self.assertIsNotNone(
            self.game.grid.get_building_at(self.tx + 2, self.ty))

    # ---- транспорт и другие игроки ----
    def test_vehicle_blocks_building(self):
        self.game.vehicles = VehicleManager()
        car = Car(self.tx * TILE_SIZE + 16, (self.ty + 2) * TILE_SIZE + 16)
        self.game.vehicles.add_vehicle(car)
        self.assertEqual(
            self.game.building_body_blocker(self.tx, self.ty + 2,
                                            ItemType.WALL),
            'build_on_vehicle')

    def test_remote_player_blocks_building(self):
        remote = types.SimpleNamespace(x=(self.tx + 4) * TILE_SIZE + 16,
                                       y=self.ty * TILE_SIZE + 16,
                                       in_vehicle=None)
        self.game.network_client = types.SimpleNamespace(
            remote_players={'peer': remote})
        self.assertEqual(
            self.game.building_body_blocker(self.tx + 4, self.ty,
                                            ItemType.WALL),
            'build_on_player')

    # ---- серверный пакет ----
    def test_server_rejects_build_on_player(self):
        server = types.SimpleNamespace(game=self.game)
        self.assertFalse(GameServer._apply_build(
            server, {'item': ItemType.WALL, 'tx': self.tx, 'ty': self.ty,
                     'r': Direction.NORTH}))
        self.assertIsNone(self.game.grid.get_building_at(self.tx, self.ty))

    def test_server_applies_clear_build(self):
        server = types.SimpleNamespace(game=self.game)
        self.assertTrue(GameServer._apply_build(
            server, {'item': ItemType.WALL, 'tx': self.tx + 3,
                     'ty': self.ty + 3, 'r': Direction.NORTH}))
        self.assertIsNotNone(
            self.game.grid.get_building_at(self.tx + 3, self.ty + 3))


class UnstuckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((640, 480))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def setUp(self):
        self.game = make_game()
        self.player = self.game.player
        self.tx = int(self.player.x // TILE_SIZE)
        self.ty = int(self.player.y // TILE_SIZE)
        self.start = (self.player.x, self.player.y)

    def _bury_player(self):
        """Замуровать игрока: поставить стену прямо в его клетку."""
        from buildings.building_base import Building
        building = Building(self.tx, self.ty, Direction.NORTH)
        self.assertTrue(self.game.grid.place_building(
            building, self.tx, self.ty))

    def _tick(self, seconds, dt=1 / 60):
        steps = int(round(seconds / dt))
        for _ in range(steps):
            self.game._update_unstick(dt)

    def _press_move(self, key='right'):
        self.game.input.keys[key] = True

    def test_buried_player_is_detected(self):
        self._bury_player()
        self.assertTrue(self.game.is_entity_stuck())

    def test_free_player_is_not_stuck(self):
        self.assertFalse(self.game.is_entity_stuck())

    def test_buried_player_is_rescued_after_delay(self):
        self._bury_player()
        self._tick(UNSTICK_DELAY_SECONDS - 0.3)
        self.assertEqual((self.player.x, self.player.y), self.start)
        self._tick(0.5)
        self.assertFalse(self.game._body_is_blocked(
            self.player.x, self.player.y, self.player.radius))
        self.assertNotEqual((self.player.x, self.player.y), self.start)

    def test_rescue_distance_is_short(self):
        self._bury_player()
        self.game.rescue_stuck_entity()
        distance = ((self.player.x - self.start[0]) ** 2 +
                    (self.player.y - self.start[1]) ** 2) ** 0.5
        self.assertLessEqual(distance,
                             UNSTICK_SEARCH_TILES * TILE_SIZE * 1.5)
        self.assertGreater(distance, 0)

    def test_rescue_lands_on_passable_tile(self):
        self._bury_player()
        self.game.rescue_stuck_entity()
        self.assertTrue(self.game.grid.is_passable(
            int(self.player.x // TILE_SIZE),
            int(self.player.y // TILE_SIZE)))

    def test_rescue_does_nothing_when_free(self):
        self.assertFalse(self.game.rescue_stuck_entity())
        self.assertEqual((self.player.x, self.player.y), self.start)

    def test_wall_does_not_trigger_rescue(self):
        """Обычная стена рядом — не повод телепортироваться."""
        from buildings.building_base import Building
        wall = Building(self.tx + 1, self.ty, Direction.NORTH)
        self.game.grid.place_building(wall, self.tx + 1, self.ty)
        self._press_move()
        self._tick(UNSTICK_DELAY_SECONDS + 1.0)
        self.assertEqual((self.player.x, self.player.y), self.start)

    def test_idle_player_is_not_rescued(self):
        """Стоять без клавиш можно сколько угодно."""
        self._press_move()
        self.game.input.keys['right'] = False
        self._tick(UNSTICK_DELAY_SECONDS + 1.0)
        self.assertEqual((self.player.x, self.player.y), self.start)

    def test_no_safe_spot_keeps_player_in_place(self):
        """Если в радиусе поиска всё занято, игрок остаётся где был."""
        fill_water(self.game.grid, self.tx, self.ty,
                   UNSTICK_SEARCH_TILES + 2)
        # Островок под ногами, вокруг вода на весь радиус поиска.
        self.game.grid.set_tile_type(self.tx, self.ty, TileType.GROUND)
        self.assertFalse(self.game.rescue_stuck_entity())
        self.assertEqual((self.player.x, self.player.y), self.start)

    def test_cooldown_blocks_repeat_rescue(self):
        self._bury_player()
        self.assertTrue(self.game.rescue_stuck_entity())
        self.assertGreater(self.game._unstick_cooldown, 0.0)
        before = (self.player.x, self.player.y)
        self.assertFalse(self.game.rescue_stuck_entity())
        self.assertEqual((self.player.x, self.player.y), before)

    def test_noclip_player_is_never_rescued(self):
        self._bury_player()
        self.player.noclip = True
        self._tick(UNSTICK_DELAY_SECONDS + 1.0)
        self.assertEqual((self.player.x, self.player.y), self.start)


if __name__ == '__main__':
    unittest.main()

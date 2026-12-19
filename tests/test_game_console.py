"""Tests for the in-game console, bilingual commands and per-save cheats."""
import os
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')

import tempfile
import unittest
from unittest.mock import patch

import pygame

from config import DEFAULT_SETTINGS, GAME_VERSION, ItemType
from core.system_info import collect_system_info
from core.game import Game
from core.translations import set_language, t
from entities.player import Player
from systems.biters import ParasiteManager
from systems.combat import CombatSystem
from systems.crafting import CraftingSystem
from systems.fluid_system import FluidSystem
from systems.power_grid import PowerGrid
from systems.research import ResearchSystem
from world.grid import Grid
from world.pollution import PollutionSystem
from world.trees import TreeManager
from entities.vehicles import VehicleManager


class MemorySettings:
    def save(self, settings):
        pass


def make_game():
    settings = dict(DEFAULT_SETTINGS)
    settings['language'] = 'en'
    game = Game(pygame.display.get_surface(), pygame.time.Clock(), settings,
                MemorySettings())
    game.grid = Grid(settings)
    game.player = Player(20 * 32 + 16, 20 * 32 + 16, 'Tester')
    game.tree_manager = TreeManager(game.grid)
    game.pollution = PollutionSystem(game.grid)
    game.power_grid = PowerGrid(game.grid)
    game.fluid_system = FluidSystem(game.grid)
    game.combat = CombatSystem()
    game.biters = ParasiteManager(game.grid, game.pollution)
    game.research = ResearchSystem()
    game.crafting = CraftingSystem(game.research)
    game.vehicles = VehicleManager()
    game.world_meta = {'seed': 12345, 'spawn_tx': 20, 'spawn_ty': 20}
    return game


def run(game, line):
    """Execute a console line and return the joined console log."""
    game.console.registry.execute(game.console, game, line)
    return "\n".join(text for text, _kind, _ts in game.console.log_lines)


class ConsoleAliasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_commands_have_russian_and_english_aliases(self):
        game = make_game()
        registry = game.console.registry
        # disconnect=leave=quit=q=отключиться=выйти=выход
        canonical = registry.resolve('disconnect')
        self.assertIsNotNone(canonical)
        for alias in ('leave', 'quit', 'q', 'отключиться', 'выйти', 'выход'):
            self.assertIs(registry.resolve(alias), canonical,
                          f"alias '{alias}' must map to the same command")
        # give=выдать=add=добавить
        give = registry.resolve('give')
        for alias in ('выдать', 'add', 'добавить'):
            self.assertIs(registry.resolve(alias), give)
        # help=помощь=h=?
        help_cmd = registry.resolve('help')
        for alias in ('помощь', 'h', '?', 'commands', 'команды'):
            self.assertIs(registry.resolve(alias), help_cmd)

    def test_registry_contains_a_huge_amount_of_commands(self):
        game = make_game()
        registry = game.console.registry
        self.assertGreaterEqual(len(registry.commands), 60)
        names = sum(len(cmd.names) for cmd in registry.commands)
        self.assertGreaterEqual(names, 150)

    def test_help_is_localized(self):
        game = make_game()
        set_language('ru')
        try:
            out = run(game, 'help')
            self.assertIn('Команды', out)
            self.assertIn('Требуются читы', out)
            out = run(game, 'help give')
            self.assertIn('Использование', out)
            self.assertIn('Псевдонимы', out)
        finally:
            set_language('en')
        game2 = make_game()
        out = run(game2, 'help')
        self.assertIn('Commands:', out)


class CheatsGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_cheat_commands_are_blocked_before_activation(self):
        game = make_game()
        out = run(game, 'give iron_ore 100')
        self.assertIn(t('console_cheats_required'), out)
        self.assertEqual(game.player.inventory.count_item(ItemType.IRON_ORE), 0)
        self.assertFalse(game.cheats_enabled)

    def test_activation_command_enables_cheats_and_shows_banner(self):
        game = make_game()
        out = run(game, 'читы')  # русская команда активации
        self.assertTrue(game.cheats_enabled)
        self.assertAlmostEqual(game.cheats_banner_timer, 5.0)
        self.assertIn(t('console_cheats_enabled'), out)

        # Повторная активация не сбрасывает таймер и не дублирует эффект.
        game.cheats_banner_timer = 2.0
        out = run(game, 'cheats')
        self.assertIn(t('console_cheats_already'), out)
        self.assertAlmostEqual(game.cheats_banner_timer, 2.0)

    def test_cheats_activation_notifies_all_players_in_multiplayer(self):
        game = make_game()

        class StubServer:
            def __init__(self):
                self.messages = []

            def queue_broadcast(self, message):
                self.messages.append(message)

        stub = StubServer()
        game.network_server = stub
        run(game, 'cheats')
        self.assertTrue(game.cheats_enabled)
        self.assertEqual(len(stub.messages), 1,
                         'host must broadcast the cheats event to all clients')

    def test_non_cheat_commands_work_without_cheats(self):
        game = make_game()
        out = run(game, 'definitely_unknown_cmd')  # неизвестная команда
        self.assertIn('Unknown command', out)
        self.assertFalse(game.cheats_enabled)

        out = run(game, 'fps on')
        self.assertIn('FPS', out)
        self.assertTrue(game.show_fps)

        out = run(game, 'zoom 2')
        self.assertIn('2.00', out)

        out = run(game, 'items iron')
        self.assertIn('iron_ore', out)

        out = run(game, 'god')  # чит — должен быть заблокирован
        self.assertIn(t('console_cheats_required'), out)
        self.assertFalse(game.player.god_mode)

    def test_give_take_and_toggles_after_activation(self):
        game = make_game()
        run(game, 'cheats')
        run(game, 'give iron_ore 100')
        self.assertEqual(game.player.inventory.count_item(ItemType.IRON_ORE), 100)
        run(game, 'забрать iron_ore 40')
        self.assertEqual(game.player.inventory.count_item(ItemType.IRON_ORE), 60)

        run(game, 'god')
        self.assertTrue(game.player.god_mode)
        game.player.take_damage(50)
        self.assertEqual(game.player.health, game.player.max_health)

        run(game, 'speed 2')
        self.assertAlmostEqual(game.player.speed,
                               __import__('config').PLAYER_SPEED * 2)

        run(game, 'heal 10')
        self.assertEqual(game.player.health, game.player.max_health)


class CheatsSaveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_cheats_state_persists_per_save_not_globally(self):
        from save import save_system
        game = make_game()
        run(game, 'cheats')
        self.assertTrue(game.cheats_enabled)

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(save_system, 'SAVE_DIR', tmp):
                game.save_game('world_a.json')

                # Новый мир: читы выключены, плашки нет.
                fresh = make_game()
                self.assertFalse(fresh.cheats_enabled)

                # Загрузка мира, где читы включали: индикатор есть, плашки нет.
                fresh.load_game('world_a.json')
                self.assertTrue(fresh.cheats_enabled)
                self.assertEqual(fresh.cheats_banner_timer, 0.0,
                                 'loading a save must never show the banner')

    def test_loading_save_without_cheats_shows_nothing(self):
        from save import save_system
        game = make_game()
        self.assertFalse(game.cheats_enabled)

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(save_system, 'SAVE_DIR', tmp):
                game.save_game('clean.json')

                dirty = make_game()
                dirty.cheats_enabled = True
                dirty.cheats_banner_timer = 5.0
                dirty.load_game('clean.json')
                self.assertFalse(dirty.cheats_enabled,
                                 'a world without cheats must load without them')
                self.assertEqual(dirty.cheats_banner_timer, 0.0)


class ConsoleLanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()
        set_language('en')

    def test_log_language_follows_game_language(self):
        game = make_game()
        set_language('ru')
        out = run(game, 'нетакаякоманда')
        self.assertIn('Неизвестная команда', out)

        set_language('en')
        game2 = make_game()
        out = run(game2, 'nosuchcommand')
        self.assertIn('Unknown command', out)

    def test_language_command_switches_output(self):
        game = make_game()
        run(game, 'language ru')
        self.assertEqual(game.settings['language'], 'ru')
        out = run(game, 'нетакаякоманда')
        self.assertIn('Неизвестная команда', out)
        run(game, 'language en')
        out = run(game, 'nosuchcommand')
        self.assertIn('Unknown command', out)


class ConsoleScrollTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_mouse_wheel_up_scrolls_to_older_lines(self):
        game = make_game()
        console = game.console
        console.open()
        for i in range(60):
            console.log(f"line {i}", "info")
        self.assertEqual(console.scroll, 0)

        # Колесо вверх (y > 0) — к старым сообщениям.
        game.input.mouse_wheel = 1
        console.handle_input()
        self.assertGreater(console.scroll, 0,
                           'wheel up must move the view to older lines')

        # Колесо вниз (y < 0) — обратно к новым.
        game.input.mouse_wheel = -2
        console.handle_input()
        self.assertEqual(console.scroll, 0,
                         'wheel down must move back to the newest lines')
        console.close()

    def test_pageup_pagedown_match_wheel_direction(self):
        game = make_game()
        console = game.console
        console.open()
        for i in range(60):
            console.log(f"line {i}", "info")

        game.input.actions['text_pageup'] = True
        console.handle_input()
        up = console.scroll
        self.assertGreater(up, 0, 'PageUp must show older lines')

        game.input.actions.clear()
        game.input.actions['text_pagedown'] = True
        console.handle_input()
        self.assertLess(console.scroll, up,
                        'PageDown must move back towards newer lines')
        console.close()


class ConsoleSystemCommandTests(unittest.TestCase):
    """Команды ``version`` и ``sysinfo`` показывают версию и железо."""

    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_version_command_reports_game_version(self):
        game = make_game()
        output = run(game, 'version')
        self.assertIn(GAME_VERSION, output)

    def test_sysinfo_command_reports_cpu_gpu_and_os(self):
        game = make_game()
        output = run(game, 'sysinfo')
        info = collect_system_info()
        # Подписи зависят от языка интерфейса — принимаем оба варианта.
        self.assertTrue('CPU:' in output or 'ЦП:' in output, output)
        self.assertTrue('GPU:' in output or 'ГП:' in output, output)
        self.assertIn(str(info['os']), output)


if __name__ == '__main__':
    unittest.main()

"""
core/command_registry.py — Команды внутриигровой консоли.

Каждая команда имеет каноническое имя и набор псевдонимов на русском и
англиком (например: disconnect=leave=quit=q=отключиться=выйти). Часть
команд доступна всегда (настройки, UI, сохранения), часть требует
включённых читов (`cheats` / `читы`) — они помечены ``requires_cheats``.

Весь вывод локализуется через ``core.translations.t``, поэтому язык лога
консоли всегда совпадает с языком игры.
"""
import logging
import os
import random
import re
from dataclasses import dataclass
from typing import Callable, Optional

from config import (
    GAME_VERSION, RESEARCH_TREE, PLAYER_SPEED, TILE_SIZE, WINDOW_TITLE,
    ItemType,
)
from core.system_info import collect_system_info
from core.translations import t


logger = logging.getLogger("gearworks.commands")


# ============================================================
# КАТЕГОРИИ
# ============================================================
CAT_GENERAL = "console_cat_general"
CAT_SESSION = "console_cat_session"
CAT_UI = "console_cat_ui"
CAT_SETTINGS = "console_cat_settings"
CAT_SAVES = "console_cat_saves"
CAT_INFO = "console_cat_info"
CAT_PLAYER = "console_cat_cheats_player"
CAT_WORLD = "console_cat_cheats_world"
CAT_ENEMIES = "console_cat_cheats_enemies"
CAT_MISC = "console_cat_cheats_misc"

CATEGORY_ORDER = (
    CAT_GENERAL, CAT_SESSION, CAT_UI, CAT_SETTINGS, CAT_SAVES,
    CAT_INFO, CAT_PLAYER, CAT_WORLD, CAT_ENEMIES, CAT_MISC,
)


@dataclass
class Command:
    """Описание команды консоли."""
    names: tuple            # каноническое имя + псевдонимы (в нижнем регистре)
    usage: str              # шаблон использования (одинаков для всех языков)
    help_key: str           # ключ перевода описания
    handler: Callable       # handler(ctx, args: list[str])
    category: str           # ключ перевода категории
    requires_cheats: bool = False

    @property
    def canonical(self) -> str:
        return self.names[0]


class ConsoleContext:
    """Контекст выполнения команды: игра + вывод в консоль."""

    def __init__(self, game, console):
        self.game = game
        self.console = console

    def out(self, key: str, kind: str = "info", **fmt):
        self.console.log_t(key, kind, **fmt)


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ РАЗБОРЩИКИ
# ============================================================
def _parse_int(ctx: ConsoleContext, raw: Optional[str], default: Optional[int] = None,
               lo: Optional[int] = None, hi: Optional[int] = None) -> Optional[int]:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        if raw is None:
            return default
        ctx.out("console_bad_number", "error", value=raw)
        return None
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def _parse_float(ctx: ConsoleContext, raw: Optional[str],
                 default: Optional[float] = None,
                 lo: Optional[float] = None,
                 hi: Optional[float] = None) -> Optional[float]:
    try:
        value = float(str(raw).strip().replace(',', '.'))
    except (TypeError, ValueError):
        if raw is None:
            return default
        ctx.out("console_bad_number", "error", value=raw)
        return None
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


_TRUE_WORDS = {"on", "true", "1", "вкл", "включить", "да", "yes", "y"}
_FALSE_WORDS = {"off", "false", "0", "выкл", "выключить", "нет", "no", "n"}


def _parse_toggle(ctx: ConsoleContext, raw: Optional[str],
                  current: bool) -> Optional[bool]:
    if raw is None:
        return not current
    word = str(raw).strip().lower()
    if word in _TRUE_WORDS:
        return True
    if word in _FALSE_WORDS:
        return False
    ctx.out("console_bad_args", "error", usage="on|off")
    return None


_ITEM_INDEX = None


def _item_index() -> dict:
    """Индекс предметов: код, имя константы и человекочитаемое имя."""
    global _ITEM_INDEX
    if _ITEM_INDEX is None:
        from entities.items import ITEM_NAMES
        index = {}
        for attr in dir(ItemType):
            if attr.startswith("_"):
                continue
            code = getattr(ItemType, attr)
            if not isinstance(code, str):
                continue
            index[code.lower()] = code
            index[attr.lower()] = code
            name = ITEM_NAMES.get(code, "")
            if name:
                index[name.lower()] = code
        _ITEM_INDEX = index
    return _ITEM_INDEX


def _resolve_item(code: str) -> Optional[str]:
    return _item_index().get(str(code).strip().lower())


def _item_label(item_code: str) -> tuple:
    from entities.items import ITEM_NAMES
    return item_code, ITEM_NAMES.get(item_code, item_code)


_SPECIES_ALIASES = {
    "sporeling": "sporeling", "small": "sporeling", "споровик": "sporeling",
    "stalker": "stalker", "medium": "stalker", "охотник": "stalker",
    "mauler": "mauler", "big": "mauler", "крушитель": "mauler",
    "guardian": "guardian", "behemoth": "guardian", "страж": "guardian",
}


def _format_duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _sanitize_save_name(name: Optional[str]) -> str:
    name = (name or "savegame").strip()
    name = os.path.basename(name)
    name = re.sub(r"[^\w\-.Ѐ-ӿ]", "_", name)
    if not name.endswith(".json"):
        name += ".json"
    return name or "savegame.json"


def _teleport(ctx: ConsoleContext, x: float, y: float):
    game = ctx.game
    if game.player.in_vehicle:
        vehicle = game.player.in_vehicle
        vehicle.x, vehicle.y = float(x), float(y)
        vehicle.velocity = 0.0
    game.player.x, game.player.y = float(x), float(y)
    game.camera.snap_to(game.player.x, game.player.y)
    ctx.out("console_teleported", "success", x=x, y=y)


# ============================================================
# ОБЩИЕ КОМАНДЫ
# ============================================================
def _cmd_help(ctx: ConsoleContext, args: list):
    console = ctx.console
    if args:
        cmd = console.registry.resolve(args[0])
        if cmd is None:
            ctx.out("console_help_unknown", "error", cmd=args[0])
            return
        console.log(f"{cmd.canonical} — {t(cmd.help_key)}", "info")
        ctx.out("console_help_usage", "info", usage=cmd.usage)
        aliases = ", ".join(a for a in cmd.names[1:]) or "—"
        ctx.out("console_help_aliases", "info", aliases=aliases)
        ctx.out("console_label_cheats" if cmd.requires_cheats
                else "console_label_nocheats",
                "warn" if cmd.requires_cheats else "info")
        return

    commands = console.registry.commands
    ctx.out("console_help_header", "info", count=len(commands))
    for category in CATEGORY_ORDER:
        group = [c for c in commands if c.category == category]
        if not group:
            continue
        console.log(f"— {t(category)} —", "echo")
        for cmd in sorted(group, key=lambda c: c.canonical):
            mark = "*" if cmd.requires_cheats else " "
            console.log(f" {mark} {cmd.usage} — {t(cmd.help_key)}", "info")
    console.log("* " + t("console_label_cheats"), "warn")


def _cmd_clear(ctx: ConsoleContext, args: list):
    ctx.console.log_lines.clear()
    ctx.console.scroll = 0
    ctx.out("console_cleared", "info")


def _cmd_cheats(ctx: ConsoleContext, args: list):
    game = ctx.game
    if game.cheats_enabled:
        ctx.out("console_cheats_already", "info")
        return
    game.enable_cheats()
    ctx.out("console_cheats_enabled", "success")


def _cmd_history(ctx: ConsoleContext, args: list):
    if not ctx.console.history:
        ctx.out("console_history_empty", "info")
        return
    for i, line in enumerate(ctx.console.history, 1):
        ctx.console.log(f"{i:>3}. {line}", "info")


def _cmd_version(ctx: ConsoleContext, args: list):
    ctx.out("console_version", "info", title=WINDOW_TITLE,
            version=GAME_VERSION)


def _cmd_sysinfo(ctx: ConsoleContext, args: list):
    info = collect_system_info()
    ctx.out("console_system", "info",
            os=info.get("os") or "unknown",
            cpu=info.get("cpu") or "unknown",
            gpu=info.get("gpu") or "unknown")


def _cmd_roll(ctx: ConsoleContext, args: list):
    sides = _parse_int(ctx, args[0] if args else None, default=6, lo=2, hi=1000000)
    if sides is None:
        return
    ctx.out("console_roll", "info", sides=sides,
            result=random.randint(1, sides))


def _cmd_flip(ctx: ConsoleContext, args: list):
    ctx.out("console_flip_heads" if random.random() < 0.5 else "console_flip_tails",
            "info")


# ============================================================
# МУЛЬТИПЛЕЕР / СЕССИЯ
# ============================================================
def _cmd_disconnect(ctx: ConsoleContext, args: list):
    game = ctx.game
    had_network = bool(game.network_client or game.network_server)
    game.disconnect_network()
    game._pause_screen = 'main'
    game.menu.screen = 'main'
    from core.game import GameState
    game.state = GameState.MENU
    ctx.out("console_disconnected" if had_network else "console_disconnect_none",
            "warn")


def _cmd_players(ctx: ConsoleContext, args: list):
    game = ctx.game
    rows = []
    if game.network_server:
        rows.append(ctx.game.settings.get('nickname', 'Host')
                    + " [" + t("console_players_host") + "]")
        for info in game.network_server.clients.values():
            nick = str(info.get('nickname', info.get('id', '?')))
            rows.append(f"{nick} [{info.get('id', '?')}]")
    elif game.network_client and game.network_client.connected:
        nick = game.settings.get('nickname', 'Engineer')
        rows.append(t("console_players_self").format(nick=nick))
        for pid, remote in game.network_client.remote_players.items():
            rows.append(f"{remote.nickname} [{pid}]")
    else:
        ctx.out("console_players_single", "info")
        return
    ctx.out("console_players_header", "info", count=len(rows))
    for row in rows:
        ctx.console.log("  " + row, "info")


def _cmd_ping(ctx: ConsoleContext, args: list):
    client = ctx.game.network_client
    if client and getattr(client, 'connected', False):
        ctx.out("console_ping", "info", ms=int(getattr(client, 'ping', 0)))
    else:
        ctx.out("console_ping_none", "info")


def _cmd_say(ctx: ConsoleContext, args: list):
    game = ctx.game
    if not args:
        ctx.out("console_bad_args", "error", usage="say <message>")
        return
    text = " ".join(args)
    if game.network_server or (
            game.network_client and game.network_client.connected):
        game.chat.send(text)
    else:
        ctx.out("console_say_none", "warn")


# ============================================================
# ИНТЕРФЕЙС
# ============================================================
def _cmd_pause(ctx: ConsoleContext, args: list):
    from core.game import GameState
    ctx.game._pause_screen = 'main'
    ctx.game.state = GameState.PAUSED
    ctx.out("console_paused", "info")


def _cmd_resume(ctx: ConsoleContext, args: list):
    from core.game import GameState
    if ctx.game.state == GameState.PAUSED:
        ctx.game.state = GameState.PLAYING
        ctx.out("console_resumed", "info")
    else:
        ctx.out("console_resumed_already", "info")


def _cmd_inventory(ctx: ConsoleContext, args: list):
    from core.game import GameState
    ctx.game.state = GameState.INVENTORY
    ctx.out("console_inventory_open", "info")


def _cmd_close(ctx: ConsoleContext, args: list):
    from core.game import GameState
    game = ctx.game
    closed = False
    if game.building_ui.visible:
        game.building_ui.close()
        closed = True
    if game.state in (GameState.INVENTORY, GameState.PAUSED):
        game.state = GameState.PLAYING
        closed = True
    ctx.out("console_closed_ui" if closed else "console_nothing_to_close",
            "info")


def _cmd_debug(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None, game.debug_mode)
    if value is None:
        return
    game.debug_mode = value
    ctx.out("console_debug_on" if value else "console_debug_off", "info")


def _cmd_fps(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None, game.show_fps)
    if value is None:
        return
    game.show_fps = value
    game.settings['show_fps'] = value
    ctx.out("console_fps_on" if value else "console_fps_off", "info")


def _cmd_fullscreen(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None,
                          game.settings.get('fullscreen', False))
    if value is None:
        return
    if value != game.settings.get('fullscreen', False):
        if not value:
            game._windowed_size = game.screen.get_size()
        game.settings['fullscreen'] = value
        game._apply_display_mode()
    ctx.out("console_fullscreen_on" if value else "console_fullscreen_off", "info")


def _cmd_vsync(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None,
                          game.settings.get('vsync', True))
    if value is None:
        return
    game.settings['vsync'] = value
    game.settings_manager.save(game.settings)
    ctx.out("console_vsync_on" if value else "console_vsync_off", "info")


def _cmd_zoom(ctx: ConsoleContext, args: list):
    camera = ctx.game.camera
    if not args:
        ctx.out("console_zoom", "info", value=f"{camera.zoom:.2f}")
        return
    value = _parse_float(ctx, args[0], lo=camera.zoom_min, hi=camera.zoom_max)
    if value is None:
        return
    camera.zoom = value
    ctx.out("console_zoom", "info", value=f"{camera.zoom:.2f}")


def _cmd_grid(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None,
                          game.settings.get('show_grid', False))
    if value is None:
        return
    game.settings['show_grid'] = value
    if game.grid is not None:
        game.grid.show_grid = value
        game.grid.invalidate_render_cache()
    ctx.out("console_grid_on" if value else "console_grid_off", "info")


def _cmd_minimap(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None, game.show_minimap)
    if value is None:
        return
    game.show_minimap = value
    game.settings['show_minimap'] = value
    ctx.out("console_minimap_on" if value else "console_minimap_off", "info")


def _cmd_settings(ctx: ConsoleContext, args: list):
    from core.game import GameState
    ctx.game._pause_screen = 'settings'
    ctx.game.state = GameState.PAUSED
    ctx.out("console_settings_open", "info")


# ============================================================
# НАСТРОЙКИ
# ============================================================
def _set_volume(ctx: ConsoleContext, args: list, key: str, out_key: str):
    game = ctx.game
    if not args:
        value = int(round(float(game.settings.get(key, 0.0)) * 100))
        ctx.out(out_key, "info", value=value)
        return
    value = _parse_int(ctx, args[0], lo=0, hi=100)
    if value is None:
        return
    game.settings[key] = value / 100.0
    game.sound.update_volumes(game.settings)
    game.settings_manager.save(game.settings)
    ctx.out(out_key, "info", value=value)


def _cmd_volume(ctx: ConsoleContext, args: list):
    _set_volume(ctx, args, 'master_volume', 'console_set_volume')


def _cmd_music(ctx: ConsoleContext, args: list):
    _set_volume(ctx, args, 'music_volume', 'console_set_music')


def _cmd_sfx(ctx: ConsoleContext, args: list):
    _set_volume(ctx, args, 'sfx_volume', 'console_set_sfx')


def _cmd_particles(ctx: ConsoleContext, args: list):
    game = ctx.game
    if not args:
        value = int(round(float(game.settings.get('particle_density', 1.0)) * 100))
        ctx.out("console_set_particles", "info", value=value)
        return
    value = _parse_int(ctx, args[0], lo=0, hi=100)
    if value is None:
        return
    game.settings['particle_density'] = value / 100.0
    game.settings_manager.save(game.settings)
    ctx.out("console_set_particles", "info", value=value)


def _cmd_lowquality(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None,
                          game.settings.get('low_quality_mode', False))
    if value is None:
        return
    game.settings['low_quality_mode'] = value
    if game.grid is not None:
        game.grid.low_quality = value
        game.grid.invalidate_render_cache()
    game.settings_manager.save(game.settings)
    ctx.out("console_lowq_on" if value else "console_lowq_off", "info")


def _cmd_language(ctx: ConsoleContext, args: list):
    from core.translations import set_language
    game = ctx.game
    word = (args[0] if args else "").strip().lower()
    mapping = {
        "en": "en", "eng": "en", "english": "en", "англ": "en",
        "ru": "ru", "rus": "ru", "russian": "ru", "рус": "ru",
    }
    lang = mapping.get(word)
    if lang is None:
        ctx.out("console_language_bad", "error")
        return
    game.settings['language'] = lang
    set_language(lang)
    game.settings_manager.save(game.settings)
    if game._menu is not None:
        game._menu._update_texts()
    ctx.out("console_language_set", "success",
            lang=t("lang_" + lang))


def _cmd_nickname(ctx: ConsoleContext, args: list):
    game = ctx.game
    if not args:
        ctx.out("console_bad_args", "error", usage="nickname <name>")
        return
    nick = " ".join(args)[:24]
    game.settings['nickname'] = nick
    game.player.nickname = nick
    game.settings_manager.save(game.settings)
    ctx.out("console_nickname_set", "success", nick=nick)


def _cmd_mute(ctx: ConsoleContext, args: list):
    game = ctx.game
    # Общий флаг с экраном настроек: settings["muted"] — источник истины,
    # game.muted дублируется для быстрой проверки в игровом коде.
    muted = not (game.muted or game.settings.get('muted'))
    game.muted = muted
    game.settings['muted'] = muted
    if not muted and game._mute_restore_volume is not None:
        # Совместимость со старыми сохранениями: раньше mute обнулял
        # master_volume — возвращаем его при разmute.
        game.settings['master_volume'] = game._mute_restore_volume
        game._mute_restore_volume = None
    elif muted:
        game._mute_restore_volume = game.settings.get('master_volume', 0.7)
    game.sound.update_volumes(game.settings)
    if getattr(game, 'settings_manager', None) is not None:
        game.settings_manager.save(game.settings)
    ctx.out("console_mute_on" if muted else "console_mute_off", "info")


# ============================================================
# СОХРАНЕНИЯ
# ============================================================
def _cmd_save(ctx: ConsoleContext, args: list):
    default_name = getattr(ctx.game, 'world_save_filename', 'savegame.json')
    name = _sanitize_save_name(args[0] if args else default_name)
    from save.save_system import SaveSystem
    ok = SaveSystem().save(name, ctx.game)
    ctx.out("console_saved" if ok else "console_save_failed",
            "success" if ok else "error", name=name)


def _cmd_load(ctx: ConsoleContext, args: list):
    name = _sanitize_save_name(args[0] if args else "savegame")
    before = ctx.game.cheats_enabled
    ok = ctx.game.load_game(name)
    if not ok:
        ctx.out("console_load_failed", "error", name=name)
        return
    ctx.out("console_loaded", "success", name=name)
    # Плашка не показывается при загрузке — только индикатор в паузе.
    if before != ctx.game.cheats_enabled:
        logger.info("Save '%s' cheats flag: %s.", name, ctx.game.cheats_enabled)


def _cmd_quicksave(ctx: ConsoleContext, args: list):
    ctx.game.save_game("quicksave.json")
    ctx.out("console_quicksaved", "success")


def _cmd_quickload(ctx: ConsoleContext, args: list):
    if not ctx.game.load_game("quicksave.json"):
        ctx.out("console_load_failed", "error", name="quicksave.json")
        return
    ctx.out("console_quickloaded", "success")


def _cmd_saves(ctx: ConsoleContext, args: list):
    from save.save_system import SaveSystem
    import time
    saves = SaveSystem().get_save_list()
    if not saves:
        ctx.out("console_saves_empty", "info")
        return
    ctx.out("console_saves_header", "info", count=len(saves))
    for entry in saves[:20]:
        when = time.strftime("%Y-%m-%d %H:%M",
                             time.localtime(entry.get('modified', 0)))
        size_kb = max(1, int(entry.get('size', 0) / 1024))
        ctx.console.log("  " + t("console_saves_line").format(
            name=entry.get('filename', '?'), size=size_kb, time=when), "info")


# ============================================================
# ИНФОРМАЦИЯ
# ============================================================
def _cmd_time(ctx: ConsoleContext, args: list):
    ctx.out("console_time", "info",
            time=_format_duration(getattr(ctx.game, 'session_time', 0.0)))


def _cmd_seed(ctx: ConsoleContext, args: list):
    meta = ctx.game.world_meta or {}
    ctx.out("console_seed", "info", seed=meta.get('seed', 0))


def _cmd_position(ctx: ConsoleContext, args: list):
    player = ctx.game.player
    tx, ty = player.get_tile_pos()
    ctx.out("console_position", "info", x=player.x, y=player.y, tx=tx, ty=ty)


def _cmd_status(ctx: ConsoleContext, args: list):
    game = ctx.game
    ctx.out("console_status_header", "echo")
    ctx.out("console_status_cheats_on" if game.cheats_enabled
            else "console_status_cheats_off",
            "warn" if game.cheats_enabled else "info")
    ctx.out("console_status_fps", "info", fps=game.clock.get_fps())
    _cmd_time(ctx, [])
    _cmd_seed(ctx, [])
    _cmd_position(ctx, [])
    if game.network_server or (game.network_client and game.network_client.connected):
        _cmd_players(ctx, [])
    if game.network_client and getattr(game.network_client, 'connected', False):
        _cmd_ping(ctx, [])


def _cmd_research(ctx: ConsoleContext, args: list):
    research = ctx.game.research
    current = research.get_current_research()
    done = len(research.get_completed_research())
    if current:
        percent = int(round(research.get_progress_fraction() * 100))
        ctx.out("console_research_current", "info",
                name=current.get('name', research.current_research or '?'),
                percent=percent)
    else:
        ctx.out("console_research_none", "info", done=done)


def _cmd_items(ctx: ConsoleContext, args: list):
    from entities.items import ITEM_NAMES
    filt = (args[0] if args else "").strip().lower()
    rows = []
    for attr in dir(ItemType):
        if attr.startswith("_"):
            continue
        code = getattr(ItemType, attr)
        if not isinstance(code, str):
            continue
        name = ITEM_NAMES.get(code, code)
        if filt and filt not in code.lower() and filt not in name.lower():
            continue
        rows.append((code, name))
    if not rows:
        ctx.out("console_items_none", "warn", filter=filt)
        return
    ctx.out("console_items_header", "info", count=len(rows))
    for code, name in rows:
        ctx.console.log("  " + t("console_items_line").format(
            code=code, name=name), "info")


# ============================================================
# ЧИТЫ: ИГРОК
# ============================================================
def _cmd_give(ctx: ConsoleContext, args: list):
    if not args:
        ctx.out("console_bad_args", "error", usage="give <item> [count]")
        return
    item = _resolve_item(args[0])
    if item is None:
        ctx.out("console_unknown_item", "error", code=args[0])
        return
    count = _parse_int(ctx, args[1] if len(args) > 1 else None,
                       default=1, lo=1, hi=100000)
    if count is None:
        return
    overflow = ctx.game.player.inventory.add_item(item, count)
    added = count - overflow
    code, name = _item_label(item)
    ctx.out("console_given", "success" if added > 0 else "warn",
            name=name, code=code, count=added)


def _cmd_take(ctx: ConsoleContext, args: list):
    if not args:
        ctx.out("console_bad_args", "error", usage="take <item> [count]")
        return
    item = _resolve_item(args[0])
    if item is None:
        ctx.out("console_unknown_item", "error", code=args[0])
        return
    code, name = _item_label(item)
    count = _parse_int(ctx, args[1] if len(args) > 1 else None,
                       default=1, lo=1, hi=100000)
    if count is None:
        return
    removed = ctx.game.player.inventory.remove_item(item, count)
    if removed <= 0:
        ctx.out("console_take_missing", "warn", name=name)
        return
    ctx.out("console_take_ok", "success", name=name, code=code, count=removed)


def _cmd_clearinv(ctx: ConsoleContext, args: list):
    ctx.game.player.inventory.clear()
    ctx.out("console_inv_cleared", "success")


def _cmd_heal(ctx: ConsoleContext, args: list):
    player = ctx.game.player
    if not player.alive:
        player.alive = True
    if args:
        amount = _parse_float(ctx, args[0], lo=0.0, hi=100000.0)
        if amount is None:
            return
        player.heal(amount)
    else:
        player.health = player.max_health
    ctx.out("console_healed", "success",
            hp=player.health, max=player.max_health)


def _cmd_god(ctx: ConsoleContext, args: list):
    player = ctx.game.player
    value = _parse_toggle(ctx, args[0] if args else None, player.god_mode)
    if value is None:
        return
    player.god_mode = value
    ctx.out("console_god_on" if value else "console_god_off", "success")


def _cmd_noclip(ctx: ConsoleContext, args: list):
    player = ctx.game.player
    value = _parse_toggle(ctx, args[0] if args else None, player.noclip)
    if value is None:
        return
    player.noclip = value
    ctx.out("console_noclip_on" if value else "console_noclip_off", "success")


def _cmd_speed(ctx: ConsoleContext, args: list):
    game = ctx.game
    if not args:
        ctx.out("console_speed_set", "info",
                value=f"{game.player.speed / PLAYER_SPEED:.2f}")
        return
    value = _parse_float(ctx, args[0], lo=0.1, hi=20.0)
    if value is None:
        return
    game.player.speed = PLAYER_SPEED * value
    ctx.out("console_speed_set", "success", value=f"{value:.2f}")


def _cmd_tp(ctx: ConsoleContext, args: list):
    game = ctx.game
    if not args:
        ctx.out("console_bad_args", "error",
                usage="tp <x y | spawn | cursor>")
        return
    target = args[0].strip().lower()
    if target in ("spawn", "home", "домой", "спавн") and len(args) < 3:
        meta = game.world_meta or {}
        x = meta.get('spawn_tx', 512) * TILE_SIZE
        y = meta.get('spawn_ty', 512) * TILE_SIZE
        _teleport(ctx, x, y)
        return
    if target in ("cursor", "mouse", "курсор", "мышь") and len(args) < 3:
        x, y = game.camera.screen_to_world(*game.input.mouse_screen)
        _teleport(ctx, x, y)
        return
    if len(args) < 2:
        ctx.out("console_bad_args", "error",
                usage="tp <x y | spawn | cursor>")
        return
    x = _parse_float(ctx, args[0])
    y = _parse_float(ctx, args[1])
    if x is None or y is None:
        return
    _teleport(ctx, x * TILE_SIZE, y * TILE_SIZE)


def _cmd_ammo(ctx: ConsoleContext, args: list):
    count = _parse_int(ctx, args[0] if args else None, default=200,
                       lo=1, hi=100000)
    if count is None:
        return
    ctx.game.player.inventory.add_item(ItemType.AMMO_NORMAL, count)
    ctx.out("console_ammo_given", "success", count=count)


def _cmd_armor(ctx: ConsoleContext, args: list):
    from entities.items import get_item_name
    player = ctx.game.player
    word = (args[0] if args else "").strip().lower()
    mapping = {
        "light": ItemType.ARMOR_LIGHT, "лёгкая": ItemType.ARMOR_LIGHT,
        "легкая": ItemType.ARMOR_LIGHT,
        "heavy": ItemType.ARMOR_HEAVY, "тяжёлая": ItemType.ARMOR_HEAVY,
        "тяжелая": ItemType.ARMOR_HEAVY,
    }
    if word in ("none", "off", "снять", "нет", "выкл"):
        player.armor = None
        ctx.out("console_armor_none", "success")
        return
    item = mapping.get(word, ItemType.ARMOR_HEAVY if not word else None)
    if item is None:
        ctx.out("console_bad_args", "error",
                usage="armor [light|heavy|none]")
        return
    player.armor = item
    ctx.out("console_armor_set", "success", name=get_item_name(item))


def _cmd_weapon(ctx: ConsoleContext, args: list):
    from entities.items import get_item_name
    player = ctx.game.player
    word = (args[0] if args else "").strip().lower()
    mapping = {
        "pistol": ItemType.PISTOL, "пистолет": ItemType.PISTOL,
        "rifle": ItemType.RIFLE, "винтовка": ItemType.RIFLE,
        "автомат": ItemType.RIFLE,
    }
    item = mapping.get(word)
    if item is None:
        ctx.out("console_bad_args", "error", usage="weapon [pistol|rifle]")
        return
    player.weapon = item
    ctx.out("console_weapon_set", "success", name=get_item_name(item))


def _cmd_fuel(ctx: ConsoleContext, args: list):
    game = ctx.game
    vehicle = game.player.in_vehicle
    if vehicle is None:
        vehicle = game.vehicles.get_vehicle_at(game.player.x,
                                               game.player.y, 96)
    if vehicle is None:
        ctx.out("console_fuel_no_vehicle", "warn")
        return
    amount = _parse_float(ctx, args[0] if args else None, default=100.0,
                          lo=0.0, hi=100000.0)
    if amount is None:
        return
    vehicle.add_fuel(amount)
    ctx.out("console_fuel_added", "success")


def _cmd_respawn(ctx: ConsoleContext, args: list):
    game = ctx.game
    meta = game.world_meta or {}
    game.player.respawn(meta.get('spawn_tx', 512) * TILE_SIZE,
                        meta.get('spawn_ty', 512) * TILE_SIZE)
    game.camera.snap_to(game.player.x, game.player.y)
    ctx.out("console_respawned", "success")


# ============================================================
# ЧИТЫ: МИР
# ============================================================
def _cmd_destroy(ctx: ConsoleContext, args: list):
    game = ctx.game
    tx, ty = game.input.mouse_tile
    building = game.grid.get_building_at(tx, ty)
    if building is None:
        ctx.out("console_destroy_none", "warn")
        return
    removed = game.grid.remove_building(building.tx, building.ty)
    if removed:
        game._drop_building_contents(removed)
        game._remove_building_from_systems(removed)
        game._invalidate_neighbors(building.tx, building.ty)
    ctx.out("console_destroyed", "success")


def _cmd_repair(ctx: ConsoleContext, args: list):
    from utils import distance_tile
    game = ctx.game
    radius = _parse_int(ctx, args[0] if args else None, default=8,
                        lo=1, hi=100)
    if radius is None:
        return
    px, py = game.player.get_tile_pos()
    count = 0
    for building in game.grid.all_buildings:
        if not getattr(building, 'alive', True):
            continue
        bx, by = building.tx, building.ty
        if distance_tile(px, py, bx, by) <= radius:
            if building.health < building.max_health:
                building.repair(building.max_health)
                count += 1
    ctx.out("console_repaired", "success", count=count)


def _cmd_power(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None,
                          getattr(game.power_grid, 'infinite_power', False))
    if value is None:
        return
    game.power_grid.infinite_power = value
    ctx.out("console_power_on" if value else "console_power_off", "success")


def _cmd_pollution(ctx: ConsoleContext, args: list):
    game = ctx.game
    word = (args[0] if args else "").strip().lower()
    if word in ("clear", "clean", "очистить", "убрать", "0"):
        for chunk in game.grid.chunks.values():
            for row in chunk.tiles:
                for tile in row:
                    tile.pollution = 0.0
            chunk.total_pollution = 0.0
            if hasattr(chunk, '_refresh_pollution_dirty'):
                chunk._refresh_pollution_dirty()
        game.pollution.total_pollution = 0.0
        ctx.out("console_pollution_cleared", "success")
        return
    value = _parse_float(ctx, args[0] if args else None, lo=0.0, hi=100000.0)
    if value is None:
        ctx.out("console_bad_args", "error", usage="pollution [clear|value]")
        return
    game.pollution.total_pollution = value
    ctx.out("console_pollution_set", "success", value=f"{value:.0f}")


def _cmd_trees(ctx: ConsoleContext, args: list):
    import math
    from world.trees import Tree
    game = ctx.game
    word = (args[0] if args else "").strip().lower()
    px, py = game.player.x, game.player.y

    if word in ("grow", "plant", "посадить", "вырастить"):
        count = _parse_int(ctx, args[1] if len(args) > 1 else None,
                           default=10, lo=1, hi=500)
        if count is None:
            return
        planted = 0
        for _ in range(count):
            angle = random.uniform(0, math.tau)
            dist = random.uniform(2, 12) * TILE_SIZE
            wx = px + math.cos(angle) * dist
            wy = py + math.sin(angle) * dist
            tree = Tree(wx, wy, random.randint(8, 18))
            game.tree_manager.add_tree(tree)
            planted += 1
        ctx.out("console_trees_grown", "success", count=planted)
        return

    radius = _parse_int(ctx, args[1] if word in ("clear", "убрать",
                                                 "очистить") else
                        (args[0] if args else None),
                        default=12, lo=1, hi=100)
    if radius is None:
        return
    radius_px = radius * TILE_SIZE
    removed = 0
    for tree in list(game.tree_manager.trees):
        if math.hypot(tree.wx - px, tree.wy - py) <= radius_px:
            game.tree_manager.remove_tree(tree)
            removed += 1
    ctx.out("console_trees_cleared", "success", count=removed)


def _cmd_evolution(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_float(ctx, args[0] if args else None, lo=0.0, hi=1.0)
    if value is None:
        ctx.out("console_bad_args", "error", usage="evolution [0..1]")
        return
    game.pollution.evolution = value
    ctx.out("console_evolution_set", "success", value=f"{value:.2f}")


def _cmd_instantcraft(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None,
                          getattr(game.crafting, 'instant', False))
    if value is None:
        return
    game.crafting.instant = value
    ctx.out("console_instant_on" if value else "console_instant_off", "success")


def _cmd_tech(ctx: ConsoleContext, args: list):
    game = ctx.game
    research = game.research
    word = (args[0] if args else "").strip().lower()

    if not word:
        ctx.out("console_bad_args", "error", usage="tech [all|<name>]")
        ctx.console.log("  " + ", ".join(RESEARCH_TREE.keys()), "info")
        return

    if word in ("all", "все", "всё"):
        for key, data in RESEARCH_TREE.items():
            state = research.research_state.get(key)
            if state is not None:
                state['completed'] = True
            research.unlocked_items.update(data.get('unlocks', []))
        research.current_research = None
        research.current_data = None
        research._update_availability()
        ctx.out("console_tech_all", "success")
        return

    key = None
    if word in RESEARCH_TREE:
        key = word
    else:
        for candidate, data in RESEARCH_TREE.items():
            name = str(data.get('name', '')).lower()
            if word == candidate.replace('_', '') or word == name:
                key = candidate
                break
    if key is None:
        ctx.out("console_tech_unknown", "error", name=args[0])
        return
    state = research.research_state.get(key)
    if state is not None:
        state['completed'] = True
    research.unlocked_items.update(RESEARCH_TREE[key].get('unlocks', []))
    if research.current_research == key:
        research.current_research = None
        research.current_data = None
    research._update_availability()
    ctx.out("console_tech_one", "success",
            name=RESEARCH_TREE[key].get('name', key))


# ============================================================
# ЧИТЫ: ВРАГИ
# ============================================================
def _cmd_kill(ctx: ConsoleContext, args: list):
    game = ctx.game
    radius = _parse_int(ctx, args[0] if args else None, default=12,
                        lo=1, hi=1000)
    if radius is None:
        return
    radius_px = radius * TILE_SIZE
    px, py = game.player.x, game.player.y
    count = 0
    for parasite in list(game.biters.parasites):
        if (parasite.alive
                and (parasite.x - px) ** 2 + (parasite.y - py) ** 2
                <= radius_px ** 2):
            parasite.health = 0.0
            parasite.alive = False
            count += 1
    if count:
        ctx.out("console_killed", "success", count=count)
    else:
        ctx.out("console_killed_none", "info")


def _cmd_killall(ctx: ConsoleContext, args: list):
    game = ctx.game
    count = 0
    for parasite in list(game.biters.parasites):
        if parasite.alive:
            parasite.health = 0.0
            parasite.alive = False
            count += 1
    for colony in list(game.biters.colonies):
        if colony.alive:
            game.biters.destroy_colony(colony)
            count += 1
    ctx.out("console_killed_all", "success", count=count)


def _cmd_spawn(ctx: ConsoleContext, args: list):
    from systems.biters import Parasite
    game = ctx.game
    if not args:
        ctx.out("console_bad_args", "error",
                usage="spawn <species> [count]")
        ctx.out("console_spawn_bad", "info")
        return
    species = _SPECIES_ALIASES.get(args[0].strip().lower())
    if species is None:
        ctx.out("console_spawn_bad", "error")
        return
    count = _parse_int(ctx, args[1] if len(args) > 1 else None,
                       default=1, lo=1, hi=50)
    if count is None:
        return
    x, y = game.camera.screen_to_world(*game.input.mouse_screen)
    for _ in range(count):
        game.biters.parasites.append(
            Parasite(x + random.uniform(-16, 16), y + random.uniform(-16, 16),
                     species)
        )
    ctx.out("console_spawned", "success", count=count, species=species)


def _cmd_colony(ctx: ConsoleContext, args: list):
    from systems.biters import ParasiteColony
    game = ctx.game
    tx, ty = game.input.mouse_tile
    colony = ParasiteColony(int(tx), int(ty))
    if not game.biters.add_colony(colony, spawn_initial_defenders=True):
        ctx.out("console_colony_spawned", "warn")
        return
    ctx.out("console_colony_spawned", "success")


def _cmd_peace(ctx: ConsoleContext, args: list):
    game = ctx.game
    value = _parse_toggle(ctx, args[0] if args else None,
                          getattr(game.biters, 'peaceful', False))
    if value is None:
        return
    game.biters.peaceful = value
    if value:
        for parasite in game.biters.parasites:
            parasite.target = None
            parasite.target_x = parasite.target_y = 0.0
    ctx.out("console_peace_on" if value else "console_peace_off", "success")


# ============================================================
# ЧИТЫ: РАЗНОЕ
# ============================================================
def _cmd_rocket(ctx: ConsoleContext, args: list):
    game = ctx.game
    silo = game.rocket_silo
    if silo is None:
        ctx.out("console_rocket_none", "warn")
        return
    from buildings.rocket_silo import ROCKET_COMPONENTS
    for key, info in ROCKET_COMPONENTS.items():
        need = int(info.get('needed', 1)) - int(silo.components.get(key, 0))
        if need > 0:
            silo.add_component(key, need)
    silo.launch_rocket()
    if hasattr(silo, 'countdown_timer'):
        silo.countdown_timer = min(silo.countdown_timer, 1.0)
    ctx.out("console_rocket_launched", "success")


def _cmd_victory(ctx: ConsoleContext, args: list):
    from core.game import GameState
    ctx.game.state = GameState.VICTORY
    ctx.out("console_victory", "success")


def _cmd_car(ctx: ConsoleContext, args: list):
    from entities.items import get_item_name
    from entities.vehicles import Car
    game = ctx.game
    x, y = game.camera.screen_to_world(*game.input.mouse_screen)
    vehicle = Car(x, y)
    vehicle.add_fuel(vehicle.fuel_max)
    vehicle.inventory.add_item(ItemType.AMMO_NORMAL, 100)
    game.vehicles.add_vehicle(vehicle)
    game._sync_vehicle(vehicle)
    ctx.out("console_vehicle_spawned", "success",
            name=get_item_name(ItemType.CAR))


def _cmd_tank(ctx: ConsoleContext, args: list):
    from entities.items import get_item_name
    from entities.vehicles import Tank
    game = ctx.game
    x, y = game.camera.screen_to_world(*game.input.mouse_screen)
    vehicle = Tank(x, y)
    vehicle.add_fuel(vehicle.fuel_max)
    vehicle.inventory.add_item(ItemType.TANK_SHELL, 25)
    vehicle.inventory.add_item(ItemType.AMMO_NORMAL, 100)
    game.vehicles.add_vehicle(vehicle)
    game._sync_vehicle(vehicle)
    ctx.out("console_vehicle_spawned", "success",
            name=get_item_name(ItemType.TANK))


# ============================================================
# РЕЕСТР
# ============================================================
class CommandRegistry:
    """Разрешение имён/псевдонимов и выполнение команд."""

    def __init__(self, commands: tuple):
        self.commands = list(commands)
        self._by_name = {}
        for cmd in self.commands:
            for name in cmd.names:
                self._by_name[name.lower()] = cmd

    def resolve(self, name: str) -> Optional[Command]:
        return self._by_name.get(str(name).strip().lower().lstrip("/.~"))

    def autocomplete_candidates(self, prefix: str) -> list:
        prefix = prefix.strip().lower()
        seen = set()
        result = []
        for cmd in self.commands:
            for name in cmd.names:
                if name.startswith(prefix) and name not in seen:
                    seen.add(name)
                    result.append(name)
        return sorted(result)

    def execute(self, console, game, line: str):
        """Разобрать строку и выполнить команду с выводом в консоль."""
        line = (line or "").strip()
        if not line:
            return
        console.history.append(line)
        if len(console.history) > 100:
            console.history.pop(0)
        console.history_index = None

        parts = _tokenize(line)
        if not parts:
            return
        cmd = self.resolve(parts[0])
        if cmd is None:
            ctx = ConsoleContext(game, console)
            ctx.out("console_unknown", "error", cmd=parts[0])
            ctx.out("console_unknown_hint", "info")
            return
        if cmd.requires_cheats and not game.cheats_enabled:
            ctx = ConsoleContext(game, console)
            ctx.out("console_cheats_required", "warn")
            return
        ctx = ConsoleContext(game, console)
        try:
            cmd.handler(ctx, parts[1:])
        except Exception:
            logger.exception("Console command '%s' failed.", parts[0])
            console.log("error: " + parts[0], "error")


def _tokenize(line: str) -> list:
    """Разбор строки с поддержкой кавычек."""
    tokens = []
    current = []
    quote = None
    for ch in line:
        if quote:
            if ch == quote:
                quote = None
            else:
                current.append(ch)
        elif ch in ('"', "'"):
            quote = ch
        elif ch.isspace():
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        tokens.append("".join(current))
    return tokens


def build_commands() -> tuple:
    """Собрать все команды консоли."""
    return (
        # --- Общие ---
        Command(("help", "h", "?", "помощь", "справка", "commands", "команды"),
                "help [command]", "console_help_help", _cmd_help, CAT_GENERAL),
        Command(("clear", "cls", "clr", "очистить", "очистка"),
                "clear", "console_help_clear", _cmd_clear, CAT_GENERAL),
        Command(("cheats", "cheat", "читы", "чит"),
                "cheats", "console_help_cheats", _cmd_cheats, CAT_GENERAL),
        Command(("history", "hist", "история"),
                "history", "console_help_history", _cmd_history, CAT_GENERAL),
        Command(("version", "ver", "версия"),
                "version", "console_help_version", _cmd_version, CAT_GENERAL),
        Command(("sysinfo", "system", "система"),
                "sysinfo", "console_help_sysinfo", _cmd_sysinfo, CAT_GENERAL),
        Command(("roll", "кубик", "dice", "бросок"),
                "roll [sides]", "console_help_roll", _cmd_roll, CAT_GENERAL),
        Command(("flip", "coin", "монетка", "орёл"),
                "flip", "console_help_flip", _cmd_flip, CAT_GENERAL),

        # --- Мультиплеер / сессия ---
        Command(("disconnect", "leave", "quit", "q",
                 "отключиться", "выйти", "выход"),
                "disconnect", "console_help_disconnect", _cmd_disconnect,
                CAT_SESSION),
        Command(("players", "who", "игроки", "список"),
                "players", "console_help_players", _cmd_players, CAT_SESSION),
        Command(("ping", "пинг"),
                "ping", "console_help_ping", _cmd_ping, CAT_SESSION),
        Command(("say", "s", "сказать", "чат"),
                "say <message>", "console_help_say", _cmd_say, CAT_SESSION),

        # --- Интерфейс ---
        Command(("pause", "пауза"),
                "pause", "console_help_pause", _cmd_pause, CAT_UI),
        Command(("resume", "continue", "unpause", "продолжить"),
                "resume", "console_help_resume", _cmd_resume, CAT_UI),
        Command(("inventory", "inv", "i", "инвентарь"),
                "inventory", "console_help_inventory", _cmd_inventory, CAT_UI),
        Command(("close", "закрыть"),
                "close", "console_help_close", _cmd_close, CAT_UI),
        Command(("debug", "dbg", "отладка"),
                "debug", "console_help_debug", _cmd_debug, CAT_UI),
        Command(("fps", "фпс"),
                "fps", "console_help_fps", _cmd_fps, CAT_UI),
        Command(("fullscreen", "fs", "полныйэкран"),
                "fullscreen", "console_help_fullscreen", _cmd_fullscreen,
                CAT_UI),
        Command(("vsync", "всинк", "синхронизация"),
                "vsync", "console_help_vsync", _cmd_vsync, CAT_UI),
        Command(("zoom", "зум", "масштаб"),
                "zoom [0.25..3]", "console_help_zoom", _cmd_zoom, CAT_UI),
        Command(("grid", "сетка"),
                "grid", "console_help_grid", _cmd_grid, CAT_UI),
        Command(("minimap", "map", "миникарта", "карта"),
                "minimap", "console_help_minimap", _cmd_minimap, CAT_UI),
        Command(("settings", "настройки"),
                "settings", "console_help_settings", _cmd_settings, CAT_UI),

        # --- Настройки ---
        Command(("volume", "vol", "громкость"),
                "volume [0..100]", "console_help_volume", _cmd_volume,
                CAT_SETTINGS),
        Command(("music", "музыка"),
                "music [0..100]", "console_help_music", _cmd_music,
                CAT_SETTINGS),
        Command(("sfx", "звуки", "эффекты"),
                "sfx [0..100]", "console_help_sfx", _cmd_sfx, CAT_SETTINGS),
        Command(("particles", "частицы"),
                "particles [0..100]", "console_help_particles", _cmd_particles,
                CAT_SETTINGS),
        Command(("lowquality", "lowq", "низкоекачество"),
                "lowquality [on|off]", "console_help_lowquality",
                _cmd_lowquality, CAT_SETTINGS),
        Command(("language", "lang", "язык"),
                "language <en|ru>", "console_help_language", _cmd_language,
                CAT_SETTINGS),
        Command(("nickname", "nick", "ник"),
                "nickname <name>", "console_help_nickname", _cmd_nickname,
                CAT_SETTINGS),
        Command(("mute", "беззвука", "тишина"),
                "mute", "console_help_mute", _cmd_mute, CAT_SETTINGS),

        # --- Сохранения ---
        Command(("save", "сохранить", "сейв"),
                "save [name]", "console_help_save", _cmd_save, CAT_SAVES),
        Command(("load", "загрузить", "лоад"),
                "load [name]", "console_help_load", _cmd_load, CAT_SAVES),
        Command(("quicksave", "qsave", "быстроесохранение"),
                "quicksave", "console_help_quicksave", _cmd_quicksave,
                CAT_SAVES),
        Command(("quickload", "qload", "быстраязагрузка"),
                "quickload", "console_help_quickload", _cmd_quickload,
                CAT_SAVES),
        Command(("saves", "сейвы", "сохранения"),
                "saves", "console_help_saves", _cmd_saves, CAT_SAVES),

        # --- Информация ---
        Command(("time", "время"),
                "time", "console_help_time", _cmd_time, CAT_INFO),
        Command(("seed", "сид"),
                "seed", "console_help_seed", _cmd_seed, CAT_INFO),
        Command(("position", "pos", "координаты", "где"),
                "position", "console_help_position", _cmd_position, CAT_INFO),
        Command(("status", "статус"),
                "status", "console_help_status", _cmd_status, CAT_INFO),
        Command(("research", "исследования", "наука"),
                "research", "console_help_research", _cmd_research, CAT_INFO),
        Command(("items", "предметы", "вещи"),
                "items [filter]", "console_help_items", _cmd_items, CAT_INFO),

        # --- Читы: игрок ---
        Command(("give", "add", "выдать", "добавить"),
                "give <item> [count]", "console_help_give", _cmd_give,
                CAT_PLAYER, True),
        Command(("take", "remove", "забрать", "убрать"),
                "take <item> [count]", "console_help_take", _cmd_take,
                CAT_PLAYER, True),
        Command(("clearinv", "очиститьинвентарь"),
                "clearinv", "console_help_clearinv", _cmd_clearinv,
                CAT_PLAYER, True),
        Command(("heal", "лечить", "хил"),
                "heal [amount]", "console_help_heal", _cmd_heal,
                CAT_PLAYER, True),
        Command(("god", "бог", "неуязвимость"),
                "god", "console_help_god", _cmd_god, CAT_PLAYER, True),
        Command(("noclip", "ноуклип", "ghost", "призрак"),
                "noclip", "console_help_noclip", _cmd_noclip,
                CAT_PLAYER, True),
        Command(("speed", "скорость"),
                "speed [0.1..20]", "console_help_speed", _cmd_speed,
                CAT_PLAYER, True),
        Command(("tp", "teleport", "телепорт"),
                "tp <x y | spawn | cursor>", "console_help_tp", _cmd_tp,
                CAT_PLAYER, True),
        Command(("ammo", "боеприпасы", "патроны"),
                "ammo [count]", "console_help_ammo", _cmd_ammo,
                CAT_PLAYER, True),
        Command(("armor", "броня"),
                "armor [light|heavy|none]", "console_help_armor", _cmd_armor,
                CAT_PLAYER, True),
        Command(("weapon", "оружие"),
                "weapon [pistol|rifle]", "console_help_weapon", _cmd_weapon,
                CAT_PLAYER, True),
        Command(("fuel", "топливо", "бензин"),
                "fuel [amount]", "console_help_fuel", _cmd_fuel,
                CAT_PLAYER, True),
        Command(("respawn", "возродиться", "респавн"),
                "respawn", "console_help_respawn", _cmd_respawn,
                CAT_PLAYER, True),

        # --- Читы: мир ---
        Command(("destroy", "уничтожить", "сломать"),
                "destroy", "console_help_destroy", _cmd_destroy,
                CAT_WORLD, True),
        Command(("repair", "починить", "ремонт"),
                "repair [radius]", "console_help_repair", _cmd_repair,
                CAT_WORLD, True),
        Command(("power", "энергия", "электричество"),
                "power", "console_help_power", _cmd_power, CAT_WORLD, True),
        Command(("pollution", "загрязнение"),
                "pollution [clear|value]", "console_help_pollution",
                _cmd_pollution, CAT_WORLD, True),
        Command(("trees", "деревья"),
                "trees [clear|grow]", "console_help_trees", _cmd_trees,
                CAT_WORLD, True),
        Command(("evolution", "эволюция"),
                "evolution [0..1]", "console_help_evolution", _cmd_evolution,
                CAT_WORLD, True),
        Command(("instantcraft", "instant", "мгновенныйкрафт"),
                "instantcraft", "console_help_instantcraft", _cmd_instantcraft,
                CAT_WORLD, True),
        Command(("tech", "технологии", "науки"),
                "tech [all|<name>]", "console_help_tech", _cmd_tech,
                CAT_WORLD, True),

        # --- Читы: враги ---
        Command(("kill", "убить"),
                "kill [radius]", "console_help_kill", _cmd_kill,
                CAT_ENEMIES, True),
        Command(("killall", "purge", "убитьвсех", "зачистка"),
                "killall", "console_help_killall", _cmd_killall,
                CAT_ENEMIES, True),
        Command(("spawn", "спавн", "призвать"),
                "spawn <species> [count]", "console_help_spawn", _cmd_spawn,
                CAT_ENEMIES, True),
        Command(("colony", "колония"),
                "colony", "console_help_colony", _cmd_colony,
                CAT_ENEMIES, True),
        Command(("peace", "мир", "peaceful"),
                "peace", "console_help_peace", _cmd_peace,
                CAT_ENEMIES, True),

        # --- Читы: разное ---
        Command(("rocket", "ракета"),
                "rocket", "console_help_rocket", _cmd_rocket,
                CAT_MISC, True),
        Command(("victory", "победа", "win"),
                "victory", "console_help_victory", _cmd_victory,
                CAT_MISC, True),
        Command(("car", "машина", "авто"),
                "car", "console_help_car", _cmd_car, CAT_MISC, True),
        Command(("tank", "танк"),
                "tank", "console_help_tank", _cmd_tank, CAT_MISC, True),
    )


_REGISTRY = None


def get_registry() -> CommandRegistry:
    """Единый реестр команд (создаётся лениво)."""
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = CommandRegistry(build_commands())
    return _REGISTRY

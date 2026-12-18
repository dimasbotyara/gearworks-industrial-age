"""
network/protocol.py — Протокол сообщений для мультиплеера.
Сериализация через msgpack для скорости.
"""
import msgpack
import time


class MessageType:
    """Типы сетевых сообщений."""
    # Подключение
    HANDSHAKE = 1
    HANDSHAKE_ACK = 2
    DISCONNECT = 3

    # Синхронизация
    PLAYER_UPDATE = 10      # Позиция, направление, состояние игрока
    PLAYER_JOIN = 11
    PLAYER_LEAVE = 12
    INVENTORY_UPDATE = 13   # Инвентарь клиента -> хост
    INVENTORY_SYNC = 14     # Сохранённый инвентарь хост -> клиент

    # Действия
    BUILD = 20              # Постройка здания
    DEMOLISH = 21           # Legacy immediate-demolition message
    SHOOT = 22              # Выстрел
    DEMOLISH_START = 23     # Start/join cooperative manual demolition
    DEMOLISH_HEARTBEAT = 24 # Held RMB heartbeat
    DEMOLISH_STOP = 25      # Released RMB / target changed
    DEMOLISH_COMPLETE = 26  # Host-authoritative completed removal

    # Мир
    WORLD_SYNC = 30         # Полная синхронизация мира (при подключении)
    CHUNK_UPDATE = 31       # Обновление чанка
    BITER_SYNC = 32         # Legacy ID: mycelid/colony synchronization
    DEMOLISH_SYNC = 33      # Progress/workers for cooperative demolition

    # Чат
    CHAT = 40

    # Игровые события
    RESEARCH_COMPLETE = 50
    ROCKET_LAUNCH = 51
    GAME_OVER = 52
    CHEATS_STATE = 53       # Читы включены (уведомление для всех игроков)

    # Пинг
    PING = 60
    PONG = 61


def encode(msg_type: int, data: dict) -> bytes:
    """Упаковать сообщение в bytes."""
    message = {
        't': msg_type,
        'd': data,
        'ts': time.time(),
    }
    return msgpack.packb(message, use_bin_type=True)


def decode(raw: bytes) -> tuple:
    """Распаковать сообщение. Возвращает (msg_type, data, timestamp)."""
    message = msgpack.unpackb(raw, raw=False)
    return message['t'], message['d'], message.get('ts', 0)


def make_player_update(player_id: str, x: float, y: float,
                       angle: float, health: float,
                       in_vehicle: bool = False) -> bytes:
    return encode(MessageType.PLAYER_UPDATE, {
        'id': player_id,
        'x': round(x, 1),
        'y': round(y, 1),
        'a': round(angle, 2),
        'hp': round(health, 1),
        'v': in_vehicle,
    })


def make_build(player_id: str, item_type: str,
               tx: int, ty: int, rotation: int) -> bytes:
    return encode(MessageType.BUILD, {
        'id': player_id,
        'item': item_type,
        'tx': tx, 'ty': ty, 'r': rotation,
    })


def make_demolish(player_id: str, tx: int, ty: int) -> bytes:
    return encode(MessageType.DEMOLISH, {
        'id': player_id, 'tx': tx, 'ty': ty,
    })



def make_demolish_start(player_id: str, key: str, kind: str,
                        tx: int, ty: int) -> bytes:
    return encode(MessageType.DEMOLISH_START, {
        'id': player_id, 'key': str(key), 'kind': str(kind),
        'tx': int(tx), 'ty': int(ty),
    })


def make_demolish_heartbeat(player_id: str, key: str) -> bytes:
    return encode(MessageType.DEMOLISH_HEARTBEAT, {
        'id': player_id, 'key': str(key),
    })


def make_demolish_stop(player_id: str, key: str) -> bytes:
    return encode(MessageType.DEMOLISH_STOP, {
        'id': player_id, 'key': str(key),
    })

def make_shoot(player_id: str, x: float, y: float,
               angle: float, weapon: str) -> bytes:
    return encode(MessageType.SHOOT, {
        'id': player_id,
        'x': round(x, 1), 'y': round(y, 1),
        'a': round(angle, 3), 'w': weapon,
    })


def make_chat(player_id: str, nickname: str, text: str) -> bytes:
    return encode(MessageType.CHAT, {
        'id': player_id, 'nick': nickname, 'text': text,
    })


def make_cheats_state(player_id: str, enabled: bool) -> bytes:
    """Уведомление о включении читов (показывается всем игрокам)."""
    return encode(MessageType.CHEATS_STATE, {
        'id': player_id, 'enabled': bool(enabled),
    })
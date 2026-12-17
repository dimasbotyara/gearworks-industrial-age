"""
network/server.py — Сервер мультиплеера (хост).
WebSocket сервер на asyncio + websockets.
"""
import asyncio
import json
import logging
import threading
import time
import websockets
from network.protocol import (
    MessageType, encode, decode,
    make_player_update
)
from network.discovery import LanBeacon


logger = logging.getLogger("gearworks.network.server")


class GameServer:
    """
    WebSocket сервер для мультиплеера.
    Хостит игру, синхронизирует всех клиентов.
    """

    def __init__(self, game, host='0.0.0.0', port=7777):
        self.game = game
        self.host = host
        self.port = port

        self.clients = {}       # websocket -> {'id': str, 'nickname': str, ...}
        self.player_states = {} # player_id -> {x, y, angle, hp, ...}
        if not hasattr(game, 'multiplayer_inventories'):
            game.multiplayer_inventories = {}

        self.running = False
        self._thread = None
        self._loop = None
        self._server = None

        # Частота синхронизации
        self.sync_interval = 0.05  # 20 тиков/сек
        self._sync_timer = 0.0

        # LAN beacon (автообнаружение)
        self._beacon = None

    def start(self):
        """Запустить сервер в отдельном потоке."""
        self.running = True
        self._thread = threading.Thread(target=self._run_server, daemon=True)
        self._thread.start()

        # LAN beacon
        try:
            self._beacon = LanBeacon(
                game_port=self.port,
                name_getter=lambda: (self.game.settings.get('nickname', 'Host')
                                     if self.game and self.game.settings else 'Host'),
                player_count_getter=lambda: len(self.clients) + 1,  # + host
            )
            self._beacon.start()
        except Exception as e:
            logger.warning("Could not start the LAN host advertisement: %s", e)
            self._beacon = None

        logger.info("Starting multiplayer server on %s:%d.", self.host, self.port)

    def stop(self):
        """Остановить сервер."""
        self.running = False
        if self._beacon:
            try:
                self._beacon.stop()
            except Exception:
                pass
            self._beacon = None
        if self._loop:
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=3)
        logger.info("Multiplayer server stopped.")

    def _run_server(self):
        """Запуск asyncio loop в потоке."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        except Exception:
            logger.exception("Multiplayer server stopped unexpectedly.")

    async def _serve(self):
        """Основной серверный цикл."""
        self._server = await websockets.serve(
            self._handle_client, self.host, self.port,
            max_size=10 * 1024 * 1024,  # 10MB макс сообщение
        )
        logger.info("Listening for multiplayer connections on %s:%d.", self.host, self.port)

        # Фоновая синхронизация
        sync_task = asyncio.ensure_future(self._sync_loop())

        while self.running:
            await asyncio.sleep(0.1)

        sync_task.cancel()
        self._server.close()
        await self._server.wait_closed()

    async def _handle_client(self, websocket, path=None):
        """Обработка одного клиента."""
        client_id = f"player_{id(websocket) % 10000}"
        self.clients[websocket] = {
            'id': client_id,
            'nickname': 'Unknown',
            'connected_at': time.time(),
        }
        logger.info("Multiplayer client connected: %s.", client_id)

        try:
            # Отправляем рукопожатие
            ack = encode(MessageType.HANDSHAKE_ACK, {
                'id': client_id,
                'players': list(self.player_states.keys()),
            })
            await websocket.send(ack)

            # Отправляем текущее состояние мира
            await self._send_world_sync(websocket)

            # Оповещаем всех о новом игроке
            join_msg = encode(MessageType.PLAYER_JOIN, {
                'id': client_id,
            })
            await self._broadcast(join_msg, exclude=websocket)

            # Слушаем сообщения
            async for raw in websocket:
                await self._process_message(websocket, raw)

        except websockets.exceptions.ConnectionClosed:
            pass
        except Exception as exc:
            logger.warning("Error while handling multiplayer client %s: %s", client_id, exc)
        finally:
            # Отключение
            leave_msg = encode(MessageType.PLAYER_LEAVE, {'id': client_id})
            await self._broadcast(leave_msg, exclude=websocket)
            self.clients.pop(websocket, None)
            self.player_states.pop(client_id, None)
            logger.info("Multiplayer client disconnected: %s.", client_id)

    async def _process_message(self, websocket, raw):
        """Обработать сообщение от клиента."""
        msg_type, data, ts = decode(raw)
        client = self.clients.get(websocket, {})
        client_id = client.get('id', '')

        if msg_type == MessageType.HANDSHAKE:
            nickname = data.get('nickname', 'Unknown')
            client['nickname'] = nickname[:64] if isinstance(nickname, str) else 'Unknown'
            profile_id = data.get('profile_id')
            if not isinstance(profile_id, str) or not profile_id or len(profile_id) > 128:
                profile_id = client_id
            client['profile_id'] = profile_id

            saved = self.game.multiplayer_inventories.get(profile_id, {})
            await websocket.send(encode(MessageType.INVENTORY_SYNC, {
                'profile_id': profile_id,
                'inventory': saved.get('inventory') if isinstance(saved, dict) else None,
            }))

        elif msg_type == MessageType.INVENTORY_UPDATE:
            profile_id = client.get('profile_id')
            inventory = data.get('inventory')
            if profile_id and isinstance(inventory, list) and len(inventory) <= 256:
                # Only persist well-formed slots and associate them with the
                # profile established by the handshake, never a client-supplied key.
                slots = []
                for slot in inventory:
                    if slot is None:
                        slots.append(None)
                    elif (isinstance(slot, dict)
                          and isinstance(slot.get('type'), str)
                          and isinstance(slot.get('count'), int)
                          and 0 < slot['count'] <= 10000):
                        slots.append({'type': slot['type'], 'count': slot['count']})
                    else:
                        slots.append(None)
                self.game.multiplayer_inventories[profile_id] = {
                    'nickname': client.get('nickname', 'Unknown'),
                    'inventory': slots,
                }

        elif msg_type == MessageType.PLAYER_UPDATE:
            self.player_states[client_id] = data
            # Ретранслируем всем остальным
            await self._broadcast(raw, exclude=websocket)

        elif msg_type == MessageType.BUILD:
            # Применяем постройку на сервере
            self._apply_build(data)
            # Ретранслируем
            await self._broadcast(raw, exclude=websocket)

        elif msg_type == MessageType.DEMOLISH:
            self._apply_demolish(data)
            await self._broadcast(raw, exclude=websocket)

        elif msg_type == MessageType.SHOOT:
            self._apply_shoot(data)
            await self._broadcast(raw, exclude=websocket)

        elif msg_type == MessageType.CHAT:
            data['nick'] = client.get('nickname', 'Unknown')
            chat_msg = encode(MessageType.CHAT, data)
            await self._broadcast(chat_msg)

        elif msg_type == MessageType.PING:
            pong = encode(MessageType.PONG, {'t': data.get('t', 0)})
            await websocket.send(pong)

    async def _broadcast(self, message, exclude=None):
        """Отправить сообщение всем клиентам."""
        disconnected = []
        for ws in self.clients:
            if ws == exclude:
                continue
            try:
                await ws.send(message)
            except websockets.exceptions.ConnectionClosed:
                disconnected.append(ws)

        for ws in disconnected:
            self.clients.pop(ws, None)

    async def _send_world_sync(self, websocket):
        """Отправить полное состояние мира новому клиенту."""
        if self.game.grid is None:
            return

        world_data = {
            'grid': self.game.grid.to_dict(),
            'buildings': [b.to_dict() for b in self.game.grid.all_buildings],
            'pollution': self.game.pollution.to_dict(),
            'research': self.game.research.to_dict(),
            'seed': (self.game.world_meta or {}).get('seed'),
        }
        msg = encode(MessageType.WORLD_SYNC, world_data)
        await websocket.send(msg)

    async def _sync_loop(self):
        """Периодическая синхронизация: хост, кусаки, загрязнение."""
        biter_timer = 0.0
        while self.running:
            await asyncio.sleep(0.1)
            biter_timer += 0.1

            # Позиция хоста
            if self.game.player:
                p = self.game.player
                host_state = {
                    'id': 'host',
                    'x': round(p.x, 1),
                    'y': round(p.y, 1),
                    'a': round(p.angle, 2),
                    'hp': round(p.health, 1),
                    'v': p.in_vehicle is not None,
                }
                await self._broadcast(encode(MessageType.PLAYER_UPDATE, host_state))

            if biter_timer >= 1.0:
                biter_timer = 0.0
                if self.game.biters:
                    biter_data = {
                        'biters': [
                            {'x': round(b.x, 1), 'y': round(b.y, 1),
                             'hp': round(b.health, 1), 'type': b.size_type}
                            for b in self.game.biters.biters[:100]  # Лимит
                        ],
                        'evolution': round(self.game.pollution.evolution, 4),
                    }
                    msg = encode(MessageType.BITER_SYNC, biter_data)
                    await self._broadcast(msg)

    def _apply_build(self, data):
        """Применить постройку от клиента."""
        from core.game import BUILDING_CLASSES
        from systems.power_grid import SmallPowerPole, BigPowerPole, Substation
        from buildings.pipes import Pipe
        from buildings.rocket_silo import RocketSilo

        if self.game.grid is None:
            return
        item_type = data.get('item')
        tx, ty = data.get('tx', 0), data.get('ty', 0)
        rotation = data.get('r', 0)

        if item_type not in BUILDING_CLASSES:
            return

        building = BUILDING_CLASSES[item_type](tx, ty, rotation)
        if not self.game.grid.place_building(building, tx, ty):
            return

        if hasattr(building, 'pollution_rate') and building.pollution_rate > 0 and self.game.pollution:
            self.game.pollution.register_source(building)
        if isinstance(building, (SmallPowerPole, BigPowerPole, Substation)) and self.game.power_grid:
            self.game.power_grid.add_pole(building)
        if isinstance(building, Pipe) and self.game.fluid_system:
            self.game.fluid_system.mark_dirty()
        if isinstance(building, RocketSilo):
            self.game.rocket_silo = building

    def _apply_demolish(self, data):
        from systems.power_grid import SmallPowerPole, BigPowerPole, Substation
        from buildings.pipes import Pipe
        from buildings.rocket_silo import RocketSilo

        if self.game.grid is None:
            return
        tx, ty = data.get('tx', 0), data.get('ty', 0)
        removed = self.game.grid.remove_building(tx, ty)
        if not removed:
            return

        if self.game.pollution:
            self.game.pollution.unregister_source(removed)
        if isinstance(removed, (SmallPowerPole, BigPowerPole, Substation)) and self.game.power_grid:
            self.game.power_grid.remove_pole(removed)
        if isinstance(removed, Pipe) and self.game.fluid_system:
            self.game.fluid_system.mark_dirty()
        if isinstance(removed, RocketSilo) and removed is self.game.rocket_silo:
            self.game.rocket_silo = None

    def _apply_shoot(self, data):
        import math
        bullet_data = {
            'x': data['x'], 'y': data['y'],
            'angle': data['a'],
            'damage': 8, 'speed': 600,
            'owner': data.get('id', 'remote'),
        }
        self.game.combat.fire_bullet(bullet_data)

    def get_player_count(self) -> int:
        return len(self.clients)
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
    make_build, make_chat, make_chest_sync, make_sign_update,
    remote_shot,
)
from config import MAX_STACK_SIZE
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
        self._render_players = {}
        self._last_research = None  # последний разосланный прогресс
        self._outbound = []     # байтовые сообщения хоста -> рассылка клиентам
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
        """Stop cleanly so sockets release active demolition workers first."""
        self.running = False
        if self._beacon:
            try:
                self._beacon.stop()
            except Exception:
                pass
            self._beacon = None
        # Do not call loop.stop() while run_until_complete() owns _serve:
        # interrupting it leaves the sync task pending and can skip websocket
        # cleanup. The serve loop observes ``running`` within 100 ms.
        if self._loop:
            self._loop.call_soon_threadsafe(lambda: None)
        if self._thread:
            self._thread.join(timeout=3)
        logger.info("Multiplayer server stopped.")

    def _run_server(self):
        """Run and close the server event loop in its owning thread."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._serve())
        except Exception:
            if self.running:
                logger.exception("Multiplayer server stopped unexpectedly.")
            else:
                logger.debug("Multiplayer server stopped during shutdown.", exc_info=True)
        finally:
            try:
                pending = asyncio.all_tasks(self._loop)
                for task in pending:
                    task.cancel()
                if pending:
                    self._loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True)
                    )
            except Exception:
                logger.debug("Could not drain multiplayer server tasks.", exc_info=True)
            try:
                self._loop.close()
            except Exception:
                logger.debug("Could not close multiplayer server loop.", exc_info=True)
            self._loop = None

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
        try:
            await sync_task
        except asyncio.CancelledError:
            pass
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
                'nick': self.clients[websocket]['nickname'],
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
            # Alt+F4 / a lost socket must immediately stop its demolition
            # worker. The coordinator also has a heartbeat timeout as backup.
            stop_worker = getattr(self.game, 'stop_remote_demolition', None)
            if callable(stop_worker):
                stop_worker(client_id)
            if getattr(self.game, 'vehicles', None):
                self.game.vehicles.release_driver(client_id)
            leave_msg = encode(MessageType.PLAYER_LEAVE, {'id': client_id})
            await self._broadcast(leave_msg, exclude=websocket)
            self.clients.pop(websocket, None)
            self.player_states.pop(client_id, None)
            logger.info("Multiplayer client disconnected: %s.", client_id)

    async def _process_message(self, websocket, raw):
        """Обработать сообщение от клиента."""
        try:
            msg_type, data, ts = decode(raw)
        except Exception as exc:
            # Один битый пакет (обрыв, глюк клиента, чужой трафик) не должен
            # отключать игрока: раньше исключение улетало в обработчик
            # подключения и закрывало сессию целиком.
            logger.warning("Dropping malformed multiplayer message: %s", exc)
            return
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
            # Attach identity on the authoritative side: client-supplied IDs and
            # nicknames must never determine who is rendered or persisted.
            state = dict(data)
            state['id'] = client_id
            state['nick'] = client.get('nickname', 'Engineer')
            self.player_states[client_id] = state
            await self._broadcast(encode(MessageType.PLAYER_UPDATE, state), exclude=websocket)

        elif msg_type == MessageType.BUILD:
            # Применяем постройку на сервере; отклонённую не разносим всем
            if self._apply_build(data):
                await self._broadcast(raw, exclude=websocket)
            else:
                # Клиент уже поставил здание у себя и списал предмет.
                for message in self._build_rejection_messages(data):
                    await websocket.send(message)

        elif msg_type == MessageType.DEMOLISH:
            # Legacy packet from an older client. New clients use the three
            # cooperative messages below; retain the spill/refund semantics
            # when an older client still asks for immediate removal.
            data['reward_to'] = client_id
            if self._apply_demolish(data):
                await self._broadcast(
                    encode(MessageType.DEMOLISH, data), exclude=websocket
                )

        elif msg_type == MessageType.DEMOLISH_START:
            if self._begin_remote_demolition(client_id, data):
                # Progress is broadcast from the regular sync loop.
                pass

        elif msg_type == MessageType.DEMOLISH_HEARTBEAT:
            self._heartbeat_remote_demolition(client_id, data)

        elif msg_type == MessageType.DEMOLISH_STOP:
            stop_worker = getattr(self.game, 'stop_remote_demolition', None)
            if callable(stop_worker):
                stop_worker(client_id, data.get('key'))

        elif msg_type == MessageType.CHEST_TRANSFER:
            result, broadcast_msg = self._apply_chest_transfer(client_id, data)
            await websocket.send(encode(MessageType.CHEST_TRANSFER_RESULT, result))
            if broadcast_msg is not None:
                await self._broadcast(broadcast_msg, exclude=websocket)

        elif msg_type == MessageType.SIGN_UPDATE:
            broadcast_msg = self._apply_sign_update(client_id, data)
            if broadcast_msg is not None:
                await self._broadcast(broadcast_msg, exclude=websocket)

        elif msg_type == MessageType.VEHICLE_STATE:
            if self._apply_vehicle_state(client_id, data):
                await self._broadcast(
                    encode(MessageType.VEHICLE_STATE, dict(data, id=client_id)),
                    exclude=websocket)

        elif msg_type == MessageType.RESEARCH_SELECT:
            research = getattr(self.game, 'research', None)
            if research is not None:
                key = data.get('key')
                if key is None:
                    research.cancel_research()
                else:
                    research.select_research(str(key))

        elif msg_type == MessageType.SHOOT:
            self._apply_shoot(data)
            await self._broadcast(raw, exclude=websocket)

        elif msg_type == MessageType.CHAT:
            nick = client.get('nickname', 'Unknown')
            text = str(data.get('text', ''))[:500]
            chat = getattr(self.game, 'chat', None)
            if chat is not None:
                chat.add_message(nick, text)
            # Отправитель уже показал сообщение у себя.
            await self._broadcast(make_chat(client_id, nick, text),
                                  exclude=websocket)

        elif msg_type == MessageType.CHEATS_STATE:
            # Клиент включил читы: хост тоже показывает плашку и
            # ретранслирует событие всем остальным игрокам.
            enabled = bool(data.get('enabled', True))
            apply_state = getattr(self.game, 'set_cheats_state', None)
            if callable(apply_state):
                apply_state(enabled, show_banner=enabled)
            data['id'] = client_id
            await self._broadcast(encode(MessageType.CHEATS_STATE, data),
                                  exclude=websocket)

        elif msg_type == MessageType.PING:
            pong = encode(MessageType.PONG, {'t': data.get('t', 0)})
            await websocket.send(pong)

    def _resolve_remote_demolition_target(self, data):
        resolver = getattr(self.game, 'get_demolition_target', None)
        if not callable(resolver):
            return None
        kind = data.get('kind', 'building')
        if kind not in ('building', 'colony', 'colony_structure', 'larva'):
            return None
        try:
            return resolver(kind, int(data.get('tx', 0)), int(data.get('ty', 0)))
        except (TypeError, ValueError):
            return None

    def _remote_worker_in_range(self, client_id: str, target) -> bool:
        state = self.player_states.get(client_id)
        # The first player update may still be in flight when RMB is pressed.
        # Accept that first start, then enforce range on every heartbeat.
        if not isinstance(state, dict):
            return True
        validator = getattr(self.game, 'is_position_in_demolition_range', None)
        if not callable(validator):
            return False
        try:
            return bool(validator(float(state.get('x', 0)), float(state.get('y', 0)), target))
        except (TypeError, ValueError):
            return False

    def _begin_remote_demolition(self, client_id: str, data: dict) -> bool:
        target = self._resolve_remote_demolition_target(data)
        if target is None or not self._remote_worker_in_range(client_id, target):
            return False
        expected_key = getattr(self.game, '_demolition_key', lambda obj: '')(target)
        if data.get('key') != expected_key:
            return False
        register = getattr(self.game, 'register_remote_demolition', None)
        if not callable(register):
            return False
        return register(client_id, data.get('kind', 'building'), target.tx, target.ty) is not None

    def _heartbeat_remote_demolition(self, client_id: str, data: dict) -> None:
        key = data.get('key')
        coordinator = getattr(self.game, 'demolition', None)
        session = coordinator.get(key) if coordinator and key else None
        if session is None or not self._remote_worker_in_range(client_id, session.target):
            stop_worker = getattr(self.game, 'stop_remote_demolition', None)
            if callable(stop_worker):
                stop_worker(client_id, key)
            return
        touch = getattr(self.game, 'touch_remote_demolition', None)
        if callable(touch):
            touch(client_id, key)

    def _apply_chest_transfer(self, client_id: str, data: dict):
        """Атомарно выполнить insert/take для сундука без дюпа предметов."""
        from buildings.chest import Chest

        req_id = data.get('req_id', 0)
        action = str(data.get('action', ''))
        item_type = str(data.get('item', ''))
        try:
            tx = int(data.get('tx', 0))
            ty = int(data.get('ty', 0))
            slot_idx = int(data.get('slot', -1))
            amount = int(data.get('amount', 0))
        except (TypeError, ValueError):
            amount = 0
            tx = ty = 0
            slot_idx = -1

        base_result = {
            'req_id': req_id,
            'ok': False,
            'action': action,
            'tx': tx,
            'ty': ty,
            'slot': slot_idx,
            'item': item_type,
            'requested': max(0, amount),
            'accepted': 0,
            'rev': 0,
            'slots': [],
        }

        if (action not in ('insert', 'take') or not item_type or
                amount <= 0 or amount > MAX_STACK_SIZE or
                getattr(self.game, 'grid', None) is None):
            return base_result, None

        building = self.game.grid.get_building_at(tx, ty)
        if not isinstance(building, Chest):
            return base_result, None

        if not self._remote_worker_in_range(client_id, building):
            snap = building.snapshot()
            base_result['rev'] = snap['rev']
            base_result['slots'] = snap['slots']
            return base_result, None

        accepted = 0
        with building._lock:
            if 0 <= slot_idx < building.inventory.size:
                slot = building.inventory.slots[slot_idx]
                if action == 'insert':
                    if slot.is_empty() or slot.item_type == item_type:
                        accepted = slot.add(item_type, amount)
                else:  # 'take'
                    if not slot.is_empty() and slot.item_type == item_type:
                        accepted = slot.remove(amount)
            if accepted > 0:
                building.inventory_rev += 1
                building._sync_dirty = False
            snap = {
                'tx': int(building.tx),
                'ty': int(building.ty),
                'slots': building.inventory.to_dict(),
                'rev': int(building.inventory_rev),
            }

        base_result.update({
            'ok': accepted > 0,
            'accepted': accepted,
            'rev': snap['rev'],
            'slots': snap['slots'],
        })
        broadcast = (
            make_chest_sync(snap['tx'], snap['ty'], snap['slots'], snap['rev'])
            if accepted > 0 else None
        )
        return base_result, broadcast

    def _apply_sign_update(self, client_id: str, data: dict):
        """Проверить и применить изменение текста таблички на хосте."""
        from buildings.sign import Sign

        if getattr(self.game, 'grid', None) is None:
            return None
        try:
            tx = int(data.get('tx', 0))
            ty = int(data.get('ty', 0))
        except (TypeError, ValueError):
            return None
        building = self.game.grid.get_building_at(tx, ty)
        if not isinstance(building, Sign):
            return None
        if not self._remote_worker_in_range(client_id, building):
            return None
        text = building.set_text(data.get('text', ''))
        return make_sign_update(building.tx, building.ty, text)

    def _broadcast_dirty_chests_messages(self) -> list:
        """Собрать CHEST_SYNC для сундуков, изменённых буром/манипулятором/хостом."""
        grid = getattr(self.game, 'grid', None)
        if grid is None:
            return []
        chunks = (grid.chunks.values() if hasattr(grid, 'chunks') and isinstance(grid.chunks, dict)
                  else getattr(grid, 'active_chunks', ()))
        messages = []
        seen = set()
        for chunk in chunks:
            for building in getattr(chunk, 'buildings', ()):
                if not hasattr(building, 'consume_sync_dirty'):
                    continue
                bid = id(building)
                if bid in seen:
                    continue
                seen.add(bid)
                snap = building.consume_sync_dirty()
                if snap is not None:
                    messages.append(make_chest_sync(
                        snap['tx'], snap['ty'], snap['slots'], snap['rev']
                    ))
        return messages

    def queue_broadcast(self, message: bytes):
        """Поставить сообщение от хоста в очередь рассылки (из главного потока)."""
        self._outbound.append(message)

    async def _broadcast(self, message, exclude=None):
        """Отправить сообщение всем клиентам."""
        disconnected = []
        for ws in list(self.clients):
            if ws == exclude:
                continue
            try:
                await ws.send(message)
            except websockets.exceptions.ConnectionClosed:
                disconnected.append(ws)

        for ws in disconnected:
            self.clients.pop(ws, None)

    def render_remote_players(self, surface, camera):
        """Render connected clients for the host using their last server state."""
        from network.client import RemotePlayer
        live_ids = set()
        for player_id, state in list(self.player_states.items()):
            if not isinstance(state, dict):
                continue
            live_ids.add(player_id)
            player = self._render_players.get(player_id)
            if player is None:
                player = self._render_players[player_id] = RemotePlayer(player_id)
            player.nickname = state.get('nick') or 'Engineer'
            player.update_from_data(state)
            player.update(1 / 60)
            player.render(surface, camera)
        for player_id in set(self._render_players) - live_ids:
            self._render_players.pop(player_id, None)

    async def _send_world_sync(self, websocket):
        """Отправить полное состояние мира новому клиенту."""
        if self.game.grid is None:
            return

        world_data = {
            'grid': self.game.grid.to_dict(),
            'buildings': [b.to_dict() for b in self.game.grid.all_buildings],
            'pollution': self.game.pollution.to_dict(),
            'power': (
                self.game.power_grid.to_dict()
                if getattr(self.game, 'power_grid', None) else {}
            ),
            'research': self.game.research.to_dict(),
            'vehicles': self._vehicle_snapshot(),
            'biters': self.game.biters.to_dict() if self.game.biters else {},
            'seed': (self.game.world_meta or {}).get('seed'),
            'cheats_enabled': bool(
                getattr(self.game, 'cheats_enabled', False)),
            'dropped_items': (
                self.game.dropped_items.to_dict()
                if getattr(self.game, 'dropped_items', None) else []
            ),
        }
        msg = encode(MessageType.WORLD_SYNC, world_data)
        await websocket.send(msg)

    async def _sync_loop(self):
        """Периодическая синхронизация: хост, кусаки, загрязнение."""
        biter_timer = 0.0
        while self.running:
            await asyncio.sleep(0.1)
            biter_timer += 0.1

            # Сообщения, поставленные в очередь главным потоком (читы и т.п.)
            while self._outbound:
                await self._broadcast(self._outbound.pop(0))

            # Обновления сундуков от хоста, буров, конвейеров и манипуляторов
            for chest_msg in self._broadcast_dirty_chests_messages():
                await self._broadcast(chest_msg)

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
                if getattr(self.game, 'research', None):
                    research = self.game.research.to_dict()
                    if research != self._last_research:
                        self._last_research = research
                        await self._broadcast(
                            encode(MessageType.RESEARCH_SYNC, research))
                if self.game.biters:
                    biter_data = {
                        # Keep the legacy key for older clients, while the
                        # stable-ID snapshot also carries colony-loss and egg state.
                        'biters': [
                            {'id': b.entity_id, 'x': round(b.x, 1), 'y': round(b.y, 1),
                             'hp': round(b.health, 1), 'type': b.size_type,
                             'colony_id': b.colony_id, 'orphaned': b.orphaned,
                             'orphan_elapsed': round(b.orphan_elapsed, 3)}
                            for b in self.game.biters.biters
                        ],
                        'parasites': [parasite.to_dict()
                                      for parasite in self.game.biters.biters
                                      if parasite.alive],
                        'structures': [structure.to_dict()
                                       for structure in self.game.biters.structures
                                       if structure.alive],
                        'larvae': [larva.to_dict()
                                   for larva in self.game.biters.larvae
                                   if larva.alive],
                        'destroyed_colonies': sorted(
                            self.game.biters._destroyed_colony_ids
                        ),
                        'colonies': [colony.to_dict()
                                     for colony in self.game.biters.colonies],
                        # Include every actual infected cell, including a
                        # destroyed colony's slow retraction. Territory alone
                        # cannot describe partially faded biomass.
                        'biomass': [
                            [tx, ty, round(strength, 3)]
                            for tx, ty, strength in self.game.grid.iter_biomass_tiles()
                        ],
                        'evolution': round(self.game.pollution.evolution, 4),
                    }
                    msg = encode(MessageType.BITER_SYNC, biter_data)
                    await self._broadcast(msg)

            # 10Hz is smooth enough for progress bars and keeps held-RMB
            # traffic tiny. Empty snapshots clear stale UI after completion.
            sync = getattr(self.game, 'get_demolition_sync', lambda: [])()
            await self._broadcast(encode(MessageType.DEMOLISH_SYNC, {
                'sessions': sync,
            }))
            consume = getattr(self.game, 'consume_demolition_events', None)
            if callable(consume):
                for event in consume():
                    await self._broadcast(encode(MessageType.DEMOLISH_COMPLETE, event))

    def _build_rejection_messages(self, data) -> list:
        """Отказ в постройке плюс здания хоста, занимающие это место."""
        from config import BUILDING_SIZES, Direction

        item_type = data.get('item')
        messages = [encode(MessageType.BUILD_REJECTED, {
            'item': item_type, 'tx': data.get('tx', 0), 'ty': data.get('ty', 0),
        })]
        grid = self.game.grid
        if grid is None or item_type not in BUILDING_SIZES:
            return messages
        try:
            tx, ty = int(data.get('tx', 0)), int(data.get('ty', 0))
        except (TypeError, ValueError):
            return messages
        width, height = BUILDING_SIZES[item_type]
        if data.get('r', 0) in (Direction.EAST, Direction.WEST):
            width, height = height, width
        occupants = {}
        for y in range(ty, ty + height):
            for x in range(tx, tx + width):
                building = grid.get_building_at(x, y)
                if building is not None:
                    occupants[id(building)] = building
        for building in occupants.values():
            messages.append(make_build('host', building.item_type, building.tx,
                                       building.ty, building.rotation))
        return messages

    def _apply_build(self, data):
        """Применить постройку от клиента."""
        from core.game import BUILDING_CLASSES
        from systems.power_grid import SmallPowerPole, BigPowerPole, Substation
        from buildings.pipes import Pipe
        from buildings.rocket_silo import RocketSilo

        if self.game.grid is None:
            return False
        item_type = data.get('item')
        try:
            tx, ty = int(data.get('tx', 0)), int(data.get('ty', 0))
        except (TypeError, ValueError):
            return False
        rotation = data.get('r', 0)

        if item_type not in BUILDING_CLASSES or rotation not in range(4):
            return False

        # Нельзя строить на игроке или на транспорте — иначе тело замуровано.
        blocker = getattr(self.game, 'building_body_blocker', None)
        if callable(blocker) and blocker(tx, ty, item_type, rotation):
            return False

        building = BUILDING_CLASSES[item_type](tx, ty, rotation)
        if not self.game.grid.place_building(building, tx, ty):
            return False

        if hasattr(building, 'pollution_rate') and building.pollution_rate > 0 and self.game.pollution:
            self.game.pollution.register_source(building)
        if isinstance(building, (SmallPowerPole, BigPowerPole, Substation)) and self.game.power_grid:
            self.game.power_grid.add_pole(building)
        if isinstance(building, Pipe) and self.game.fluid_system:
            self.game.fluid_system.mark_dirty()
        if isinstance(building, RocketSilo):
            self.game.rocket_silo = building
        invalidate = getattr(self.game, '_invalidate_neighbors', None)
        if callable(invalidate):
            invalidate(tx, ty)
        return True

    def _apply_demolish(self, data):
        """Apply the legacy instant-demolition packet and annotate its drops."""
        if self.game.grid is None:
            return False
        try:
            tx, ty = int(data.get('tx', 0)), int(data.get('ty', 0))
        except (TypeError, ValueError):
            return False
        building = self.game.grid.get_building_at(tx, ty)
        if building is None:
            return False

        from entities.building_inventory import building_dismantle_contents
        contents = building_dismantle_contents(building)
        position = self.game._building_drop_position(building)
        removed = self.game.grid.remove_building(tx, ty)
        if not removed:
            return False
        self.game._spawn_building_drop_contents(contents, position)
        cleanup = getattr(self.game, '_remove_building_from_systems', None)
        if callable(cleanup):
            cleanup(removed)
        else:
            if self.game.pollution:
                self.game.pollution.unregister_source(removed)

        data.update({
            'item': removed.item_type,
            'drops': [
                {'type': item_type, 'count': count}
                for item_type, count in contents
            ],
            'drop_position': [round(position[0], 1), round(position[1], 1)],
        })
        return True

    def _apply_vehicle_state(self, client_id: str, data: dict) -> bool:
        vehicles = getattr(self.game, 'vehicles', None)
        if vehicles is None:
            return False
        try:
            vehicles.apply_net(data['vehicle'],
                               client_id if data.get('driving') else None,
                               gone=bool(data.get('gone')))
        except (AttributeError, KeyError, TypeError, ValueError):
            logger.warning("Ignored a malformed vehicle update from %s.",
                           client_id)
            return False
        return True

    def _vehicle_snapshot(self) -> list:
        """Все машины мира и кто за рулём — для нового игрока."""
        vehicles = getattr(self.game, 'vehicles', None)
        return [
            dict(vehicle.to_net(with_inventory=True),
                 driver=('host' if vehicle.driver is not None
                         else vehicle.remote_driver))
            for vehicle in (vehicles.vehicles if vehicles else ())
            if vehicle.alive
        ]

    def _apply_shoot(self, data):
        self.game.combat.fire_bullet(
            remote_shot(data, data.get('id', 'remote')))

    def get_player_count(self) -> int:
        return len(self.clients)
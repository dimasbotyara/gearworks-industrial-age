"""
network/client.py — Клиент мультиплеера.
Подключается к серверу, отправляет действия, получает обновления.
"""
import asyncio
import logging
import threading
import time
import uuid
import websockets
from network.protocol import (
    MessageType, encode, decode,
    make_player_update, make_build, make_demolish,
    make_demolish_start, make_demolish_heartbeat, make_demolish_stop,
    make_shoot, remote_shot, make_chat, make_cheats_state,
    make_chest_transfer, make_sign_update,
)


logger = logging.getLogger("gearworks.network.client")


class RemotePlayer:
    """Удалённый игрок (другие игроки на сервере)."""

    def __init__(self, player_id: str):
        self.id = player_id
        self.nickname = "Remote"
        self.x = 0.0
        self.y = 0.0
        self.angle = 0.0
        self.health = 200.0
        self.alive = True
        self.in_vehicle = False
        self._lerp_x = 0.0
        self._lerp_y = 0.0
        self._lerp_speed = 10.0
        self._has_position = False

    def update_from_data(self, data: dict):
        if 'x' in data:
            self._lerp_x = data['x']
        if 'y' in data:
            self._lerp_y = data['y']
        if not self._has_position and ('x' in data or 'y' in data):
            self.x = self._lerp_x
            self.y = self._lerp_y
            self._has_position = True
        self.angle = data.get('a', self.angle)
        self.health = data.get('hp', self.health)
        self.in_vehicle = data.get('v', False)

    def update(self, dt):
        # Интерполяция для плавности
        t = min(1.0, self._lerp_speed * dt)
        self.x += (self._lerp_x - self.x) * t
        self.y += (self._lerp_y - self.y) * t

    def render(self, surface, camera):
        import pygame
        from config import Colors
        import math

        sx, sy = camera.world_to_screen(self.x, self.y)
        isx, isy = int(sx), int(sy)
        r = max(3, int(10 * camera.zoom))

        # За рулём самого игрока не видно: рисуется машина и ник над ней
        if self.in_vehicle:
            r = int(44 * camera.zoom)
        else:
            # Тело (другой цвет)
            pygame.draw.circle(surface, (60, 60, 180), (isx, isy), r)
            pygame.draw.circle(surface, (80, 80, 220), (isx, isy), r, 2)

            # Направление
            line_len = r + int(5 * camera.zoom)
            end_x = int(isx + math.cos(self.angle) * line_len)
            end_y = int(isy + math.sin(self.angle) * line_len)
            pygame.draw.line(surface, Colors.YELLOW_WARN,
                             (isx, isy), (end_x, end_y),
                             max(1, int(2 * camera.zoom)))

        # Ник
        if camera.zoom > 0.4:
            from utils import create_font, draw_text
            font = create_font(max(8, int(10 * camera.zoom)))
            draw_text(surface, self.nickname, isx, isy - r - 14,
                      font, (150, 150, 255), anchor="center")


def apply_vehicle_snapshot(game, vehicles: list):
    """Машины хоста при подключении; свои локальные заменяются."""
    manager = getattr(game, 'vehicles', None)
    if manager is None:
        return
    if game.player is not None and game.player.in_vehicle:
        game.player.exit_vehicle()
    manager.vehicles.clear()
    for data in vehicles:
        manager.apply_net(data, data.get('driver'))


class GameClient:
    """
    WebSocket клиент мультиплеера.
    """

    def __init__(self, game):
        self.game = game
        self.player_id = None
        settings = getattr(game, 'settings', {})
        profile_id = settings.get('multiplayer_profile_id') if isinstance(settings, dict) else None
        if not isinstance(profile_id, str) or not profile_id:
            profile_id = uuid.uuid4().hex
            if isinstance(settings, dict):
                settings['multiplayer_profile_id'] = profile_id
                manager = getattr(game, 'settings_manager', None)
                if manager and hasattr(manager, 'save'):
                    manager.save(settings)
        self.profile_id = profile_id
        self._inventory_sync_received = False
        self._last_inventory_payload = None
        self._chest_req_counter = 0
        self._pending_chest_requests = {}
        self.connected = False
        self.remote_players = {}  # id -> RemotePlayer

        self._thread = None
        self._loop = None
        self._ws = None
        self._send_queue = []
        self._recv_queue = []  # Потокобезопасная очередь полученных сообщений

        # Частота отправки позиции
        self._send_timer = 0.0
        self._send_interval = 0.05  # 20 Гц

        # Пинг
        self.ping = 0
        self._ping_timer = 0.0
        self._ping_sent_at = 0.0

        # Переподключение
        self.host = None
        self.port = None
        self.should_reconnect = False
        self.reconnecting = False
        self.reconnect_attempts = 0
        self.max_reconnect_attempts = 5
        self.reconnect_delay = 2.0
        self._reconnect_delay_current = 2.0
        self.status = "disconnected"  # disconnected|connecting|connected|reconnecting|error

    def connect(self, host: str, port: int = 7777):
        """Подключиться к серверу."""
        # Gracefully close any old socket before replacing the client thread.
        # Stopping its event loop under run_until_complete() can strand a
        # held-RMB worker until the server heartbeat expires.
        self.should_reconnect = False
        self._schedule_socket_close(self._loop)
        old_thread = self._thread
        if old_thread and old_thread.is_alive() and old_thread is not threading.current_thread():
            old_thread.join(timeout=2)

        self.host = host
        self.port = int(port)
        self.should_reconnect = True
        self.reconnecting = False
        self.reconnect_attempts = 0
        self._reconnect_delay_current = self.reconnect_delay
        self.status = "connecting"
        self.connected = False
        self._inventory_sync_received = False
        self._pending_chest_requests.clear()
        self._last_inventory_payload = None
        self.player_id = None
        self.remote_players.clear()
        self._send_queue.clear()
        self._recv_queue.clear()
        self._thread = threading.Thread(
            target=self._run_client, daemon=True, name="gearworks-net-client"
        )
        self._thread.start()
        logger.info("Connecting to multiplayer server at %s:%d...", host, self.port)

    def disconnect(self):
        self.should_reconnect = False
        self.reconnecting = False
        self.status = "disconnected"
        # Close the websocket in its own event loop. Besides avoiding pending
        # asyncio tasks, this lets the host remove the active demolition
        # worker immediately rather than waiting for a stale heartbeat.
        self._schedule_socket_close(self._loop)
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)
        self.connected = False
        self._pending_chest_requests.clear()

    def _schedule_socket_close(self, loop):
        """Ask a client-loop-owned websocket to close without stopping its loop."""
        if loop is None or not loop.is_running():
            return

        async def close_socket():
            websocket = self._ws
            if websocket is not None:
                try:
                    await websocket.close()
                except Exception:
                    logger.debug("Could not close multiplayer socket cleanly.",
                                 exc_info=True)

        try:
            asyncio.run_coroutine_threadsafe(close_socket(), loop)
        except Exception:
            # The loop may have just ended; its normal finally block clears
            # the connection state in that case.
            pass

    def _run_client(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._client_main())
        except Exception:
            logger.exception("Multiplayer client stopped unexpectedly.")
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
                pass
            try:
                self._loop.close()
            except Exception:
                pass
            self._loop = None

    async def _client_main(self):
        while self.should_reconnect and self.host and self.port:
            uri = f"ws://{self.host}:{self.port}"
            try:
                self.status = "reconnecting" if self.reconnect_attempts > 0 else "connecting"
                # На переподключении очищаем устаревших удалённых игроков
                if self.reconnect_attempts > 0:
                    self.remote_players.clear()
                    self._send_queue.clear()
                    self._recv_queue.clear()
                    self.player_id = None
                await self._client_loop(uri)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Multiplayer connection failed: %s", exc)

            self.connected = False
            self._ws = None

            if not self.should_reconnect:
                break

            self.reconnect_attempts += 1
            if self.reconnect_attempts > self.max_reconnect_attempts:
                logger.error(
                    "Maximum reconnect attempts reached (%d).",
                    self.max_reconnect_attempts,
                )
                self.status = "error"
                self.should_reconnect = False
                break

            self.reconnecting = True
            self.status = "reconnecting"
            delay = min(self._reconnect_delay_current, 15.0)
            logger.warning(
                "Reconnecting in %.1f seconds (attempt %d/%d)...",
                delay, self.reconnect_attempts, self.max_reconnect_attempts,
            )
            try:
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                break
            self._reconnect_delay_current = min(delay * 2, 15.0)

        self.connected = False
        self.reconnecting = False
        if self.status not in ("error", "disconnected"):
            self.status = "disconnected"
        logger.info("Multiplayer client disconnected.")

    async def _client_loop(self, uri):
        async with websockets.connect(
            uri, max_size=10 * 1024 * 1024
        ) as ws:
            self._ws = ws
            self.connected = True
            self.reconnecting = False
            self.reconnect_attempts = 0
            self._reconnect_delay_current = self.reconnect_delay
            self.status = "connected"
            logger.info("Connected to the multiplayer server.")

            # Отправляем рукопожатие с постоянным ID профиля для загрузки
            # инвентаря с хоста после переподключения.
            self._inventory_sync_received = False
            self._last_inventory_payload = None
            nickname = self.game.settings.get('nickname', 'Engineer')
            handshake = encode(MessageType.HANDSHAKE, {
                'nickname': nickname,
                'profile_id': self.profile_id,
            })
            await ws.send(handshake)

            # Запускаем параллельные задачи
            recv_task = asyncio.ensure_future(self._receive_loop(ws))
            send_task = asyncio.ensure_future(self._send_loop(ws))

            done, pending = await asyncio.wait(
                [recv_task, send_task],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            # gather собирает и CancelledError отменённой задачи. Раньше она
            # выходила наружу, и клиент принимал обрыв связи за остановку:
            # автоматического переподключения не было.
            await asyncio.gather(*done, *pending, return_exceptions=True)

    async def _receive_loop(self, ws):
        """Получение сообщений от сервера."""
        async for raw in ws:
            self._recv_queue.append(raw)

    async def _send_loop(self, ws):
        """Отправка сообщений на сервер."""
        while self.connected:
            while self._send_queue:
                msg = self._send_queue.pop(0)
                try:
                    await ws.send(msg)
                except Exception:
                    break
            await asyncio.sleep(0.01)

    def update(self, dt):
        """Вызывается из основного потока каждый кадр."""
        if not self.connected:
            return

        # Обрабатываем полученные сообщения
        while self._recv_queue:
            raw = self._recv_queue.pop(0)
            try:
                self._process_message(raw)
            except Exception as exc:
                logger.warning("Could not process a server message: %s", exc)

        # Отправляем изменившийся инвентарь на хост после получения снимка.
        self._send_inventory_update()

        # Отправляем позицию
        self._send_timer += dt
        if self._send_timer >= self._send_interval:
            self._send_timer = 0.0
            self._send_player_state()

        # Пинг
        self._ping_timer += dt
        if self._ping_timer >= 2.0:
            self._ping_timer = 0.0
            self._ping_sent_at = time.time()
            self._send_queue.append(
                encode(MessageType.PING, {'t': self._ping_sent_at})
            )

        # Обновляем удалённых игроков
        for rp in self.remote_players.values():
            rp.update(dt)

    def _process_message(self, raw):
        """Обработать полученное сообщение."""
        msg_type, data, ts = decode(raw)

        if msg_type == MessageType.HANDSHAKE_ACK:
            self.player_id = data.get('id')
            logger.info("Assigned multiplayer player ID: %s.", self.player_id)

        elif msg_type == MessageType.INVENTORY_SYNC:
            if data.get('profile_id') == self.profile_id:
                player = getattr(self.game, 'player', None)
                saved_inventory = data.get('inventory')
                if player and isinstance(saved_inventory, list):
                    player.inventory.load_from_dict(saved_inventory)
                self._inventory_sync_received = True
                self._send_inventory_update(force=True)

        elif msg_type == MessageType.PLAYER_UPDATE:
            pid = data.get('id')
            if pid and pid != self.player_id:
                if pid not in self.remote_players:
                    self.remote_players[pid] = RemotePlayer(pid)
                remote = self.remote_players[pid]
                remote.nickname = data.get('nick') or ('Host' if pid == 'host' else remote.nickname)
                remote.update_from_data(data)

        elif msg_type == MessageType.PLAYER_JOIN:
            pid = data.get('id')
            if pid and pid != self.player_id:
                rp = RemotePlayer(pid)
                rp.nickname = data.get('nick') or ('Host' if pid == 'host' else rp.nickname)
                self.remote_players[pid] = rp
                logger.info("Remote player joined: %s.", pid)

        elif msg_type == MessageType.PLAYER_LEAVE:
            pid = data.get('id')
            self.remote_players.pop(pid, None)
            if getattr(self.game, 'vehicles', None):
                self.game.vehicles.release_driver(pid)
            logger.info("Remote player left: %s.", pid)

        elif msg_type == MessageType.BUILD:
            self._apply_remote_build(data)

        elif msg_type == MessageType.BUILD_REJECTED:
            self._apply_build_rejected(data)

        elif msg_type == MessageType.DEMOLISH:
            # Legacy host packets from older clients remove immediately.
            self._apply_remote_demolish(data)

        elif msg_type == MessageType.DEMOLISH_SYNC:
            apply_sync = getattr(self.game, 'apply_demolition_sync', None)
            if callable(apply_sync):
                apply_sync(data.get('sessions', []))

        elif msg_type == MessageType.DEMOLISH_COMPLETE:
            apply_complete = getattr(self.game, 'apply_remote_demolition_complete', None)
            if callable(apply_complete):
                apply_complete(data)

        elif msg_type == MessageType.CHEST_TRANSFER_RESULT:
            self._apply_chest_transfer_result(data)

        elif msg_type == MessageType.CHEST_SYNC:
            self._apply_chest_sync(data)

        elif msg_type == MessageType.SIGN_UPDATE:
            self._apply_sign_update(data)

        elif msg_type == MessageType.VEHICLE_STATE:
            if getattr(self.game, 'vehicles', None):
                self.game.vehicles.apply_net(
                    data['vehicle'],
                    data.get('id') if data.get('driving') else None,
                    gone=bool(data.get('gone')))

        elif msg_type == MessageType.RESEARCH_SYNC:
            self._apply_research_sync(data)

        elif msg_type == MessageType.SHOOT:
            self._apply_remote_shoot(data)

        elif msg_type == MessageType.CHAT:
            nick = data.get('nick', 'Unknown')
            text = data.get('text', '')
            chat = getattr(self.game, 'chat', None)
            if chat:
                chat.add_message(nick, text)

        elif msg_type == MessageType.CHEATS_STATE:
            enabled = bool(data.get('enabled', True))
            apply_state = getattr(self.game, 'set_cheats_state', None)
            if callable(apply_state):
                apply_state(enabled, show_banner=enabled)

        elif msg_type == MessageType.WORLD_SYNC:
            self._apply_world_sync(data)

        elif msg_type == MessageType.BITER_SYNC:
            self._apply_biter_sync(data)

        elif msg_type == MessageType.PONG:
            sent = data.get('t', 0)
            self.ping = int((time.time() - sent) * 1000)

    def _send_inventory_update(self, force=False):
        """Send a changed local inventory snapshot after server sync completes."""
        player = getattr(self.game, 'player', None)
        if not self._inventory_sync_received or player is None:
            return
        inventory = player.inventory.to_dict()
        if force or inventory != self._last_inventory_payload:
            self._send_queue.append(encode(MessageType.INVENTORY_UPDATE, {
                'inventory': inventory,
            }))
            self._last_inventory_payload = inventory

    def _send_player_state(self):
        if self.player_id is None or self.game.player is None:
            return
        p = self.game.player
        msg = make_player_update(
            self.player_id, p.x, p.y, p.angle, p.health,
            p.in_vehicle is not None
        )
        self._send_queue.append(msg)

    def send_build(self, item_type, tx, ty, rotation):
        if self.player_id:
            msg = make_build(self.player_id, item_type, tx, ty, rotation)
            self._send_queue.append(msg)

    def send_demolish(self, tx, ty):
        """Legacy instant-demolish API retained for pre-coop callers."""
        if self.player_id:
            msg = make_demolish(self.player_id, tx, ty)
            self._send_queue.append(msg)

    def send_demolish_start(self, key, kind, tx, ty):
        if self.player_id:
            self._send_queue.append(make_demolish_start(
                self.player_id, key, kind, tx, ty
            ))

    def send_demolish_heartbeat(self, key):
        if self.player_id:
            self._send_queue.append(make_demolish_heartbeat(self.player_id, key))

    def send_demolish_stop(self, key):
        if self.player_id:
            self._send_queue.append(make_demolish_stop(self.player_id, key))

    def has_pending_chest_slot(self, tx: int, ty: int, slot: int) -> bool:
        """Есть ли неподтверждённая операция взятия/вставки по этому слоту."""
        target = (int(tx), int(ty), int(slot))
        for req in self._pending_chest_requests.values():
            if (req['tx'], req['ty'], req['slot']) == target:
                return True
        return False

    def request_chest_transfer(self, action: str, tx: int, ty: int,
                               slot: int, item_type: str, amount: int) -> int | None:
        """Отправить атомарный запрос хосту на вставку/изъятие из сундука."""
        if not self.player_id or amount <= 0 or action not in ('insert', 'take'):
            return None
        self._chest_req_counter += 1
        req_id = self._chest_req_counter
        self._pending_chest_requests[req_id] = {
            'action': action,
            'tx': int(tx),
            'ty': int(ty),
            'slot': int(slot),
            'item': str(item_type),
            'requested': int(amount),
        }
        self._send_queue.append(make_chest_transfer(
            req_id, action, tx, ty, slot, item_type, amount
        ))
        return req_id

    def send_sign_update(self, tx: int, ty: int, text: str):
        """Отправить обновлённый текст таблички на хост."""
        if self.player_id:
            self._send_queue.append(make_sign_update(tx, ty, text))

    def _give_chest_items_to_player(self, item_type: str, amount: int):
        """Выдать/вернуть предметы игроку без потери и без дюпа."""
        player = getattr(self.game, 'player', None)
        remaining = int(amount)
        if not player or not item_type or remaining <= 0:
            return
        cursor = getattr(player, 'cursor_stack', None)
        if cursor is not None and (cursor.is_empty() or cursor.item_type == item_type):
            added = cursor.add(item_type, remaining)
            remaining -= added
        if remaining > 0 and getattr(player, 'inventory', None) is not None:
            remaining = player.inventory.add_item(item_type, remaining)
        if remaining > 0:
            dropper = getattr(self.game, '_spawn_world_drop', None)
            if callable(dropper):
                dropper(item_type, remaining)
        self._send_inventory_update()

    def _apply_chest_sync(self, data: dict):
        grid = getattr(self.game, 'grid', None)
        if grid is None:
            return
        try:
            tx = int(data.get('tx', 0))
            ty = int(data.get('ty', 0))
            rev = int(data.get('rev', 0))
        except (TypeError, ValueError):
            return
        building = grid.get_building_at(tx, ty)
        if building is not None and hasattr(building, 'apply_sync'):
            building.apply_sync(data.get('slots', []), rev)

    def _apply_chest_transfer_result(self, data: dict):
        req_id = data.get('req_id')
        req = self._pending_chest_requests.pop(req_id, None)
        # Обновляем состояние сундука независимо от pending (по rev-защите)
        self._apply_chest_sync(data)
        if req is None:
            return

        requested = req['requested']
        try:
            accepted = max(0, min(requested, int(data.get('accepted', 0))))
        except (TypeError, ValueError):
            accepted = 0

        if req['action'] == 'take' and accepted > 0:
            self._give_chest_items_to_player(req['item'], accepted)
        elif req['action'] == 'insert' and accepted < requested:
            self._give_chest_items_to_player(req['item'], requested - accepted)

    def _apply_sign_update(self, data: dict):
        grid = getattr(self.game, 'grid', None)
        if grid is None:
            return
        try:
            tx = int(data.get('tx', 0))
            ty = int(data.get('ty', 0))
        except (TypeError, ValueError):
            return
        building = grid.get_building_at(tx, ty)
        if building is not None and hasattr(building, 'set_text') and getattr(building, 'item_type', None) == 'sign':
            building.set_text(data.get('text', ''))

    def send_vehicle(self, data: dict):
        if self.player_id:
            self._send_queue.append(encode(
                MessageType.VEHICLE_STATE, dict(data, id=self.player_id)))

    def send_research(self, key):
        if self.player_id:
            self._send_queue.append(
                encode(MessageType.RESEARCH_SELECT, {'key': key}))

    def _apply_research_sync(self, data: dict):
        """Прогресс исследований общий, и считает его хост."""
        research = getattr(self.game, 'research', None)
        if research is None:
            return
        finished = set(research.get_completed_research())
        research.load_from_dict(data)
        for key in research.get_completed_research():
            if key not in finished:
                self.game._announce_research(key)

    def send_shoot(self, x, y, angle, weapon):
        if self.player_id:
            msg = make_shoot(self.player_id, x, y, angle, weapon)
            self._send_queue.append(msg)

    def send_chat(self, text):
        if self.player_id:
            nick = self.game.settings.get('nickname', 'Engineer')
            msg = make_chat(self.player_id, nick, text)
            self._send_queue.append(msg)

    def send_cheats_state(self, enabled: bool):
        """Сообщить серверу и другим игрокам о включении читов."""
        if self.player_id:
            self._send_queue.append(
                make_cheats_state(self.player_id, bool(enabled)))

    def _apply_remote_build(self, data):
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
        if hasattr(building, '_authority_client'):
            building._authority_client = True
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
        invalidate = getattr(self.game, '_invalidate_neighbors', None)
        if callable(invalidate):
            invalidate(tx, ty)

    def _apply_build_rejected(self, data):
        """Хост отклонил постройку: убрать «призрак» и вернуть предмет."""
        from entities.building_inventory import building_dismantle_contents

        game = self.game
        if game.grid is None:
            return
        try:
            tx, ty = int(data.get('tx', 0)), int(data.get('ty', 0))
        except (TypeError, ValueError):
            return
        building = game.grid.get_building_at(tx, ty)
        if (building is None or building.item_type != data.get('item')
                or (building.tx, building.ty) != (tx, ty)):
            return
        contents = building_dismantle_contents(building)
        position = game._building_drop_position(building)
        removed = game.grid.remove_building(tx, ty)
        if not removed:
            return
        game._remove_building_from_systems(removed)
        game._spawn_building_drop_contents(contents, position)
        overflow = game.player.inventory.add_item(removed.item_type, 1)
        if overflow:
            game._spawn_world_drop(removed.item_type, overflow)

    def _apply_remote_demolish(self, data):
        import math
        from config import ItemType, TILE_SIZE
        from entities.building_inventory import building_dismantle_contents

        if self.game.grid is None:
            return
        try:
            tx, ty = int(data.get('tx', 0)), int(data.get('ty', 0))
        except (TypeError, ValueError):
            return
        building = self.game.grid.get_building_at(tx, ty)
        contents = (building_dismantle_contents(building)
                    if building is not None else [])
        position = (self.game._building_drop_position(building)
                    if building is not None else
                    ((tx + 0.5) * TILE_SIZE, (ty + 0.5) * TILE_SIZE))
        removed = self.game.grid.remove_building(tx, ty) if building else None
        if removed:
            cleanup = getattr(self.game, '_remove_building_from_systems', None)
            if callable(cleanup):
                cleanup(removed)
            elif self.game.pollution:
                self.game.pollution.unregister_source(removed)

        # New hosts include an authoritative drop snapshot; if talking to an
        # older host, recover what this client's mirrored building still has.
        valid_types = {
            value for name, value in vars(ItemType).items()
            if not name.startswith('_') and isinstance(value, str)
        }
        if isinstance(data.get('drops'), list):
            contents = []
            for entry in data['drops']:
                if not isinstance(entry, dict):
                    continue
                item_type = entry.get('type')
                try:
                    count = int(entry.get('count', 0))
                except (TypeError, ValueError, OverflowError):
                    continue
                if item_type in valid_types and 0 < count <= 10000:
                    contents.append((item_type, count))
        raw_position = data.get('drop_position')
        if isinstance(raw_position, (list, tuple)) and len(raw_position) == 2:
            try:
                candidate = (float(raw_position[0]), float(raw_position[1]))
                if all(math.isfinite(value) for value in candidate):
                    position = candidate
            except (TypeError, ValueError, OverflowError):
                pass
        self.game._spawn_building_drop_contents(contents, position)

        if (data.get('reward_to') == self.player_id and
                data.get('item') in valid_types and
                getattr(self.game, 'player', None)):
            overflow = self.game.player.inventory.add_item(data['item'], 1)
            if overflow:
                self.game._spawn_world_drop(data['item'], overflow)

    def _apply_remote_shoot(self, data):
        self.game.combat.fire_bullet(remote_shot(data, 'remote'))

    def _apply_world_sync(self, data):
        """Применить полную синхронизацию мира."""
        logger.info("Received world synchronization from the host.")
        game = self.game

        # Если сид отличается — пересоздаём мир, чтобы совпадал с хостом.
        # Сохраняем инвентарь, если INVENTORY_SYNC успел прийти раньше WORLD_SYNC.
        seed = data.get('seed')
        local_seed = (game.world_meta or {}).get('seed')
        if seed is not None and seed != local_seed and hasattr(game, '_generate_world_sync'):
            saved_inv = (game.player.inventory.to_dict()
                         if getattr(game, 'player', None) else None)
            game._generate_world_sync(seed=seed)
            if saved_inv is not None and getattr(game, 'player', None):
                game.player.inventory.load_from_dict(saved_inv)
                if hasattr(game.player, 'sync_hotbar_selection'):
                    game.player.sync_hotbar_selection()

        if game.grid is None:
            return

        # Загружаем здания (снимок хоста)
        if 'buildings' in data:
            from save.save_system import SaveSystem
            from systems.power_grid import SmallPowerPole, BigPowerPole, Substation
            from buildings.rocket_silo import RocketSilo

            # Очищаем локальные здания перед применением снимка
            for b in list(game.grid.all_buildings):
                game.grid.remove_building(b.tx, b.ty)
                if hasattr(game, 'pollution') and game.pollution:
                    game.pollution.unregister_source(b)

            saver = SaveSystem()
            saver._load_buildings(data['buildings'], game)
            for b in game.grid.all_buildings:
                if hasattr(b, '_authority_client'):
                    b._authority_client = True

            # Регистрируем столбы/шахту в подсистемах
            if game.power_grid:
                game.power_grid.poles.clear()
                for b in game.grid.all_buildings:
                    if isinstance(b, (SmallPowerPole, BigPowerPole, Substation)):
                        game.power_grid.poles.append(b)
                if 'power' in data and hasattr(game.power_grid, 'load_connections'):
                    game.power_grid.load_connections(data['power'])
                rebuild = getattr(game.power_grid, 'rebuild_networks', None)
                if not callable(rebuild):
                    rebuild = getattr(game.power_grid, 'rebuild', None)
                if callable(rebuild):
                    rebuild()

            game.rocket_silo = None
            for b in game.grid.all_buildings:
                if isinstance(b, RocketSilo):
                    game.rocket_silo = b
                    break

            if game.fluid_system:
                game.fluid_system.mark_dirty()

        if 'research' in data and game.research:
            game.research.load_from_dict(data['research'])

        if 'vehicles' in data:
            apply_vehicle_snapshot(game, data['vehicles'])

        if 'pollution' in data and getattr(game, 'pollution', None):
            game.pollution.load_from_dict(data['pollution'])

        # Terrain generation is deterministic from the seed. Synchronize the
        # sparse biomass state separately so a joining client sees both live
        # territory and cells already fading after a colony was destroyed.
        if 'grid' in data and game.grid:
            sync_biomass = getattr(game.grid, 'sync_biomass_from_grid_data', None)
            if callable(sync_biomass):
                sync_biomass(data['grid'])

        if 'biters' in data and game.biters:
            game.biters.load_from_dict(data['biters'])

        # Читы — свойство мира: подключившийся игрок видит только индикатор,
        # плашка при синхронизации не показывается.
        if 'cheats_enabled' in data:
            set_state = getattr(game, 'set_cheats_state', None)
            if callable(set_state):
                set_state(bool(data.get('cheats_enabled', False)),
                          show_banner=False)

        if 'dropped_items' in data and getattr(game, 'dropped_items', None):
            game.dropped_items.load_from_dict(data.get('dropped_items', []))

    def _apply_biter_sync(self, data):
        """Synchronize colony development, biomass and global evolution."""
        if self.game.pollution:
            self.game.pollution.evolution = data.get('evolution',
                                                      self.game.pollution.evolution)
        if self.game.biters and 'colonies' in data:
            self.game.biters.sync_colonies_from_data(data.get('colonies', []))
        if self.game.biters:
            self.game.biters.sync_dynamic_entities_from_data(data)
        if self.game.grid and 'biomass' in data:
            replace_biomass = getattr(self.game.grid, 'replace_biomass_snapshot', None)
            if callable(replace_biomass):
                replace_biomass(data.get('biomass', []))

    def render_remote_players(self, surface, camera):
        """Отрисовка удалённых игроков."""
        for rp in self.remote_players.values():
            rp.render(surface, camera)
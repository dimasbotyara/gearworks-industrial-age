import asyncio
import unittest
from types import SimpleNamespace

from config import ItemType
from entities.inventory import Inventory
from network.client import GameClient
from network.protocol import MessageType, decode, encode
from network.server import GameServer


class MemorySettings:
    def __init__(self):
        self.saved = None

    def save(self, settings):
        self.saved = dict(settings)


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, message):
        self.sent.append(message)


class MultiplayerInventoryTests(unittest.TestCase):
    def test_client_restores_inventory_and_sends_initial_snapshot(self):
        settings = {}
        manager = MemorySettings()
        game = SimpleNamespace(
            settings=settings,
            settings_manager=manager,
            player=SimpleNamespace(inventory=Inventory(3)),
        )
        client = GameClient(game)

        self.assertEqual(settings['multiplayer_profile_id'], client.profile_id)
        self.assertEqual(manager.saved['multiplayer_profile_id'], client.profile_id)

        saved_inventory = [
            {'type': ItemType.IRON_PLATE, 'count': 12},
            None,
            None,
        ]
        client._process_message(encode(MessageType.INVENTORY_SYNC, {
            'profile_id': client.profile_id,
            'inventory': saved_inventory,
        }))

        self.assertEqual(game.player.inventory.count_item(ItemType.IRON_PLATE), 12)
        self.assertTrue(client._inventory_sync_received)
        msg_type, data, _ = decode(client._send_queue[-1])
        self.assertEqual(msg_type, MessageType.INVENTORY_UPDATE)
        self.assertEqual(data['inventory'], saved_inventory)

    def test_server_restores_and_keeps_inventory_by_profile_id(self):
        profile_id = 'stable-profile-id'
        previous_inventory = [{'type': ItemType.IRON_PLATE, 'count': 5}, None]
        game = SimpleNamespace(multiplayer_inventories={
            profile_id: {'nickname': 'Engineer', 'inventory': previous_inventory}
        })
        server = GameServer(game)
        websocket = FakeWebSocket()
        client = {'id': 'session-id', 'nickname': 'Unknown'}
        server.clients[websocket] = client

        asyncio.run(server._process_message(websocket, encode(MessageType.HANDSHAKE, {
            'nickname': 'Engineer',
            'profile_id': profile_id,
        })))
        self.assertEqual(client['profile_id'], profile_id)
        response_type, response, _ = decode(websocket.sent[-1])
        self.assertEqual(response_type, MessageType.INVENTORY_SYNC)
        self.assertEqual(response['profile_id'], profile_id)
        self.assertEqual(response['inventory'], previous_inventory)

        slots = [{'type': ItemType.COAL, 'count': 9}, None]
        asyncio.run(server._process_message(websocket, encode(MessageType.INVENTORY_UPDATE, {
            'inventory': slots,
        })))

        self.assertEqual(game.multiplayer_inventories[profile_id], {
            'nickname': 'Engineer',
            'inventory': slots,
        })

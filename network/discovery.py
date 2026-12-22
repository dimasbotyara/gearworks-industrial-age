"""
network/discovery.py — Автообнаружение хостов в локальной сети (UDP broadcast).
"""
import json
import logging
import socket
import threading
import time


DISCOVERY_PORT = 7779
DISCOVERY_MAGIC = "gearworks_host"
logger = logging.getLogger("gearworks.network.discovery")


class LanBeacon:
    """Периодически рассылает beacon хоста в локальную сеть."""

    def __init__(self, game_port: int, name_getter, player_count_getter,
                 discovery_port: int = DISCOVERY_PORT, interval: float = 2.0):
        self.game_port = int(game_port)
        self.name_getter = name_getter
        self.player_count_getter = player_count_getter
        self.discovery_port = int(discovery_port)
        self.interval = float(interval)
        self.running = False
        self._thread = None

    def start(self):
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="gearworks-lan-beacon")
        self._thread.start()

    def stop(self):
        self.running = False
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _build_payload(self) -> bytes:
        name = "Host"
        players = 0
        try:
            name = str(self.name_getter() or "Host")[:32]
        except Exception:
            pass
        try:
            players = int(self.player_count_getter() or 0)
        except Exception:
            pass
        payload = {
            "type": DISCOVERY_MAGIC,
            "port": self.game_port,
            "name": name,
            "players": players,
            "version": 1,
        }
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def _run(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(1.0)
            while self.running:
                data = self._build_payload()
                for target in (("255.255.255.255", self.discovery_port),):
                    try:
                        sock.sendto(data, target)
                    except Exception:
                        pass
                # Спим короткими шагами, чтобы stop() был отзывчивым.
                slept = 0.0
                while self.running and slept < self.interval:
                    time.sleep(0.1)
                    slept += 0.1
        finally:
            try:
                sock.close()
            except Exception:
                pass


class LanScanner:
    """Слушает beacon'ы хостов в локальной сети."""

    def __init__(self, discovery_port: int = DISCOVERY_PORT):
        self.discovery_port = int(discovery_port)
        self.hosts = {}  # (ip, port) -> info
        self.running = False
        self._thread = None
        self._lock = threading.Lock()
        self._socket = None

    def start(self):
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="gearworks-lan-scanner")
        self._thread.start()

    def stop(self):
        self.running = False
        sock = self._socket
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None
        self._socket = None

    def clear(self):
        with self._lock:
            self.hosts.clear()

    def get_hosts(self, max_age: float = 6.0) -> list:
        now = time.time()
        with self._lock:
            stale = [k for k, v in self.hosts.items()
                     if now - v.get("last_seen", 0) > max_age]
            for k in stale:
                del self.hosts[k]
            hosts = list(self.hosts.values())
        hosts.sort(key=lambda h: (h.get("name", ""), h.get("ip", ""), h.get("port", 0)))
        return hosts

    def _run(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket = sock
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            try:
                sock.bind(("", self.discovery_port))
            except OSError as exc:
                logger.warning("Could not start the LAN scanner: %s", exc)
                return
            sock.settimeout(1.0)

            while self.running:
                try:
                    data, addr = sock.recvfrom(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break
                self._handle_packet(data, addr)
        finally:
            try:
                sock.close()
            except Exception:
                pass
            self._socket = None

    def _handle_packet(self, data: bytes, addr):
        try:
            payload = json.loads(data.decode("utf-8"))
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        if payload.get("type") != DISCOVERY_MAGIC:
            return
        port = payload.get("port")
        if not isinstance(port, int) or not (1 <= port <= 65535):
            return

        # Чужой пакет с мусором не должен ронять поток поиска серверов.
        try:
            players = max(0, int(payload.get("players", 0) or 0))
        except (TypeError, ValueError, OverflowError):
            players = 0

        ip = addr[0]
        entry = {
            "ip": ip,
            "port": port,
            "name": str(payload.get("name", "Host"))[:32],
            "players": players,
            "last_seen": time.time(),
        }
        with self._lock:
            self.hosts[(ip, port)] = entry

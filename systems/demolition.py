"""Shared, interruption-safe manual demolition coordination.

The game is deliberately small enough that a full ECS is unnecessary, but
manual deconstruction still needs one authoritative place for its state.  A
session belongs to a world object, not to one player: joining or leaving a
session changes only its worker count and never rewinds completed work.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
from typing import Any, Callable


@dataclass
class DemolitionSession:
    """Progress and workers for one dismantled object."""

    key: str
    target: Any
    kind: str
    total: float
    metadata: dict[str, Any] = field(default_factory=dict)
    progress: float = 0.0
    workers: dict[str, float] = field(default_factory=dict)
    reward_worker: str | None = None

    @property
    def worker_count(self) -> int:
        return len(self.workers)

    @property
    def fraction(self) -> float:
        if self.total <= 0:
            return 1.0
        return max(0.0, min(1.0, self.progress / self.total))


class CooperativeDemolition:
    """Coordinates manual demolition without losing progress on joins/leaves.

    ``touch`` is a lightweight heartbeat.  A stale worker is discarded after
    ``worker_timeout`` so a client that loses connection while holding RMB can
    never keep contributing damage.  The class is lock-protected because a
    multiplayer server receives heartbeats on its websocket thread while the
    host updates game simulation on the main thread.
    """

    def __init__(self, worker_timeout: float = 1.25):
        self.worker_timeout = max(0.1, float(worker_timeout))
        self._time = 0.0
        self._sessions: dict[str, DemolitionSession] = {}
        self._lock = threading.RLock()

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._time = 0.0

    def get(self, key: str | None) -> DemolitionSession | None:
        if not key:
            return None
        with self._lock:
            return self._sessions.get(key)

    def session_for_worker(self, worker_id: str) -> DemolitionSession | None:
        with self._lock:
            for session in self._sessions.values():
                if worker_id in session.workers:
                    return session
        return None

    def begin(self, worker_id: str, key: str, target: Any, total: float,
              kind: str = "building", metadata: dict | None = None) -> DemolitionSession:
        """Add a worker to a target, preserving any existing progress.

        A worker may work on only one object at a time.  Moving the same
        worker to another object removes that worker from its previous session
        but does not affect everybody else working there.
        """
        with self._lock:
            self._remove_worker_locked(worker_id, except_key=key)
            session = self._sessions.get(key)
            if session is None:
                session = DemolitionSession(
                    key=key,
                    target=target,
                    kind=kind,
                    total=max(0.01, float(total)),
                    metadata=dict(metadata or {}),
                )
                self._sessions[key] = session
            else:
                # Target references can be reconstructed after a network
                # snapshot.  Do not reset progress when replacing one.
                session.target = target if target is not None else session.target
                session.total = max(0.01, float(total or session.total))
                if metadata:
                    session.metadata.update(metadata)

            session.workers[worker_id] = self._time
            if session.reward_worker is None:
                session.reward_worker = worker_id
            return session

    def touch(self, worker_id: str, key: str | None = None) -> bool:
        """Refresh one worker's heartbeat; returns False if no session exists."""
        with self._lock:
            if key:
                session = self._sessions.get(key)
                if session is not None and worker_id in session.workers:
                    session.workers[worker_id] = self._time
                    return True
                return False
            session = self.session_for_worker(worker_id)
            if session is None:
                return False
            session.workers[worker_id] = self._time
            return True

    def stop_worker(self, worker_id: str, key: str | None = None) -> None:
        """Stop one worker only; other workers and their progress survive."""
        with self._lock:
            if key:
                session = self._sessions.get(key)
                if session is not None:
                    session.workers.pop(worker_id, None)
                    if not session.workers:
                        self._sessions.pop(key, None)
                return
            self._remove_worker_locked(worker_id)

    def _remove_worker_locked(self, worker_id: str,
                              except_key: str | None = None) -> None:
        empty = []
        for key, session in self._sessions.items():
            if key == except_key:
                continue
            session.workers.pop(worker_id, None)
            if not session.workers:
                empty.append(key)
        for key in empty:
            self._sessions.pop(key, None)

    def update(self, dt: float,
               is_valid: Callable[[DemolitionSession], bool] | None = None
               ) -> list[DemolitionSession]:
        """Advance sessions and return the sessions completed this tick.

        Every current worker contributes exactly 1x speed.  Therefore two
        workers advance two seconds of manual work during one real second,
        while a departing worker immediately leaves the remaining work at 1x.
        """
        completed: list[DemolitionSession] = []
        dt = max(0.0, float(dt))
        with self._lock:
            # A local worker is touched immediately before this update. Test
            # staleness against the start of the frame so a long render hitch
            # cannot erase that valid worker before it contributes this tick.
            frame_start = self._time
            self._time += dt
            remove_keys = []
            for key, session in list(self._sessions.items()):
                if is_valid is not None and not is_valid(session):
                    remove_keys.append(key)
                    continue

                stale = [
                    worker_id for worker_id, last_seen in session.workers.items()
                    if frame_start - last_seen > self.worker_timeout
                ]
                for worker_id in stale:
                    session.workers.pop(worker_id, None)

                if not session.workers:
                    remove_keys.append(key)
                    continue

                worker_count = len(session.workers)
                session.progress += dt * worker_count
                if session.kind == "colony":
                    # Core demolition is real damage, not a hidden progress
                    # bar. The colony's world-space health bar shows this
                    # falling HP; several workers multiply the damage rate.
                    target = session.target
                    take_damage = getattr(target, "take_damage", None)
                    if callable(take_damage):
                        max_health = max(1.0, float(getattr(
                            target, "max_health", session.total
                        )))
                        take_damage(max_health * dt * worker_count / session.total)
                    destroyed = not getattr(target, "alive", True) or \
                        float(getattr(target, "health", 1.0)) <= 0.0
                else:
                    destroyed = session.progress >= session.total

                if destroyed:
                    session.progress = min(session.total, session.progress)
                    completed.append(session)
                    remove_keys.append(key)

            for key in remove_keys:
                self._sessions.pop(key, None)
        return completed

    def snapshot(self) -> list[dict]:
        """A compact, network-safe representation of active sessions."""
        with self._lock:
            return [
                {
                    'key': session.key,
                    'kind': session.kind,
                    'total': round(session.total, 4),
                    'progress': round(session.progress, 4),
                    'workers': session.worker_count,
                    'reward_worker': session.reward_worker,
                    **session.metadata,
                }
                for session in self._sessions.values()
            ]

    def apply_snapshot(self, snapshots: list[dict],
                       resolver: Callable[[dict], Any] | None = None) -> None:
        """Apply an authoritative server snapshot on a joining client.

        Existing local sessions retain their object reference.  Entries that
        cannot yet resolve a target are ignored; the next sync will retry.
        """
        incoming = {
            item.get('key'): item for item in (snapshots or [])
            if isinstance(item, dict) and item.get('key')
        }
        with self._lock:
            for key in list(self._sessions):
                if key not in incoming:
                    self._sessions.pop(key, None)

            for key, item in incoming.items():
                session = self._sessions.get(key)
                if session is None:
                    target = resolver(item) if resolver else None
                    if target is None:
                        continue
                    metadata = {
                        name: value for name, value in item.items()
                        if name not in {
                            'key', 'kind', 'total', 'progress', 'workers',
                            'reward_worker',
                        }
                    }
                    session = DemolitionSession(
                        key=key,
                        target=target,
                        kind=item.get('kind', 'building'),
                        total=max(0.01, float(item.get('total', 1.0))),
                        metadata=metadata,
                    )
                    self._sessions[key] = session
                session.total = max(0.01, float(item.get('total', session.total)))
                session.progress = max(0.0, min(
                    session.total, float(item.get('progress', session.progress))
                ))
                session.reward_worker = item.get(
                    'reward_worker', session.reward_worker
                )
                # Placeholder worker IDs are enough for client-side progress
                # presentation; only the host advances them.
                count = max(0, int(item.get('workers', 0)))
                session.workers = {
                    f'authoritative-{index}': self._time
                    for index in range(count)
                }

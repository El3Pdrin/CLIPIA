"""Tempo real do bate-papo: fan-out de eventos e presença.

- Cada conexão WebSocket tem uma fila própria e uma task de envio (ordem garantida, sem envio concorrente).
- Com Redis disponível: eventos via pub/sub (várias instâncias da API) e presença em sorted sets.
- Sem Redis (dev/testes): mesmo comportamento em memória, válido para um único processo.
- Presença só existe com conexão ativa + heartbeat; expira após CHAT_PRESENCE_TTL_SECONDS.
"""
import asyncio
import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field

from app.core.config import get_settings

log = logging.getLogger("realtime")
CHANNEL = "clipia:chat:events"


@dataclass(eq=False)
class Connection:
    user_id: str
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    rooms: set[str] = field(default_factory=set)

    def push(self, event: dict) -> None:
        try:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, event)
        except RuntimeError:  # loop encerrado
            pass


class _MemoryPresence:
    def __init__(self):
        self._data: dict[str, dict[str, float]] = {}
        self._lock = threading.Lock()

    def touch(self, key: str, member: str) -> None:
        with self._lock:
            self._data.setdefault(key, {})[member] = time.time()

    def remove(self, key: str, member: str) -> None:
        with self._lock:
            self._data.get(key, {}).pop(member, None)

    def members(self, key: str, ttl: int) -> list[str]:
        cutoff = time.time() - ttl
        with self._lock:
            d = self._data.get(key, {})
            for m in [m for m, ts in d.items() if ts < cutoff]:
                d.pop(m, None)
            return list(d)


class _RedisPresence:
    def __init__(self, client):
        self.r = client

    def touch(self, key, member):
        self.r.zadd(key, {member: time.time()})
        self.r.expire(key, 3600)

    def remove(self, key, member):
        self.r.zrem(key, member)

    def members(self, key, ttl):
        cutoff = time.time() - ttl
        self.r.zremrangebyscore(key, 0, cutoff)
        return [m.decode() if isinstance(m, bytes) else m for m in self.r.zrange(key, 0, -1)]


class Hub:
    def __init__(self):
        self._conns: set[Connection] = set()
        self._lock = threading.Lock()
        self._redis = None
        self._redis_checked = False
        self._listener: threading.Thread | None = None
        self.presence = _MemoryPresence()

    # ------------------------------------------------------------ infraestrutura
    def _client(self):
        if self._redis_checked:
            return self._redis
        self._redis_checked = True
        if get_settings().ENV == "test":
            return None
        try:
            import redis

            r = redis.Redis.from_url(get_settings().REDIS_URL, socket_connect_timeout=0.5, socket_timeout=2)
            r.ping()
            self._redis = r
            self.presence = _RedisPresence(r)
            self._listener = threading.Thread(target=self._listen, name="chat-redis-listener", daemon=True)
            self._listener.start()
            log.info("Tempo real via Redis pub/sub")
        except Exception:
            log.warning("Redis indisponível: tempo real em memória (apenas um processo)")
        return self._redis

    def _listen(self) -> None:
        while True:
            try:
                ps = self._redis.pubsub(ignore_subscribe_messages=True)
                ps.subscribe(CHANNEL)
                for msg in ps.listen():
                    try:
                        self._dispatch(json.loads(msg["data"]))
                    except Exception:
                        log.exception("Evento inválido")
            except Exception:
                log.exception("Listener Redis caiu; reconectando")
                time.sleep(2)

    # ------------------------------------------------------------ conexões
    def register(self, conn: Connection) -> None:
        self._client()
        with self._lock:
            self._conns.add(conn)

    def unregister(self, conn: Connection) -> list[str]:
        with self._lock:
            self._conns.discard(conn)
        left = list(conn.rooms)
        for room in left:
            self.presence.remove(f"room:{room}", f"{conn.user_id}:{conn.id}")
        self.presence.remove("global", f"{conn.user_id}:{conn.id}")
        return left

    def join(self, conn: Connection, room_id: str) -> None:
        conn.rooms.add(room_id)
        self.heartbeat(conn)

    def leave(self, conn: Connection, room_id: str) -> None:
        conn.rooms.discard(room_id)
        self.presence.remove(f"room:{room_id}", f"{conn.user_id}:{conn.id}")

    def heartbeat(self, conn: Connection) -> None:
        member = f"{conn.user_id}:{conn.id}"
        self.presence.touch("global", member)
        for room in conn.rooms:
            self.presence.touch(f"room:{room}", member)

    def online_users(self, room_id: str | None = None) -> set[str]:
        key = f"room:{room_id}" if room_id else "global"
        try:
            return {m.split(":", 1)[0] for m in self.presence.members(key, get_settings().CHAT_PRESENCE_TTL_SECONDS)}
        except Exception:
            log.exception("Presença indisponível")
            return set()

    # ------------------------------------------------------------ eventos
    def publish(self, event: dict) -> None:
        """Seguro para chamar de rotas síncronas (threadpool) ou de código async."""
        r = self._client()
        if r is not None:
            try:
                r.publish(CHANNEL, json.dumps(event, default=str))
                return
            except Exception:
                log.exception("Falha ao publicar no Redis; entregando localmente")
        self._dispatch(json.loads(json.dumps(event, default=str)))

    def _dispatch(self, event: dict) -> None:
        room = event.get("room_id")
        scope = event.get("scope", "room")
        with self._lock:
            targets = list(self._conns)
        for c in targets:
            if scope == "global" or (room and room in c.rooms) or (scope == "user" and event.get("user_id") == c.user_id):
                c.push(event)


hub = Hub()

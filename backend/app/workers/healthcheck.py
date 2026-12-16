"""Health check de container (docker compose): `python -m app.workers.healthcheck beat`.
Sai com 0 só se o heartbeat do processo estiver recente no Redis (processo iniciado ≠ processo saudável)."""
import sys

from app.services import billing_monitor


def main(role: str) -> int:
    key = {"beat": billing_monitor.BEAT_KEY, "billing": billing_monitor.worker_key()}.get(role)
    if key is None:
        print(f"papel desconhecido: {role}")
        return 2
    try:
        age = billing_monitor._age(billing_monitor._redis().get(key), billing_monitor.utcnow())
    except Exception as e:  # noqa: BLE001
        print(f"redis indisponível: {billing_monitor._reason(e)}")
        return 1
    if age is None or age > billing_monitor.HEARTBEAT_TTL:
        print(f"{role}: sem heartbeat recente")
        return 1
    print(f"{role}: ok ({int(age)}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))

"""
Quota на Redis — распределённый учёт суточной/месячной квоты.

Ключ включает идентификатор периода, поэтому новый период = новый ключ
(счётчик автоматически «с нуля»). TTL ставим на длину периода, чтобы старые
ключи убирались сами и Redis не засорялся.

    rl:quota:<key>:<period_id>   ->   INCR ... EXPIRE до конца периода

Атомарность INCR гарантирует Redis; EXPIRE проставляем при создании ключа.

Запуск:
    docker run -p 6379:6379 redis
    python redis_quota.py
"""
import time
import redis

# KEYS[1]            — ключ квоты (включает period_id)
# ARGV[1] limit      — лимит за период
# ARGV[2] amount     — сколько списываем
# ARGV[3] ttl        — TTL ключа (сек), ставится при создании
LUA_QUOTA = """
local used = tonumber(redis.call('GET', KEYS[1]) or '0')
local limit  = tonumber(ARGV[1])
local amount = tonumber(ARGV[2])

if used + amount > limit then
    return {0, used}                      -- квота исчерпана, не списываем
end

local new = redis.call('INCRBY', KEYS[1], amount)
if new == amount then                     -- ключ только что создан
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3]))
end
return {1, new}
"""


class RedisQuota:
    def __init__(self, client: redis.Redis, limit: int, period_seconds: int):
        self.client = client
        self.limit = limit
        self.period = period_seconds
        self._script = client.register_script(LUA_QUOTA)

    def consume(self, key: str, amount: int = 1) -> dict:
        now = time.time()
        pid = int(now // self.period)
        reset_ts = (pid + 1) * self.period
        redis_key = f"rl:quota:{key}:{pid}"
        allowed, used = self._script(
            keys=[redis_key],
            args=[self.limit, amount, int(reset_ts - now) + 1],
        )
        used = int(used)
        return {
            "allowed": bool(allowed),
            "limit": self.limit,
            "used": used,
            "remaining": max(0, self.limit - used),
            "reset_in": round(reset_ts - now, 1),
        }


if __name__ == "__main__":
    client = redis.Redis(host="localhost", port=6379, decode_responses=True)
    limiter = RedisQuota(client, limit=5, period_seconds=2)
    # чистим возможный остаток прошлого периода
    for k in client.scan_iter("rl:quota:project:acme:*"):
        client.delete(k)

    print("Тратим квоту (лимит 5 за период 2с):")
    for i in range(1, 8):
        st = limiter.consume("project:acme")
        flag = "✅" if st["allowed"] else "❌ исчерпана"
        print(f"  запрос {i}: {flag}  остаток {st['remaining']}/{st['limit']}, "
              f"сброс через {st['reset_in']}с")

    print("\nЖдём сброса (2с)...")
    time.sleep(2)
    st = limiter.consume("project:acme")
    print(f"  после сброса: {'✅' if st['allowed'] else '❌'}  остаток {st['remaining']}/{st['limit']}")

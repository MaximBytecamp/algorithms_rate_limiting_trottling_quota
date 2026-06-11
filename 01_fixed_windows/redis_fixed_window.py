"""
Fixed Window на Redis — самый частый «учебный» паттерн rate limiting.

Простейшая идея на чистых командах Redis:
    INCR  rl:fw:<key>:<window_id>     -> новое значение счётчика
    EXPIRE ... window_seconds         -> чтобы ключ сам удалился

Если после INCR значение == 1 (счётчик только создан) — ставим TTL на окно.
Атомарность INCR гарантирует Redis. Для надёжности (чтобы EXPIRE точно
выставился даже при сбое между командами) заворачиваем в маленький Lua-скрипт.

Запуск:
    docker run -p 6379:6379 redis
    python redis_fixed_window.py
"""
import time
import redis

# KEYS[1]            — ключ окна (уже включает window_id)
# ARGV[1] limit      — лимит
# ARGV[2] ttl        — длина окна, сек (для EXPIRE)
LUA_FIXED_WINDOW = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
end
if current > tonumber(ARGV[1]) then
    return {0, current}      -- превышен лимит
end
return {1, current}          -- разрешено
"""


class RedisFixedWindow:
    def __init__(self, client: redis.Redis, limit: int, window_seconds: int):
        self.client = client
        self.limit = limit
        self.window = window_seconds
        self._script = client.register_script(LUA_FIXED_WINDOW)

    def allow(self, key: str) -> tuple[bool, int]:
        window_id = int(time.time() // self.window)
        redis_key = f"rl:fw:{key}:{window_id}"
        allowed, count = self._script(
            keys=[redis_key],
            args=[self.limit, self.window],
        )
        return bool(allowed), int(count)


if __name__ == "__main__":
    client = redis.Redis(host="localhost", port=6379, decode_responses=True)
    limiter = RedisFixedWindow(client, limit=5, window_seconds=3)

    print("7 попыток входа в окне 3 сек (лимит 5):")
    for i in range(1, 8):
        ok, cnt = limiter.allow("ip:1.2.3.4:alice")
        print(f"  попытка {i}: {'✅' if ok else '❌ заблокирована'} (счётчик {cnt})")

    print("\nЖдём смены окна (3 сек)...")
    time.sleep(3)
    ok, cnt = limiter.allow("ip:1.2.3.4:alice")
    print(f"  новая попытка: {'✅ окно сброшено' if ok else '❌'} (счётчик {cnt})")

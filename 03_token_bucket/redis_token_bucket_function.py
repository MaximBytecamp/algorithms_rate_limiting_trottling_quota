"""
Token Bucket на Redis Functions — альтернатива Lua script/register_script.

Логика «долить + проверить + списать» хранится внутри Redis как функция:
    FUNCTION LOAD REPLACE ...
    FCALL token_bucket_allow 1 rl:tbf:<key> capacity refill_rate now cost

По атомарности это тот же сильный вариант, что и Lua script: функция выполняется
в Redis как одна неделимая операция. Отличие в том, что код функции живёт в Redis
и переиспользуется по имени.

Требуется Redis 7+.

Запуск:
    docker run -p 6379:6379 redis:7
    python redis_token_bucket_function.py
"""
import time
import redis


REDIS_FUNCTIONS_TOKEN_BUCKET = """#!lua name=rate_limiters
redis.register_function('token_bucket_allow', function(keys, args)
    local key      = keys[1]
    local capacity = tonumber(args[1])
    local refill   = tonumber(args[2])
    local now      = tonumber(args[3])
    local cost     = tonumber(args[4])

    local state = redis.call('HMGET', key, 'tokens', 'ts')
    local tokens = tonumber(state[1])
    local ts     = tonumber(state[2])

    if tokens == nil then
        tokens = capacity
        ts = now
    end

    local elapsed = math.max(0, now - ts)
    tokens = math.min(capacity, tokens + elapsed * refill)

    local allowed = 0
    if tokens >= cost then
        tokens = tokens - cost
        allowed = 1
    end

    redis.call('HSET', key, 'tokens', tokens, 'ts', now)
    redis.call('EXPIRE', key, math.ceil(capacity / refill) + 1)

    return {allowed, math.floor(tokens)}
end)
"""


class RedisFunctionTokenBucket:
    def __init__(
        self,
        client: redis.Redis,
        capacity: int,
        refill_rate: float,
        *,
        load_function: bool = True,
    ):
        self.client = client
        self.capacity = capacity
        self.refill_rate = refill_rate
        if load_function:
            self.load_function()

    def load_function(self) -> None:
        """Загрузить/обновить библиотеку Redis Functions."""
        self.client.execute_command("FUNCTION", "LOAD", "REPLACE", REDIS_FUNCTIONS_TOKEN_BUCKET)

    def allow(self, key: str, cost: int = 1) -> tuple[bool, int]:
        """Вернуть (разрешён?, остаток токенов) для ключа `key`."""
        allowed, remaining = self.client.execute_command(
            "FCALL",
            "token_bucket_allow",
            1,
            f"rl:tbf:{key}",
            self.capacity,
            self.refill_rate,
            time.time(),
            cost,
        )
        return bool(allowed), int(remaining)


if __name__ == "__main__":
    client = redis.Redis(host="localhost", port=6379, decode_responses=True)
    client.delete("rl:tbf:user42")

    limiter = RedisFunctionTokenBucket(client, capacity=5, refill_rate=2)

    print("Всплеск из 7 запросов через Redis Functions (ёмкость 5):")
    for i in range(1, 8):
        ok, left = limiter.allow("user42")
        print(f"  запрос {i}: {'yes' if ok else 'no'} (осталось {left})")

    print("\nЖдём 2 сек (натечёт ~4 токена)...")
    time.sleep(2)
    for i in range(1, 4):
        ok, left = limiter.allow("user42")
        print(f"  запрос {i}: {'yes' if ok else 'no'} (осталось {left})")

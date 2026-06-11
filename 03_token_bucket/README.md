# 01 · Token Bucket — лимитер публичного API

## Алгоритм

В ведре лежат **токены** (ёмкость = `capacity`). Токены доливаются с постоянной
скоростью `refill_rate` токенов/сек. Каждый запрос забирает 1 токен; токенов нет —
запрос отклоняется (HTTP 429).

```
       refill_rate (2/сек)
            │ долив
            ▼
      ┌───────────┐
      │ 🪙🪙🪙🪙🪙 │  capacity = 5
      └───────────┘
            │ запрос забирает токен
            ▼
        ✅ / ❌
```

**Ключевое свойство — burst.** Пока в ведре накоплены токены, можно сделать
всплеск запросов подряд (до `capacity`). Но в среднем скорость никогда не
превысит `refill_rate`. Это удобно для API: дружелюбно к нормальным клиентам
(пачка запросов проходит), но защищает от долгой высокой нагрузки.

## Прикладной проект

`app.py` — публичное API с лимитом **burst 10 / в среднем 5 req/sec на API-ключ**.
Клиент определяется по заголовку `X-API-Key`, у каждого своё ведро. На превышение
отдаём `429 Too Many Requests` + заголовки `X-RateLimit-*` и `Retry-After`.

## Файлы

- [token_bucket.py](token_bucket.py) — чистый алгоритм + консольное демо;
- [app.py](app.py) — Flask API с декоратором `@rate_limit`;
- [redis_token_bucket.py](redis_token_bucket.py) — распределённая версия (Lua, атомарно).
- [redis_token_bucket_function.py](redis_token_bucket_function.py) — тот же Redis-вариант через Redis Functions (`FUNCTION LOAD` + `FCALL`).

## Проверить

```bash
python token_bucket.py        # увидеть burst + долив в консоли
python app.py                 # поднять API
# 15 запросов подряд: первые ~10 → 200, дальше → 429
for i in $(seq 1 15); do
  curl -s -H "X-API-Key: demo" -o /dev/null -w "%{http_code} " http://127.0.0.1:5000/api/data
done; echo
```

## Плюсы и минусы

| ✅ Плюсы | ❌ Минусы |
|---------|----------|
| Допускает всплески | Параметры (capacity/rate) надо подбирать |
| O(1) памяти на ключ | Не гарантирует ровный выходной поток |
| Просто реализуется | |

**Где встречается:** AWS API Gateway, Stripe API, NGINX `limit_req` (burst), Guava `RateLimiter`.

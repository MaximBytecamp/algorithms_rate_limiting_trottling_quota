"""
Прикладной проект: API Gateway с точным лимитом на пользователя.

Сценарий: шлюз перед микросервисами. Нужен СТРОГИЙ лимит «100 запросов за 60
секунд на пользователя» без всплесков на границе (биллинг по факту, SLA,
защита backend). Здесь важна точность — берём Sliding Window.

Шлюз проксирует запрос на upstream только если лимит не превышен, и всегда
возвращает информативные заголовки X-RateLimit-*.

Запуск:
    pip install fastapi "uvicorn[standard]"
    python app.py
    # быстро выстреливаем больше лимита и видим переход 200 -> 429:
    for i in $(seq 1 12); do curl -s -H "X-User: bob" \
        -o /dev/null -w "%{http_code} " http://127.0.0.1:5003/gateway/profile; done; echo
"""
import uvicorn
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse, RedirectResponse

from sliding_window_log import SlidingWindowLog

app = FastAPI(
    title="Sliding Window Gateway Demo",
    description="API Gateway demo with a strict Sliding Window Log rate limit.",
    version="1.0.0",
)

LIMIT = 10           # для демо маленький лимит
WINDOW = 60          # секунд
limiter = SlidingWindowLog(limit=LIMIT, window_seconds=WINDOW)


def _upstream(path: str) -> dict:
    """Имитация вызова downstream-микросервиса."""
    return {"service": "profile-service", "path": path, "data": {"name": "Bob"}}


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse(url="/docs")


@app.get(
    "/gateway/{path:path}",
    summary="Gateway request with rate limiting",
    responses={
        200: {"description": "Request proxied to upstream"},
        429: {"description": "Rate limit exceeded"},
    },
)
def gateway(path: str, x_user: str = Header(default="anonymous", alias="X-User")):
    allowed = limiter.allow(x_user)
    used = limiter.count(x_user)
    remaining = max(0, LIMIT - used)

    headers = {
        "X-RateLimit-Limit": str(LIMIT),
        "X-RateLimit-Remaining": str(remaining),
        "X-RateLimit-Window": f"{WINDOW}s",
    }

    if not allowed:
        headers["Retry-After"] = str(WINDOW)
        return JSONResponse(
            status_code=429,
            content={"error": "Rate limit exceeded", "limit": LIMIT, "window": f"{WINDOW}s"},
            headers=headers,
        )

    return JSONResponse(content=_upstream(path), headers=headers)


if __name__ == "__main__":
    print("→ GET http://127.0.0.1:5003/gateway/<path>  (заголовок X-User)")
    print("  Swagger UI: http://127.0.0.1:5003/docs")
    print(f"  лимит: {LIMIT} запросов / {WINDOW} сек, скользящее окно")
    uvicorn.run(app, host="127.0.0.1", port=5003)

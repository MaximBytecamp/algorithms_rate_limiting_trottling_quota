"""
Прикладной проект: защита логина от перебора паролей (брутфорса).

Сценарий: классика безопасности — не даём подбирать пароль. Разрешаем не более
5 НЕУДАЧНЫХ попыток входа с одного IP+логина за окно в 60 секунд. Превышение →
HTTP 429 и просьба подождать. Удачный вход счётчик не трогает (считаем только
провалы — типичная практика).

Fixed Window здесь отлично подходит: попытки логина редки, нужна простота и
понятное пользователю «подождите N секунд», а небольшой всплеск на границе окна
для безопасности не критичен.

Запуск:
    pip install -r requirements.txt
    python app.py
    # Swagger UI:
    # http://127.0.0.1:5002/docs
    # 7 попыток с неверным паролем — после 5-й пойдёт 429:
    for i in $(seq 1 7); do curl -s -X POST http://127.0.0.1:5002/login \
        -d "user=alice&password=wrong" -w " <- %{http_code}\n"; done
"""
import time

import uvicorn
from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from fixed_window import FixedWindowCounter

app = FastAPI(
    title="Fixed Window Login Demo",
    description="Демо защиты логина от брутфорса через Fixed Window Counter.",
    version="1.0.0",
)

MAX_FAILS = 5          # попыток
WINDOW = 60            # секунд
limiter = FixedWindowCounter(limit=MAX_FAILS, window_seconds=WINDOW)

USERS = {"alice": "secret123"}


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse(url="/docs")


@app.post(
    "/login",
    summary="Попытка входа",
    responses={
        200: {"description": "Вход выполнен"},
        401: {"description": "Неверный логин или пароль"},
        429: {"description": "Слишком много попыток"},
    },
)
def login(
    request: Request,
    user: str = Form(default=""),
    password: str = Form(default=""),
):
    client_ip = request.client.host if request.client else "unknown"
    # Ключ лимита — связка IP + логин.
    key = f"{client_ip}:{user}"

    # Успешный вход не расходует лимит неудачных попыток.
    if USERS.get(user) == password:
        return {"status": "Вход выполнен"}

    if not limiter.allow(key):
        retry = WINDOW - int(time.time()) % WINDOW
        return JSONResponse(
            status_code=429,
            content={"error": f"Слишком много попыток. Повторите через {retry} с."},
            headers={"Retry-After": str(retry)},
        )

    return JSONResponse(
        status_code=401,
        content={"error": "Неверный логин или пароль"},
    )


if __name__ == "__main__":
    print("→ POST http://127.0.0.1:5002/login  (form: user=, password=)")
    print("  Swagger UI: http://127.0.0.1:5002/docs")
    print("  верный пароль: alice / secret123")
    uvicorn.run(app, host="127.0.0.1", port=5002)

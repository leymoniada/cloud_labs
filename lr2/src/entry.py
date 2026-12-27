# API прокату велосипедів (Python Worker), ЛР2: доступ «власник + модератор», дані в D1 (прив'язка self.env.DB).
import json
import re
from urllib.parse import urlparse, parse_qs

from workers import Response, WorkerEntrypoint   # вбудований модуль Python Workers

from auth import user_from_request   # uid з ID token або відповідь 401

PAGE_SIZE = 20   # «На сторінці» з таблиці варіантів (В02)

# Поля тіла POST і їхні типи; owner_uid сервер бере з токена.
BIKE = {"code": "string", "kind": "string", "frame_cm": "number",
        "hourly_rate": "number", "in_service": "boolean", "last_service": "string"}
RENTAL = {"started_at": "string", "minutes": "number", "amount": "number"}
# Перевірка значення для кожного типу; bool є підкласом int, тому true числом не вважається.
CHECKS = {
    "string": lambda value: isinstance(value, str),
    "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
    "boolean": lambda value: isinstance(value, bool),
}


# Відповідь JSON з кодом стану й заголовками; ensure_ascii=False лишає кирилицю як є.
def reply(data, status=200, headers=None):
    # Жодну відповідь API не зберігає кеш: вона залежить від токена, тобто від того, хто питає.
    cache = {"cache-control": "no-store"}
    return Response(json.dumps(data, ensure_ascii=False), status=status,
                    headers={"content-type": "application/json", **cache, **(headers or {})})


# Перше поле тіла, якого немає чи яке не того типу; None, якщо всі поля правильні.
def bad_fields(body, fields):
    for name, kind in fields.items():
        if not isinstance(body, dict) or not CHECKS[kind](body.get(name)):
            return f"поле {name}: {kind}"
    return None


# Рядки результату D1 (об'єкти JavaScript) як список словників Python.
def rows(result):
    return result.results.to_py()


# Cloudflare викликає метод fetch на кожен HTTP-запит; self.env містить прив'язку DB і змінну FIREBASE_API_KEY.
class Default(WorkerEntrypoint):
    # Запит SQL зі значеннями замість знаків ? по порядку.
    async def query(self, sql, *args):
        return await self.env.DB.prepare(sql).bind(*args).all()

    # Запит 1: доступні (не на обслуговуванні) велосипеди заданого типу, від найдешевшого.
    async def list_bikes(self, p, uid, moderator):
        kind = p.get("kind")                              # параметр адреси або None
        if not kind:
            return reply({"error": "потрібен kind"}, 400)
        try:
            limit = int(p.get("limit", PAGE_SIZE))        # без параметра розмір сторінки з таблиці
            offset = int(p.get("offset", 0))
        except ValueError:                                # limit чи offset не ціле число
            return reply({"error": "limit 1…100, offset від 0"}, 400)
        if not (1 <= limit <= 100 and offset >= 0):
            return reply({"error": "limit 1…100, offset від 0"}, 400)
        # Другий ключ порядку id: велосипеди з однаковою ціною не повторюються й не губляться між сторінками.
        # Лише свої велосипеди; модератор (другий ? умови в дужках = True) бачить усі.
        r = await self.query(
            """SELECT * FROM bikes WHERE in_service = 0 AND kind = ? AND (owner_uid = ? OR ?)
               ORDER BY hourly_rate ASC, id ASC LIMIT ? OFFSET ?""",
            kind, uid, moderator, limit, offset)
        items = rows(r)
        # Повна сторінка означає, що далі можуть бути ще записи.
        next_offset = offset + limit if len(items) == limit else None
        return reply({"items": items, "next_offset": next_offset}, 200,
                     {"x-read-count": str(r.meta.rows_read)})

    # Запит 2: сума оренд велосипеда за місяць і їх кількість.
    async def stats(self, p, uid, moderator):
        bike = p.get("bike_id")
        month = p.get("month", "")
        if not bike or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
            return reply({"error": "потрібні bike_id і month РРРР-ММ"}, 400)
        denied = await self.deny(bike, uid, moderator)    # статистика чужого велосипеда: 403
        if denied:
            return denied
        # Межі місяця: від "2026-03" включно до date('2026-03-01', '+1 month') = "2026-04-01" невключно;
        # рядки дат порівнюються посимвольно. COALESCE дає 0 замість NULL, коли оренд за місяць немає.
        r = await self.query(
            """SELECT COUNT(*) AS rentals, ROUND(COALESCE(SUM(amount), 0), 2) AS amount
               FROM rentals WHERE bike_id = ? AND started_at >= ? AND started_at < date(? || '-01', '+1 month')""",
            bike, month, month)
        return reply(rows(r)[0])

    # Один велосипед або None, якщо такого id немає.
    async def get_bike(self, bike_id):
        found = rows(await self.query("SELECT * FROM bikes WHERE id = ?", bike_id))
        return found[0] if found else None

    # Модератор: uid є в таблиці roles з роллю moderator.
    async def is_moderator(self, uid):
        found = rows(await self.query("SELECT role FROM roles WHERE uid = ?", uid))
        return bool(found) and found[0]["role"] == "moderator"

    # Доступ до велосипеда: власник або модератор.
    @staticmethod
    def allowed(bike, uid, moderator):
        return bike.get("owner_uid") == uid or moderator

    # Відмова для велосипеда: 404, якщо його немає; 403, якщо він чужий; None, якщо доступ є.
    async def deny(self, bike_id, uid, moderator):
        bike = await self.get_bike(bike_id)
        if not bike:
            return reply({"error": "велосипеда немає"}, 404)
        return None if self.allowed(bike, uid, moderator) else reply({"error": "чужий велосипед"}, 403)

    # Запит 3: оренди велосипеда, довші за min_minutes хвилин (без параметра всі), від найновішої.
    async def list_rentals(self, bike_id, p):
        try:
            min_minutes = int(p.get("min_minutes", 0))    # без параметра умова minutes > 0 пропускає всі оренди
        except ValueError:                                # min_minutes не ціле число
            return reply({"error": "min_minutes: ціле число"}, 400)
        r = await self.query(
            "SELECT * FROM rentals WHERE bike_id = ? AND minutes > ? ORDER BY started_at DESC",
            bike_id, min_minutes)
        return reply({"items": rows(r)})

    # RETURNING * повертає створений рядок разом з id, який призначила база даних.
    async def create_bike(self, b, uid):
        # owner_uid лише з токена; інший owner_uid у тілі: спроба створити запис від імені іншого користувача.
        if b.get("owner_uid", uid) != uid:
            return reply({"error": "owner_uid не ваш"}, 403)
        r = await self.query(
            """INSERT INTO bikes (code, kind, frame_cm, hourly_rate, in_service, last_service, owner_uid)
               VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *""",
            b["code"], b["kind"], b["frame_cm"], b["hourly_rate"], b["in_service"], b["last_service"], uid)
        return reply(rows(r)[0], 201)

    # Зміна велосипеда: лише поля з BIKE у правильних типах; owner_uid не змінюється ніколи.
    async def update_bike(self, bike_id, body, uid, moderator):
        denied = await self.deny(bike_id, uid, moderator)
        if denied:
            return denied
        if not isinstance(body, dict):
            return reply({"error": "тіло не JSON-об'єкт"}, 400)
        fields = {name: body[name] for name in BIKE if name in body}
        if not fields:
            return reply({"error": "немає полів для зміни"}, 400)
        bad = bad_fields(fields, {name: BIKE[name] for name in fields})
        if bad:
            return reply({"error": bad}, 400)
        # Назви стовпців лише з BIKE, значення передаються знаками ?.
        sets = ", ".join(f"{name} = ?" for name in fields)
        r = await self.query(f"UPDATE bikes SET {sets} WHERE id = ? RETURNING *", *fields.values(), bike_id)
        return reply(rows(r)[0])

    async def create_rental(self, bike_id, b):
        r = await self.query(
            "INSERT INTO rentals (bike_id, started_at, minutes, amount) VALUES (?, ?, ?, ?) RETURNING *",
            bike_id, b["started_at"], b["minutes"], b["amount"])
        return reply(rows(r)[0], 201)

    # Непередбачена помилка дає 500 через reply, тож і в цієї відповіді є no-store.
    async def fetch(self, request):
        try:
            return await self.route(request)
        except Exception as error:
            print(f"помилка: {error!r}")                      # текст помилки видно у вікні wrangler dev, а не клієнтові
            return reply({"error": "помилка сервера"}, 500)

    # GET /login сюди не доходить: public/login.html віддає Cloudflare (assets у wrangler.jsonc).
    async def route(self, request):
        url = urlparse(request.url)
        # "/api/bikes/5/rentals" → "api", "bikes", "5", "rentals"; відсутні частини стають None.
        segments = url.path.split("/")[1:] + [None, None, None]
        api, resource, bike_id, sub = segments[:4]
        p = {name: values[0] for name, values in parse_qs(url.query).items()}   # параметри після ? як словник
        if api != "api":
            return reply({"error": "немає такого маршруту"}, 404)

        # Автентифікація: кожен маршрут API лише з дійсним ID token; uid береться з токена.
        uid, denied = await user_from_request(request, self.env)
        if denied:
            return denied
        moderator = await self.is_moderator(uid)
        if resource != "bikes":                               # невідомий ресурс: 404 лише після перевірки токена
            return reply({"error": "немає такого маршруту"}, 404)

        if request.method == "GET":
            if not bike_id:                                   # /api/bikes
                return await self.list_bikes(p, uid, moderator)
            if bike_id == "stats":                            # /api/bikes/stats
                return await self.stats(p, uid, moderator)
            bike = await self.get_bike(bike_id)
            if not bike:
                return reply({"error": "велосипеда немає"}, 404)
            if not self.allowed(bike, uid, moderator):        # авторизація: чужий велосипед
                return reply({"error": "чужий велосипед"}, 403)
            if not sub:                                       # /api/bikes/5
                return reply(bike)
            if sub == "rentals":                              # /api/bikes/5/rentals
                return await self.list_rentals(bike_id, p)
            return reply({"error": "немає такого маршруту"}, 404)

        if request.method == "POST":
            try:
                body = json.loads(await request.text())
            except ValueError:                                # тіло не JSON → None → 400 нижче
                body = None
            if not bike_id:                                   # POST /api/bikes
                bad = bad_fields(body, BIKE)
                return reply({"error": bad}, 400) if bad else await self.create_bike(body, uid)
            if sub == "rentals":                              # POST /api/bikes/5/rentals
                denied = await self.deny(bike_id, uid, moderator)   # оренду додає власник велосипеда або модератор
                if denied:
                    return denied
                bad = bad_fields(body, RENTAL)
                return reply({"error": bad}, 400) if bad else await self.create_rental(bike_id, body)
        if bike_id and not sub and request.method == "PATCH":   # PATCH /api/bikes/5
            try:
                body = json.loads(await request.text())
            except ValueError:
                body = None
            return await self.update_bike(bike_id, body, uid, moderator)
        return reply({"error": "метод не підтримується"}, 405)

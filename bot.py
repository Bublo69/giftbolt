import os, json, hmac, hashlib, random, sqlite3, asyncio
from urllib.parse import parse_qsl
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import LabeledPrice, PreCheckoutQuery, Message

TOKEN = os.environ["BOT_TOKEN"]
ADMIN = int(os.environ["ADMIN_ID"])          # твой числовой Telegram ID
LINK = os.environ.get("APP_LINK", "")        # например https://t.me/giftbolt_play_bot/play
SUPPORT = os.environ.get("SUPPORT", "@admin")
CASES = json.load(open("cases.json", encoding="utf-8"))
TOPUPS = [50, 100, 500, 1000]

db = sqlite3.connect("gb.db", check_same_thread=False)
db.execute("create table if not exists u(id integer primary key,bal int,inv text,opened int,best int,refs int)")
db.commit()
bot = Bot(TOKEN)
dp = Dispatcher()


def load(uid):
    r = db.execute("select bal,inv,opened,best,refs from u where id=?", (uid,)).fetchone()
    if not r:
        return None
    return {"bal": r[0], "inv": json.loads(r[1]), "opened": r[2], "best": r[3], "refs": r[4]}


def save(uid, s):
    db.execute("update u set bal=?,inv=?,opened=?,best=?,refs=? where id=?",
               (s["bal"], json.dumps(s["inv"], ensure_ascii=False), s["opened"], s["best"], s["refs"], uid))
    db.commit()


def ensure(uid, ref=0):
    s = load(uid)
    if s:
        return s
    db.execute("insert into u values(?,?,?,?,?,?)", (uid, 0, "[]", 0, 0, 0))
    db.commit()
    if ref and ref != uid:
        r = load(ref)
        if r:
            r["bal"] += 5
            r["refs"] += 1
            save(ref, r)
    return load(uid)


def add(uid, n):
    s = ensure(uid)
    s["bal"] += n
    save(uid, s)
    return s["bal"]


def check(init):
    d = dict(parse_qsl(init))
    h = d.pop("hash", "")
    s = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
    key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(key, s.encode(), hashlib.sha256).hexdigest(), h):
        raise web.HTTPForbidden()
    return json.loads(d["user"]), d.get("start_param", "")


async def api(req):
    b = await req.json()
    user, sp = check(b.get("initData", ""))
    uid = user["id"]
    ref = int(sp[1:]) if sp[:1] == "r" and sp[1:].isdigit() else 0
    s = ensure(uid, ref)
    op = req.match_info["op"]
    out = {}
    if op == "open":
        c = CASES[int(b["case"])]
        if s["bal"] < c["p"]:
            return web.json_response({"err": "Не хватает звёзд"})
        s["bal"] -= c["p"]
        w = random.choices(c["i"], weights=[i[4] for i in c["i"]])[0][:4]
        s["inv"].append(w)
        s["opened"] += 1
        s["best"] = max(s["best"], w[3])
        save(uid, s)
        out["win"] = w
    elif op == "sell":
        i = int(b["i"])
        if 0 <= i < len(s["inv"]):
            s["bal"] += s["inv"].pop(i)[3]
            save(uid, s)
    elif op == "topup":
        n = int(b["amount"])
        if n not in TOPUPS:
            return web.json_response({"err": "Неверная сумма"})
        out["link"] = await bot.create_invoice_link(
            title="Пополнение GiftBolt", description=f"{n} ⭐ для игры",
            payload=f"top{uid}", currency="XTR", prices=[LabeledPrice(label="Stars", amount=n)])
    elif op == "admin":
        if uid != ADMIN:
            raise web.HTTPForbidden()
        t = int(b["target"])
        if not load(t):
            return web.json_response({"err": "Игрок с таким ID не найден"})
        out["target_bal"] = add(t, int(b["amount"]))
        s = load(uid)
    s = load(uid)
    return web.json_response({"id": uid, "admin": uid == ADMIN, "ref": f"{LINK}?startapp=r{uid}", **s, **out})


@web.middleware
async def cors(req, handler):
    r = web.Response() if req.method == "OPTIONS" else await handler(req)
    r.headers.update({"Access-Control-Allow-Origin": "*",
                      "Access-Control-Allow-Headers": "*",
                      "Access-Control-Allow-Methods": "POST,GET,OPTIONS"})
    return r


@dp.pre_checkout_query()
async def pre(q: PreCheckoutQuery):
    await q.answer(ok=True)


@dp.message(F.successful_payment)
async def paid(m: Message):
    n = m.successful_payment.total_amount
    add(m.from_user.id, n)
    await m.answer(f"✅ Зачислено {n} ⭐")


@dp.message(Command("paysupport"))
async def paysupport(m: Message):
    await m.answer(f"По вопросам оплаты пиши {SUPPORT}")


@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("Жми «Играть» ⚡")


async def main():
    app = web.Application(middlewares=[cors])
    app.add_routes([web.post("/api/{op}", api), web.get("/", lambda r: web.Response(text="ok"))])
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()
    await dp.start_polling(bot)


asyncio.run(main())

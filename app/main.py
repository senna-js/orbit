from starlette.responses import JSONResponse
import asyncio, logging, json, time
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from pathlib import Path
from starlette.applications import Starlette
from starlette.routing import Route, WebSocketRoute, Mount
from starlette.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketDisconnect
from .core import (
    Context,
    transaction,
    resolve,
    setup,
    fail,
    MAX,
    SESSION,
    SECURE,
    ORIGIN,
    HTTPException,
    Response,
    now,
    connect,
)
from .account import session, profile, overview, agents, system, PUBLIC
from .wallet import wallet
from .partial import apply_range
from .public_api import health, auth_config, validate_challenge
from .chat import chat
from .work import work, tick

log = logging.getLogger("deck")
catalog = json.loads(Path(__file__).with_name("routes.json").read_text())
handlers = {
    "Isi saldo": wallet,
    "Toko": wallet,
    "Akun dan sesi": session,
    "Dek dan pencarian": overview,
    "Profil dan lencana": profile,
    "Undangan dan agent": agents,
    "Ruangan": chat,
    "Pesan dan media": chat,
    "Panggilan dan waktu nyata": chat,
    "Polling dan duel": chat,
    "Pengelolaan sistem": system,
}
shortcuts = {
    "rooms/{roomId}/messages/{messageId}": "M",
    "rooms/{roomId}": "R",
    "projects/{projectId}": "J",
    "tasks/{taskId}": "T",
}


def parse(row):
    path = row["rute"][5:]
    short = path
    for pattern, value in shortcuts.items():
        short = short.replace(pattern, value)
    return path, row["metode"] + " " + short


def dispatch(row, params, q, token, raw, mime, online):
    path, a = parse(row)
    with transaction() as db:
        uid = None if a in PUBLIC else resolve(db, token)
        if not uid and a not in PUBLIC:
            fail("belum_masuk" if a == "GET bootstrap" and not token else "sesi_tidak_valid", 401)
        c = Context(db, uid or 0)
        c.action = a
        c.path = path
        c.params = params
        c.q = q
        c.token = token
        c.online = online
        c.raw = raw
        c.mime = mime
        c.b = {}
        if raw and a not in ("POST R/media", "POST me/avatar", "POST R/logo"):
            if len(raw) > 1048576:
                fail("json_terlalu_besar", 413)
            if mime != "application/json":
                fail("gunakan_json", 415)
            c.b = json.loads(raw)
            if not isinstance(c.b, dict):
                fail("objek_json_diperlukan")
        if (
            a.startswith("POST mentions")
            or a == "GET mentions"
            or a == "GET leaderboard"
        ):
            fn = overview
        elif a in ("GET control-center", "GET paket/overview", "GET results-feed"):
            fn = work
        elif a in PUBLIC:
            fn = session
        elif path == "invites/slots/buy" or path.startswith("admin/binance-pay"):
            fn = wallet
        else:
            fn = handlers.get(row["fitur"], work)
        if uid and now() - c.me["last_active_at"] > 60000:
            c.save(c.me, last_active_at=now())
        data = fn(c)
        response = data if isinstance(data, Response) else JSONResponse(data)
        if a == "POST R/messages" and c.events:
            response.status_code = 201
        if c.cookie is not None:
            response.set_cookie(
                SESSION,
                c.cookie,
                max_age=2592000 if c.cookie else 0,
                httponly=True,
                samesite="lax",
                secure=SECURE,
            )
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response, c.events


send_row = next(r for r in catalog if parse(r)[1] == "POST R/messages")
clients = {}
rates = defaultdict(deque)


def throttle(key, limit):
    ts = time.monotonic()
    events = rates[key]
    while events and ts - events[0] >= 60:
        events.popleft()
    if len(events) >= limit:
        fail("terlalu_banyak_permintaan", 429)
    events.append(ts)


def online():
    return {uid for uid, _, _, _ in clients.values()}


def valid(uid, rid, token):
    db = connect()
    try:
        if resolve(db, token) != uid:
            return False
        if rid:
            try:
                Context(db, uid).room(rid)
            except HTTPException:
                return False
        return True
    finally:
        db.close()


async def publish(events):
    for users, room, data in events:
        for ws, (uid, rid, token, out) in list(clients.items()):
            if uid not in users or (room and rid and room != rid):
                continue
            if not await run_in_threadpool(valid, uid, room or rid, token):
                continue
            if not out.full():
                out.put_nowait(data)


async def presence(rid):
    if not rid:
        return
    ids = {u for u, r, _, _ in clients.values() if r == rid}
    await publish([(ids, rid, dict(t="presence", online=sorted(ids)))])


async def websocket(ws):
    if ws.headers.get("origin") not in (None, ORIGIN):
        return await ws.close(code=1008)
    token = auth(ws)
    try:
        rid = int(ws.path_params["roomId"]) if "roomId" in ws.path_params else None
        if rid is not None and not 1 <= rid < 2**53:
            return await ws.close(code=1008)
    except ValueError:
        return await ws.close(code=1008)
    await ws.accept()

    async def writer():
        while True:
            await ws.send_json(await out.get())

    job = None
    try:
        if not token and not rid:
            msg = await asyncio.wait_for(ws.receive_json(), 8)
            if msg.get("t") == "auth":
                token = msg.get("token") or ""

        def lookup():
            db = connect()
            try:
                user_id = resolve(db, token)
                name = Context(db, user_id).me["display_name"] if user_id else None
                return user_id, name
            finally:
                db.close()

        uid, display_name = await run_in_threadpool(lookup)
        if not uid or not await run_in_threadpool(valid, uid, rid, token):
            return await ws.close(code=1008)
        out = asyncio.Queue(100)
        clients[ws] = (uid, rid, token, out)
        await ws.send_json(dict(t="hello", uid=uid))
        job = asyncio.create_task(writer())
        await presence(rid)
        while True:
            text = await asyncio.wait_for(ws.receive_text(), 100)
            if len(text) > 8192 or not await run_in_threadpool(valid, uid, rid, token):
                break
            if text == "ping":
                await ws.send_text("pong")
                continue
            d = json.loads(text)
            if rid and d.get("t") == "msg":
                throttle(("messages", uid), 90)
                try:
                    _, events = await run_in_threadpool(
                        dispatch,
                        send_row,
                        dict(roomId=rid),
                        {},
                        token,
                        json.dumps(d).encode(),
                        "application/json",
                        online(),
                    )
                    await publish(events)
                except HTTPException as exc:
                    await ws.send_json(dict(t="error", error=exc.detail))
            if rid and d.get("t") == "typing":
                throttle(("typing", uid), 120)
                await publish(
                    [
                        (
                            {u for u, r, _, _ in clients.values() if r == rid},
                            rid,
                            dict(t="typing", uid=uid, room_id=rid, name=display_name),
                        )
                    ]
                )
        await ws.close(code=1008)
    except (WebSocketDisconnect, RuntimeError):
        pass
    except (TimeoutError, ValueError, AttributeError, KeyError, HTTPException):
        await ws.close(code=1008)
    finally:
        clients.pop(ws, None)
        if job:
            job.cancel()
        await presence(rid)


def auth(req):
    header = req.headers.get("authorization", "")
    return header[7:] if header.startswith("Bearer ") else req.cookies.get(SESSION, "")


def endpoint(row):
    async def handler(req):
        _, a = parse(row)
        try:
            if (
                req.headers.get("origin") not in (None, ORIGIN)
                or req.headers.get("sec-fetch-site") == "cross-site"
            ):
                fail("asal_ditolak", 403)
            if (
                req.method not in ("GET", "HEAD")
                and req.cookies.get(SESSION)
                and req.headers.get("origin") != ORIGIN
                and not req.headers.get("authorization", "").startswith("Bearer ")
            ):
                fail("origin_diperlukan", 403)
            if a in ("GET health", "GET auth/config"):
                data = health() if a == "GET health" else auth_config()
                return JSONResponse(data, headers={"Cache-Control": "no-store"})
            if a == "GET bootstrap" and not auth(req):
                fail("belum_masuk", 401)
            ip = req.client.host if req.client else "-"
            if a == "POST M/transcribe":
                throttle(("transcription", ip), 30)
            if a in PUBLIC and req.method == "POST":
                throttle(("login", ip), 20)
            if req.method == "POST":
                throttle(("write", ip), 300)
            body = bytearray()
            async for part in req.stream():
                if len(body) + len(part) > MAX:
                    fail("berkas_terlalu_besar", 413)
                body.extend(part)
            mime = req.headers.get("content-type", "").lower().split(";")[0]
            if a in ("POST login", "POST register"):
                await validate_challenge(body, mime)
            resp, events = await run_in_threadpool(
                dispatch,
                row,
                req.path_params,
                req.query_params,
                auth(req),
                bytes(body),
                mime,
                online(),
            )
            if a == "GET media" and req.method == "GET":
                apply_range(resp, None if "if-range" in req.headers else req.headers.get("range"))
            await publish(events)
            return resp
        except HTTPException as ex:
            return JSONResponse(dict(error=ex.detail), status_code=ex.status_code)
        except (
            KeyError,
            ValueError,
            AttributeError,
            TypeError,
            OverflowError,
            RecursionError,
        ):
            return JSONResponse(dict(error="input_tidak_valid"), status_code=400)

    return handler


async def scheduler():
    while True:
        await asyncio.sleep(30)
        try:
            await publish(await run_in_threadpool(tick))
            for k in list(rates):
                if not rates[k] or time.monotonic() - rates[k][-1] > 60:
                    rates.pop(k, None)
        except Exception:
            log.exception("Jadwal gagal")


@asynccontextmanager
async def lifespan(app):
    setup()
    job = asyncio.create_task(scheduler())
    try:
        yield
    finally:
        job.cancel()


routes = []
for row in sorted(catalog, key=lambda r: (r["rute"] == "/api/avatar/{userId}", r["rute"].count("{"))):
    path = row["rute"]
    if row["metode"] == "WSS":
        routes.append(WebSocketRoute(path, websocket))
    else:
        routes.append(Route(path, endpoint(row), methods=[row["metode"]]))


async def docs(req):
    return JSONResponse(catalog)


routes.append(Route("/api/catalog", docs))
routes.append(
    Mount(
        "/",
        StaticFiles(
            directory=Path(__file__).resolve().parent.parent / "public", html=True
        ),
    )
)
app = Starlette(routes=routes, lifespan=lifespan)

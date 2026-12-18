import os, tempfile, unittest

os.environ.pop("WHISPER_MODEL_PATH", None)
os.environ["DATABASE_URL"] = os.environ.get("DECK_TEST_DATABASE_URL", "")
tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DATA_DIR=tmp.name, TURNSTILE_SITE_KEY="", TURNSTILE_SECRET_KEY="",
    ALLOW_REGISTER="1", SKILLS_GITHUB="0", SKILLS_JSON="[]",
    PUBLIC_ORIGIN="http://testserver",
    PAYMENT_METHODS="manual",
    BRIDGE_TOKEN="",
    BRIDGE_URL="",
)
from starlette.testclient import TestClient
from app.main import app, catalog, Context, transaction


class TestAPI(unittest.TestCase):
    def test_flow(self):
        with TestClient(app) as client:
            from unittest.mock import patch
            import base64

            coverage = set()

            def call(route, token="", body=None, status=200, raw=None):
                method, path = route.split(" ", 1)
                client.cookies.clear()
                headers = {"Authorization": "Bearer " + token} if token else {}
                if raw:
                    headers["content-type"] = "image/png"
                response = client.request(
                    method,
                    "/api/" + path,
                    headers=headers,
                    **(
                        {"content": raw}
                        if raw
                        else {"json": body}
                        if body is not None
                        else {}
                    ),
                )
                self.assertEqual(
                    response.status_code, status, (route, response.text[:250])
                )
                if status in (200, 201):
                    pat = next(
                        r
                        for r in app.routes
                        if getattr(r, "methods", None)
                        and method in r.methods
                        and r.path_regex.fullmatch("/api/" + path.split("?")[0])
                    )
                    coverage.add((method, pat.path))
                    if os.environ.get("EXPORT_SAMPLES"):
                        import json

                        data = {
                            k: v
                            for k, v in (body or {}).items()
                            if k not in {"proof", "is_admin"}
                        }
                        for k in (
                            "password",
                            "token",
                            "code",
                            "media_key",
                            "invite_code",
                        ):
                            if k in data:
                                data[k] = "REPLACE_" + k.upper()
                        with open(os.environ["EXPORT_SAMPLES"], "a") as file:
                            print(
                                json.dumps([method + " " + pat.path, data, bool(raw)]),
                                file=file,
                            )
                return (
                    response.json()
                    if "json" in response.headers.get("content-type", "")
                    else response.content
                )

            def get(path, t=""):
                return call("GET " + path, t)

            def post(path, t="", **b):
                return call("POST " + path, t, b, 201 if path.endswith("/messages") else 200)

            pw = "contoh-kata-sandi-456"
            self.assertTrue(get("health")["ok"])
            get("auth/config")
            with transaction() as db:
                Context(db).create_user(dict(username="boss", password=pw), admin=True)
            root = post("login", username="boss", password=pw)["token"]

            def register(name):
                u = post("register", username=name, password=pw)
                return u["token"], u["user"]["id"]

            a, i = register("alice")
            b, j = register("bob")
            z, k = register("charlie")
            call("GET wallet", status=401)
            for path in [
                "bootstrap",
                "agents",
                "presence",
                "stats",
                "stats/deck",
                "results-feed",
                "paket/overview",
                "control-center",
                "skills",
                "badges",
                "leaderboard",
                "rooms",
                "call/ice-servers",
                "shop",
                "wallet",
                "system",
                "board",
                "tasks",
                "ideas",
                "schedules",
                "connector-requests",
                "memory",
                "reports/summary",
                "reports/download",
                "invites",
                "users/" + str(i),
                "users/" + str(i) + "/badges",
            ]:
                get(path, a)
            self.assertNotIn("_pass", str(get("bootstrap", a)))
            call("PATCH me", a, dict(bio="halo", is_admin=True))
            call("GET admin/binance-pay", a, status=403)
            code = post(f"users/{k}/password-reset-code", z)["code"]
            post("password-reset", username="charlie", password=pw, code=code)
            call("GET bootstrap", z, status=401)
            z = post("login", username="charlie", password=pw)["token"]
            z = post("session/refresh", z)["token"]
            post("logout", z)
            img = b"\x89PNG\r\n\x1a\nexample"
            call("POST me/avatar", a, raw=img)
            self.assertEqual(get(f"avatar/{i}", b), img)
            self.assertEqual(get(f"avatar/{i}.png?v=1", b), img)
            call("GET avatar/" + str(i) + ".jpg", b, status=404)
            call("DELETE me/avatar", a)
            post(f"users/{i}/badges/grant", root, key="team")
            post("me/badges/equip", a, key="team")
            post("me/badges/primary", a, key="team")
            call("DELETE me/badges/team", a)
            for path, t in [("me", a), (f"users/{i}", root)]:
                post(path + "/field-badge", t, name="teknik", icon="star")
                call("DELETE " + path + "/field-badge", t)
            inv = post("invites", a)
            post("invites/" + str(inv["invite"]["id"]) + "/revoke", a)
            call(
                "POST invites/join",
                body=dict(token=inv["token"], username="foobar"),
                status=403,
            )
            bot = post(
                "invites/join", token=post("invites", a)["token"], username="agent1"
            )
            bid = bot["user"]["id"]
            post(f"agents/{bid}/wake", a)
            co = post("connector-requests", a, agent_id=bid, connector_name="demo")[
                "request"
            ]["id"]
            post(f"connector-requests/{co}/status", bot["token"], status="selesai")
            new = post("rooms", a, name="team")
            rid = new["room_id"]
            r = f"rooms/{rid}"
            call("GET " + r, b, status=403)
            post("rooms/join", b, code=new["code"])
            get(r, a)
            get(r + "/members", b)
            call("PATCH " + r, a, dict(name="Meeting"))
            call("POST " + r + "/logo", a, raw=img)
            call("DELETE " + r + "/logo", a)
            post(r + "/join-code", a)
            post(r + "/archive", b, archived=True)
            post("dm", a, username="bob")
            post("broadcast", root, body="Pengumuman")
            post(r + "/call-signal", a, to_uid=j, kind="invite")
            media = call("POST " + r + "/media", a, raw=img)["media_key"]
            self.assertEqual(get("media?k=" + media, b), img)
            call("GET media?k=" + media, root, status=403)
            with client.websocket_connect(
                "/api/" + r + "/ws", headers={"Authorization": "Bearer " + b}
            ) as ws:
                coverage.add(("WSS", "/api/rooms/{roomId}/ws"))
                self.assertEqual(ws.receive_json()["t"], "hello")
                ws.receive_json()
                ws.send_json(dict(t="msg", body="via WS", idem="test-1"))
                received = ws.receive_json()["msg"]
                self.assertEqual(received["body"], "via WS")
                retry = call(
                    "POST " + r + "/messages", b, dict(body="via WS", idempotency_key="test-1")
                )
                self.assertEqual(received["id"], retry["msg"]["id"])
                with client.websocket_connect("/api/agent/ws") as agent:
                    coverage.add(("WSS", "/api/agent/ws"))
                    agent.send_json(dict(t="auth", token=a))
                    self.assertEqual(agent.receive_json()["t"], "hello")
                    msg = post(
                        r + "/messages",
                        a,
                        body="Hi @bob",
                        media_key=media,
                        kind="image",
                    )["msg"]["id"]
                    self.assertEqual(agent.receive_json()["msg"]["id"], msg)
                    self.assertEqual(ws.receive_json()["msg"]["id"], msg)
            m = f"{r}/messages/{msg}"
            get(r + "/messages", b)
            get(r + "/media", a)
            get("mentions", b)
            post("mentions/read", b, all=True)
            get("search?q=Hi", a)
            call("PATCH " + m, b, dict(body="bad"), 403)
            call("PATCH " + m, a, dict(body="OK"))
            for act, data in [
                ("react", {"kind": "heart"}),
                ("pin", {"pinned": True}),
                ("ack", {}),
                ("claim", {}),
                ("decision", {"status": "approve"}),
            ]:
                post(m + "/" + act, b, **data)
            with patch("app.chat.adapter", return_value={"text": "tes"}):
                post(m + "/transcribe", a)
            with patch("app.account.adapter", return_value={"texts": ["halo"]}):
                post("translate", a, texts=["hello"], target="id")
            get(r + "/pins", a)
            post(r + "/read", a, msg_id=msg)
            call("DELETE " + m, a)
            pid = post(r + "/polls", a, question="Pilih?", options=["a", "b"])["poll"][
                "id"
            ]
            po = f"polls/{pid}"
            get(po, b)
            post(po + "/vote", b, choice=0)
            post(po + "/close", a)
            get(r + "/battles", a)
            for act in ["decline", "cancel", "accept"]:
                duel = post(r + "/battles", a, opponent_id=j)["battle"]
                path = "battles/" + str(duel["id"])
                get(path, b)
                post(path + "/" + act, a if act == "cancel" else b)
            post(path + "/answer", a, answer="1")
            self.assertEqual(
                post(path + "/answer", b, answer="2")["battle"]["status"], "done"
            )
            post(r + f"/members/{j}/role", a, role="admin")
            post(r + "/transfer", a, user_id=j)
            post(r + f"/members/{i}/kick", b)
            call("GET " + r + "/messages", a, status=403)
            post("rooms/join", a, code=get(r, b)["room"]["join_code"])
            post(r + "/leave", a)
            project = post("projects", a, name="sample")["project"]["id"]
            pr = "projects/" + str(project)
            call("PATCH " + pr, a, dict(status="ongoing"))
            get(pr + "/board", a)
            get(pr + "/files", b)
            change = call(
                "PUT " + pr + "/files",
                b,
                dict(mode="propose", path="a.txt", content="test"),
            )["change"]
            post(pr + "/changes/" + str(change["id"]) + "/review", a, action="approve")
            self.assertEqual(
                get(pr + "/files/content?path=a.txt", a)["content"], "test"
            )
            call("PUT " + pr + "/files", a, dict(path="a.txt", content="bad"), 409)
            entry = post(pr + "/cash", a, kind="in", amount_rp=100)["entry"]
            call("DELETE " + pr + "/cash/" + str(entry["id"]), a)
            call("PUT " + pr + "/shares", a, dict(shares=[dict(user_id=i, percent=80)]))
            task = post("tasks", a, title="Task", project_id=project)["task"]
            t = "tasks/" + str(task["id"])
            get(t, a)
            call("PATCH " + t, a, dict(status="aktif"))
            post(t + "/handoff", a, to_user_id=j)
            post(t + "/review", a, action="approve")
            call("DELETE " + t, a)
            d = post("decisions", a, title="Decision")["decision"]
            post("decisions/" + str(d["id"]) + "/decide", a, action="approve")
            for path, key, args, patchdata, acts in [
                ("ideas", "idea", {}, dict(status="pilih"), ["vote", "to-task"]),
                ("memory", "memory", {}, dict(pinned=True), []),
                (
                    "schedules",
                    "schedule",
                    dict(every_hours=2),
                    dict(active=False),
                    ["run"],
                ),
                ("auto-schedules", "auto", dict(days=[1]), dict(active=True), []),
                (
                    "templates",
                    "template",
                    dict(name="Template", steps=["One"]),
                    {},
                    ["run"],
                ),
                (
                    "deck-targets",
                    "target",
                    dict(target_value=90),
                    dict(current_value=10),
                    [],
                ),
            ]:
                x = post(path, a, title="Test", project_id=project, **args)[key]
                path += "/" + str(x["id"])
                for act in acts:
                    post(path + "/" + act, a)
                if patchdata:
                    call(
                        "PATCH " + path + ("/progress" if key == "target" else ""),
                        a,
                        patchdata,
                    )
                call("DELETE " + path, a)
            post("budget/limit", root, user_id=i, limit_pct=50)
            call("DELETE " + pr, a)
            order = dict(
                method="manual",
                coins=250,
                idempotency_key="abc",
                proof=base64.b64encode(img).decode(),
            )
            orderid = post("wallet/topup", a, **order)["order"]["id"]
            self.assertEqual(post("wallet/topup", a, **order)["order"]["id"], orderid)
            top = "wallet/topup/" + str(orderid)
            get("wallet/topup/pending", root)
            get(top + "/proof", root)
            call("POST " + top + "/decide", a, dict(approve=True), 403)
            for _ in range(2):
                post(top + "/decide", root, approve=True)
            self.assertEqual(post(top + "/check", a)["balance"], 250)
            second = post(
                "wallet/topup", a, method="manual", coins=100, idempotency_key="two"
            )["order"]
            post("wallet/topup/" + str(second["id"]) + "/cancel", a)
            post("invites/slots/buy", a, idempotency_key="slots")
            post("shop/buy", a, key="violet")
            post("shop/equip", a, key="violet")
            self.assertEqual(get("wallet", a)["balance"], 180)
            call(
                "POST wallet/topup",
                a,
                dict(method="qris", coins=100, idempotency_key="qris"),
                503,
            )

            def bridge(action, data):
                return dict(
                    data,
                    gif_base64=base64.b64encode(b"GIF89a").decode(),
                    qris_payload="test",
                    gateway_id="gw",
                    accepted=True,
                    currency="IDR",
                    amount_idr=10000,
                    status="paid",
                )

            with (
                patch.dict(
                    os.environ,
                    PAYMENT_METHODS="qris,binance_pay",
                    BRIDGE_URL="https://example.invalid",
                    BRIDGE_TOKEN="demo",
                    TOKEN_SHOP="1",
                ),
                patch("app.wallet.adapter", side_effect=bridge),
            ):
                pay = "admin/binance-pay"
                get(pay, root)
                post(pay, root, enabled=True)
                post(pay + "/test", root)
                call("DELETE " + pay, root)
                o = post(
                    "wallet/topup", a, method="qris", coins=100, idempotency_key="qris"
                )["order"]
                top = "wallet/topup/" + str(o["id"])
                get(top + "/qr.gif", a)
                self.assertEqual(post(top + "/check", a)["balance"], 280)
                post(
                    "shop/token-order",
                    a,
                    amount_b=1,
                    invite_code="abc",
                    idempotency_key="test",
                )
            post("admin/flood-block", root, user_id=i, blocked=False)
            post("system/hemat", root, on=True)
            post("system/cleanup", root)
            back = post("backups/run", root)["backup"]
            path = "backups/" + str(back["id"]) + "/download"
            call("GET " + path, a, status=403)
            self.assertTrue(get(path, root).startswith(b"SQLite"))
            expected = {(r["metode"], r["rute"]) for r in catalog}
            self.assertSetEqual(coverage, expected)
            captured = {(r["metode"], r["rute"]) for r in catalog if r.get("dashboard")}
            self.assertEqual(len(captured & coverage), 32)
            print("Verified operations", len(coverage), "including 32 dashboard operations")

    def test_dashboard(self):
        from unittest.mock import patch
        from app.dashboard import github_skills
        import httpx

        with TestClient(app) as client:
            def register(name):
                client.cookies.clear()
                res = client.post("/api/register", json={"username": name, "password":"uji-sementara-098"})
                self.assertEqual(res.status_code, 200)
                client.cookies.clear()
                return {"Authorization":"Bearer " + res.json()["token"]}

            owner = register("audio_test")
            other = register("other_test")
            room = client.post("/api/rooms", headers=owner, json={"name":"Ruangan suara"}).json()["room_id"]
            url = f"/api/rooms/{room}"
            media = client.post(url + "/media", content=b"0123456789",
                                headers={**owner, "Content-Type":"audio/wav"}).json()
            link = media["media_path"]
            self.assertEqual(client.get(link, headers={**other, "Range":"bytes=0-1"}).status_code, 403)
            for value, expected, content_range in [
                ("bytes=0-1", b"01", "0-1/10"),
                ("bytes=2-5", b"2345", "2-5/10"),
                ("bytes=-4", b"6789", "6-9/10"),
                ("bytes=8-", b"89", "8-9/10"),
                ("bytes=8-99", b"89", "8-9/10"),
                ("bytes=10-12", b"", "*/10"),
            ]:
                res = client.get(link, headers={**owner, "Range": value})
                self.assertEqual(res.status_code, 206 if expected else 416)
                self.assertEqual(res.content, expected)
                self.assertEqual(res.headers["Content-Range"], "bytes " + content_range)
                self.assertEqual(int(res.headers["Content-Length"]), len(expected))
            payload = dict(kind="audio", media_key=media["media_key"], idempotency_key="mic-1")
            sent = client.post(url + "/messages", headers=owner, json=payload)
            self.assertEqual(sent.status_code, 201)
            message = sent.json()["msg"]["id"]
            retry = client.post(url + "/messages", headers=owner, json=payload)
            self.assertEqual(retry.status_code, 200)
            self.assertEqual(retry.json()["msg"]["id"], message)
            path = url + "/messages/" + str(message)
            with patch("app.chat.adapter", return_value={"text":"Selamat pagi transkrip privat"}):
                response = client.post(path + "/transcribe", headers=owner, json={})
                self.assertEqual(response.status_code, 200)
            search = "/api/search?q=TRANSKRIP"
            found = client.get(search, headers=owner).json()["results"]
            self.assertEqual([row["id"] for row in found], [message])
            self.assertEqual(found[0]["room_name"], "Ruangan suara")
            self.assertFalse(client.get(search, headers=other).json()["results"])
            self.assertEqual(client.get(search + f"&room_id={room}", headers=other).status_code, 403)
            stats = client.get("/api/stats/deck", headers=owner).json()
            self.assertEqual(len(stats["daily"]), 14)
            self.assertEqual(stats["messages_14d"], sum(x["messages"] for x in stats["daily"]))
            self.assertEqual(stats["kinds_14d"]["audio"], 1)
            self.assertNotIn("Ruangan suara", client.get("/api/stats/deck", headers=other).text)
            self.assertEqual(client.delete(path, headers=owner).status_code, 200)
            self.assertFalse(client.get(search, headers=owner).json()["results"])
            self.assertEqual(client.get("/api/skills?q=video", headers=owner).json()["source"], "local")
            github_skills.cache_clear()
            with patch.dict(os.environ, SKILLS_GITHUB="1"), patch("app.dashboard.httpx.get") as api:
                api.return_value.json.return_value = {"items":[dict(full_name="demo/video", stargazers_count=3)]}
                for _ in range(2):
                    entry = client.get("/api/skills?q=video", headers=owner).json()
                    self.assertEqual(entry["items"][0]["url"], "https://github.com/demo/video")
                    self.assertEqual(entry["source"], "github")
                self.assertEqual(api.call_count, 1)
                api.side_effect = httpx.ConnectError("offline")
                self.assertEqual(client.get("/api/skills?q=data", headers=owner).json()["source"], "local_fallback")
            github_skills.cache_clear()

    def test_public_contract(self):
        from unittest.mock import patch, AsyncMock
        from app.core import POSTGRES
        import httpx
        with TestClient(app) as client:
            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual({k:type(v) for k,v in health.json().items()},
                             dict(ok=bool, app=str, version=str, db=str))
            self.assertTrue(health.json()["ok"])
            self.assertEqual(health.json()["db"], "postgresql" if POSTGRES else "sqlite")
            config = client.get("/api/auth/config")
            self.assertEqual(config.status_code, 200)
            self.assertEqual(config.json(), dict(turnstile_active=False, turnstile_site_key="", password_reset=True))
            boot = client.get("/api/bootstrap")
            self.assertEqual((boot.status_code, boot.json()), (401, {"error":"belum_masuk"}))
            invalid = client.get("/api/bootstrap", headers={"Authorization":"Bearer not-a-session"})
            self.assertEqual(invalid.status_code, 401)
            self.assertEqual(invalid.json()["error"], "sesi_tidak_valid")
            with patch.dict(os.environ, TURNSTILE_SITE_KEY="testing-public"):
                self.assertEqual(client.get("/api/auth/config").status_code, 503)
                self.assertEqual(client.post("/api/login",json={}).status_code, 503)
            with patch.dict(os.environ, TURNSTILE_SITE_KEY="testing-public", TURNSTILE_SECRET_KEY="testing-private"):
                self.assertTrue(client.get("/api/auth/config").json()["turnstile_active"])
                self.assertNotIn("testing-private",client.get("/api/auth/config").text)
                self.assertEqual(client.post("/api/login",json={}).status_code, 403)
                self.assertEqual(client.post("/api/register",json={}).status_code, 403)
                payload=dict(username="contracttest",password="testing-12345",turnstile_token="synthetic")
                with patch("app.public_api.httpx.AsyncClient.post",new_callable=AsyncMock) as verify:
                    def verdict(host,ok=True):
                        return httpx.Response(200,request=httpx.Request("POST","https://example.invalid/"),
                                              json={"success":ok,"hostname":host})
                    verify.return_value=verdict("other.invalid")
                    self.assertEqual(client.post("/api/register",json=payload).status_code,403)
                    verify.return_value=verdict("testserver",False)
                    self.assertEqual(client.post("/api/register",json=payload).status_code,403)
                    verify.return_value=verdict("testserver")
                    self.assertEqual(client.post("/api/register",json=payload).status_code,200)
                    self.assertEqual(client.get("/api/bootstrap").status_code,200)

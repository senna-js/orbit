"""Start the actual ASGI command inside a disposable container. No outside network."""

import subprocess, time, httpx, json, tempfile, os
from websockets.sync.client import connect

base = "http://127.0.0.1:8765"
with tempfile.TemporaryDirectory() as d:
    env = dict(os.environ, TURNSTILE_SITE_KEY="", TURNSTILE_SECRET_KEY="", DATABASE_URL=os.getenv("DECK_TEST_DATABASE_URL", ""), DATA_DIR=d, PUBLIC_ORIGIN=base, ALLOW_REGISTER="1")
    cmd = [
        "python",
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "8765",
        "--no-access-log",
    ]

    def run():
        proc = subprocess.Popen(cmd, env=env)
        for _ in range(80):
            try:
                if httpx.get(base + "/api/health", trust_env=False).json()["ok"]:
                    return proc
            except httpx.HTTPError:
                time.sleep(0.08)
        raise RuntimeError("API gagal menyala")

    proc = run()
    try:
        with httpx.Client(
            base_url=base, headers={"Origin": base}, trust_env=False
        ) as c:
            assert c.get("/").status_code == 200
            assert len(c.get("/api/catalog").json()) == 163
            cred = dict(username="example", password="testing-12345")
            assert c.post("/api/register", json=cred).status_code == 200
            rid = c.get("/api/bootstrap").json()["rooms"][0]["id"]
            stream = c.post(f"/api/rooms/{rid}/media", headers={"Content-Type":"audio/wav"}, content=b"abcdefghijklmnop").json()
            part = c.get(stream["media_path"], headers={"Range":"bytes=2-6"})
            assert part.status_code == 206 and part.content == b"cdefg"
            assert part.headers["Content-Range"] == "bytes 2-6/16"
            assert c.get("/api/stats/deck").json()["daily"]
            with connect(
                f"ws://127.0.0.1:8765/api/rooms/{rid}/ws",
                origin=base,
                additional_headers={"Cookie": "deck=" + c.cookies["deck"]},
                proxy=None,
            ) as ws:
                assert json.loads(ws.recv(timeout=4))["t"] == "hello"
                ws.recv(timeout=4)
                ws.send(json.dumps(dict(t="msg", body="Halo")))
                assert json.loads(ws.recv(timeout=4))["msg"]["body"] == "Halo"
            assert (
                c.post(
                    "/api/logout", headers={"Origin": "https://untrusted.invalid"}
                ).status_code
                == 403
            )
            proc.terminate()
            proc.wait(10)
            proc = run()
            assert (
                c.get(f"/api/rooms/{rid}/messages").json()["messages"][0]["body"]
                == "Halo"
            )
            print("HTTP, Range 206, cookie, WebSocket, CSRF and restart persistence PASS")
    finally:
        proc.terminate()
        proc.wait(10)

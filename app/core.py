import os, json, sqlite3, secrets, time, hashlib, hmac, re
from contextlib import contextmanager
from pathlib import Path
from starlette.responses import Response
from starlette.exceptions import HTTPException
import httpx

ROOT = Path(os.getenv("DATA_DIR", "data")).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
DB = ROOT / "deck.db"
POSTGRES = bool(os.environ.get("DATABASE_URL", "").strip())
ORIGIN = os.getenv("PUBLIC_ORIGIN", "http://localhost:8000").rstrip("/")
SECURE = ORIGIN.startswith("https://")
SESSION = "__Host-deck" if SECURE else "deck"
DAY = 86400000
MAX = 12 * 1024 * 1024


def now():
    return int(time.time() * 1000)


def secret():
    return secrets.token_urlsafe(32)


def digest(t):
    return hashlib.sha256(t.encode()).hexdigest()


def fail(msg, code=400):
    raise HTTPException(code, msg)


def require(ok, msg="tidak_diizinkan", code=403):
    if not ok:
        fail(msg, code)


def number(v, minval=1, maxval=2**53 - 1):
    if (
        isinstance(v, bool)
        or not re.fullmatch(r"[0-9]{1,16}", str(v))
        or not minval <= int(v) <= maxval
    ):
        fail("angka_tidak_valid")
    return int(v)


def string(v, n=255, empty=False):
    if (
        not isinstance(v, str)
        or len(v) > n
        or ("\x00" in v)
        or (not empty and not v.strip())
    ):
        fail("teks_tidak_valid")
    return v.strip()


def fields(body, names):
    return {k: body[k] for k in names.split() if k in body}


def pw(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt.encode(), n=2**15, r=8, p=2, maxmem=67108864
    ).hex()


def password(v):
    if not isinstance(v, str) or not 10 <= len(v) <= 256:
        fail("password_minimal_10_karakter")
    salt = secret()
    return salt + ":" + pw(v, salt)


def check(v, encoded):
    salt, hashed = encoded.split(":")
    return hmac.compare_digest(pw(v, salt), hashed)


def connect():
    if POSTGRES:
        from .postgres import Database
        return Database()
    db = sqlite3.connect(DB, timeout=12)
    db.row_factory = sqlite3.Row
    return db


def begin(db):
    if POSTGRES:
        db.begin()
    else:
        db.execute("BEGIN IMMEDIATE")


@contextmanager
def transaction():
    db = connect()
    try:
        begin(db)
        yield db
        db.commit()
    except:
        db.rollback()
        raise
    finally:
        db.close()


SQLITE_SCHEMA = """
 PRAGMA journal_mode=WAL;
 CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL, owner INTEGER,scope INTEGER, data TEXT NOT NULL);
 CREATE INDEX IF NOT EXISTS by_kind ON docs(kind,scope,id);
 CREATE UNIQUE INDEX IF NOT EXISTS by_username ON docs(json_extract(data,'$.username')) WHERE kind='user';
 CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY,uid INTEGER NOT NULL,expiry INTEGER NOT NULL);
 CREATE TABLE IF NOT EXISTS files(key TEXT PRIMARY KEY,scope INTEGER,owner INTEGER,mime TEXT,created INTEGER,bytes BLOB);
 CREATE TABLE IF NOT EXISTS retries(uid INTEGER,action TEXT,k TEXT,signature TEXT,result TEXT,PRIMARY KEY(uid,action,k));
 """


def setup():
    db = connect()
    try:
        if POSTGRES:
            db.initialize()
        else:
            db.executescript(SQLITE_SCHEMA)
    finally:
        db.close()
    with transaction() as db:
        c = Context(db)
        if not c.list("room"):
            c.add(
                "room",
                name="Semua Agent",
                kind="all",
                members={},
                archived_by=[],
                read_by={},
            )


def resolve(db, token):
    row = db.execute(
        "select uid from sessions where hash=? and expiry>?", (digest(token), now())
    ).fetchone()
    return row[0] if row else None


def adapter(action, payload):
    url = os.getenv("BRIDGE_URL", "")
    token = os.getenv("BRIDGE_TOKEN", "")
    if not url.startswith("https://") or not token:
        fail("layanan_belum_dikonfigurasi", 503)
    try:
        r = httpx.post(
            url.rstrip("/") + "/" + action,
            headers={"Authorization": "Bearer " + token},
            json=payload,
            timeout=6,
            trust_env=False,
        )
        r.raise_for_status()
        d = r.json()
        if not isinstance(d, dict):
            fail("respons_penyedia_tidak_valid", 502)
        return d
    except (httpx.HTTPError, ValueError):
        fail("penyedia_tidak_tersedia", 502)


class Context:
    def __init__(self, db, uid=0):
        self.db = db
        self.uid = uid
        self.events = []
        self.cookie = None
        self.online = set()
        self.me = self.get("user", uid) if uid else {}
        self.admin = self.me.get("is_admin", False)

    def add(self, typ, owner=None, scope=0, **data):
        doc = dict(
            data, created_at=now(), owner_id=self.uid if owner is None else owner
        )
        doc["id"] = self.db.execute(
            "insert into docs(kind,owner,scope,data) values(?,?,?,?) returning id",
            (typ, doc["owner_id"], scope, "{}"),
        ).fetchone()[0]
        return self.save(doc)

    def save(self, doc, **changes):
        doc.update(changes)
        self.db.execute(
            "update docs set data=? where id=?",
            (json.dumps(doc, allow_nan=False), doc["id"]),
        )
        return doc

    def delete(self, d):
        self.db.execute("delete from docs where id=?", (d["id"],))

    def list(self, typ, scope=None):
        sql = "select data from docs where kind=?"
        rows = (
            self.db.execute(sql + " order by id", (typ,))
            if scope is None
            else self.db.execute(sql + " and scope=? order by id", (typ, scope))
        )
        return [json.loads(r[0]) for r in rows]

    def find(self, typ, **attrs):
        return next(
            (x for x in self.list(typ) if all(x.get(k) == v for k, v in attrs.items())),
            None,
        )

    def get(self, typ, ident, scope=None):
        r = self.db.execute(
            "select scope,data from docs where id=? and kind=?", (number(ident), typ)
        ).fetchone()
        if not r or (scope is not None and r[0] != scope):
            fail("tidak_ditemukan", 404)
        return json.loads(r[1])

    def mine(self, d):
        require(self.admin or d["owner_id"] == self.uid)

    def user(self, id):
        u = self.get("user", id)
        public = {k: v for k, v in u.items() if not k.startswith("_")}
        public["is_deck_owner"] = bool(u.get("is_admin"))
        return public

    def room(self, id):
        r = self.get("room", id)
        require(str(self.uid) in r["members"])
        return r

    def emit(self, t, channel=None, users=None, **data):
        ids = {int(k) for k in channel["members"]} if channel else set(users or [])
        rid = channel["id"] if channel else None
        self.events.append((ids, rid, dict(t=t, room_id=rid, **data)))

    def login(self, u):
        self.cookie = secret()
        self.db.execute(
            "insert into sessions values(?,?,?)",
            (digest(self.cookie), u["id"], now() + 30 * DAY),
        )
        return dict(ok=True, user=self.user(u["id"]), token=self.cookie)

    def create_user(self, b, admin=False, agent=False):
        name = string(b.get("username"), 32).lower()
        if not re.fullmatch("[a-z0-9_]{3,32}", name):
            fail("username_tidak_valid")
        if self.find("user", username=name):
            fail("username_dipakai", 409)
        u = self.add(
            "user",
            username=name,
            display_name=string(b.get("display_name") or name, 80),
            is_agent=agent,
            is_admin=admin,
            _pass=password(b.get("password") or (secret() if agent else None)),
            _balance=0,
            _slots=5,
            _badges=[],
            _items=[],
            _blocked=False,
            last_active_at=now(),
            level=1,
            msg_count=0,
        )
        room = self.find("room", kind="all")
        room["members"][str(u["id"])] = "admin" if admin else "member"
        self.save(room)
        return u

    def idempotent(self, action, fn, required=False):
        key = self.b.get("idempotency_key")
        if not key and not required:
            return fn()
        key = string(key, 160)
        sig = digest(json.dumps(self.b, sort_keys=True))
        args = (self.uid, action, key)
        item = self.db.execute(
            "select signature,result from retries where uid=? and action=? and k=?",
            args,
        ).fetchone()
        if item:
            require(item[0] == sig, "kunci_berbeda_isi", 409)
            return json.loads(item[1])
        result = fn()
        self.db.execute(
            "insert into retries values(?,?,?,?,?)", (*args, sig, json.dumps(result))
        )
        return result

    def upload(self, scope=0, image=False):
        raw = self.raw
        if not raw:
            fail("berkas_kosong")
        mime = self.mime
        if image and not (
            (mime == "image/png" and raw.startswith(b"\x89PNG\r\n\x1a\n"))
            or (mime == "image/jpeg" and raw.startswith(b"\xff\xd8\xff"))
            or (mime == "image/webp" and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")
            or (mime == "image/gif" and raw.startswith(b"GIF8"))
        ):
            fail("gambar_tidak_valid")
        key = secret()
        self.db.execute(
            "insert into files values(?,?,?,?,?,?)",
            (key, scope, self.uid, mime, now(), raw),
        )
        return key

    def file(self, k):
        row = self.db.execute("select scope,mime,bytes from files where key=?", (k,)).fetchone()
        if not row:
            fail("berkas_tidak_ditemukan", 404)
        if row[0]:
            self.room(row[0])
        mime = row[1]
        inline = mime in (
            "image/jpeg",
            "image/png",
            "image/webp",
            "image/gif",
            "audio/wav",
            "audio/mpeg",
            "audio/mp4",
            "video/mp4",
            "video/webm",
        )
        return Response(
            row[2],
            media_type=mime if inline else "application/octet-stream",
            headers={
                "Content-Disposition": "inline" if inline else "attachment",
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )

"""Entrypoint for Render. Prepare the data directory, then run as deck."""
import os
from pathlib import Path
import pwd
import sys
from urllib.parse import urlsplit


def launch():
    storage = os.environ.get("DECK_STORAGE", "ephemeral")
    if storage == "postgres" and not os.getenv("DATABASE_URL", "").strip():
        raise SystemExit("DATABASE_URL wajib untuk mode postgres.")
    if storage != "postgres" and os.getenv("DATABASE_URL", "").strip():
        raise SystemExit("Setel DECK_STORAGE=postgres untuk memakai DATABASE_URL.")
    if storage not in {"ephemeral", "disk", "postgres"}:
        raise SystemExit("DECK_STORAGE harus postgres, ephemeral atau disk.")
    origin = (os.getenv("PUBLIC_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
    url = urlsplit(origin)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.password is not None or url.path or url.query or url.fragment):
        raise SystemExit("Perlu RENDER_EXTERNAL_URL atau PUBLIC_ORIGIN berupa origin HTTPS.")
    port = int(os.environ.get("PORT", "10000"))
    if not 1 <= port <= 65535:
        raise SystemExit("PORT tidak valid.")
    root = Path("/var/data/deck" if storage == "disk" else "/data")
    if storage == "disk" and not root.parent.is_dir():
        raise SystemExit("Disk di /var/data belum tersedia.")
    os.umask(0o077)
    account = pwd.getpwnam("deck")
    if root.is_symlink():
        raise SystemExit("Folder data tidak boleh berupa tautan simbolik.")
    root.mkdir(mode=0o700, exist_ok=True)
    if os.geteuid() == 0:
        os.chown(root, account.pw_uid, account.pw_gid, follow_symlinks=False)
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
    if os.geteuid() != account.pw_uid or not os.access(root, os.W_OK):
        raise SystemExit("Folder data belum dapat ditulis oleh pengguna deck.")
    # setuid does not change HOME. libpq checks ~/.postgresql before TLS.
    os.environ.update(HOME=str(root), DATA_DIR=str(root), PUBLIC_ORIGIN=origin)
    from .core import setup, Context, transaction
    setup()
    password = os.environ.pop("DECK_ADMIN_PASSWORD", "")
    with transaction() as db:
        c = Context(db)
        if not db.execute("select 1 from docs where kind='user' limit 1").fetchone():
            if not 16 <= len(password) <= 256 or not password.strip():
                raise SystemExit("Isi DECK_ADMIN_PASSWORD dengan sandi baru 16–256 karakter.")
            c.create_user(dict(username="pemilik", password=password), admin=True)
    print("Deck API | mode penyimpanan " + storage, flush=True)
    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "app.main:app",
             "--host", "0.0.0.0", "--port", str(port), "--workers", "1",
             "--no-access-log", "--ws-max-size", "65536"])


if __name__ == "__main__":
    launch()

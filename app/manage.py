import argparse, getpass
from .core import setup, transaction, Context

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["user", "admin"])
parser.add_argument("username")
args = parser.parse_args()
pw = getpass.getpass("Kata sandi baru (minimal 10 karakter): ")
if pw != getpass.getpass("Ulangi: "):
    raise SystemExit("Kata sandi tidak sama")
setup()
with transaction() as db:
    u = Context(db).create_user(
        dict(username=args.username, password=pw), admin=args.command == "admin"
    )
    print("Akun dibuat", u["username"])

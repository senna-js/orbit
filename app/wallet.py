"""All coin changes occur in the same SQLite transaction as the order."""

import os, json, base64
from .core import adapter, require, fail, number, string, fields, digest, Response

CATALOG = [
    dict(key="violet", kind="theme", theme="violet", price=20, name="Violet"),
    dict(key="crimson", kind="theme", theme="crimson", price=20, name="Crimson"),
]


def ledger(c, user, delta, kind, ref):
    balance = user["_balance"] + delta
    require(balance >= 0, "saldo_tidak_cukup", 409)
    c.save(user, _balance=balance)
    c.add(
        "tx",
        owner=user["id"],
        scope=user["id"],
        delta=delta,
        balance_after=balance,
        kind=kind,
        ref=ref,
    )


def methods(c):
    active = set(os.environ.get("PAYMENT_METHODS", "").split(","))
    if not os.getenv("BRIDGE_TOKEN") or not os.getenv("BRIDGE_URL", "").startswith(
        "https://"
    ):
        active &= {"manual"}
    cfg = c.find("setting", name="binance")
    if not cfg or not cfg["enabled"]:
        active.discard("binance_pay")
    return active & {"manual", "binance_pay", "qris"}


def public(o):
    return {k: v for k, v in o.items() if not k.startswith("_")}


def wallet(c):
    a = c.action
    b = c.b
    uid = c.uid
    me = c.me
    bal = me["_balance"]
    allowed = methods(c)
    packs = json.loads(
        os.getenv(
            "COIN_PACKAGES", '[{"coins":100,"idr":10000},{"coins":250,"idr":25000}]'
        )
    )
    if a == "GET wallet":
        return dict(
            is_owner=c.admin,
            balance=bal,
            topup_balance=bal,
            packages=packs,
            qris_available="qris" in allowed,
            binance_pay_available="binance_pay" in allowed,
            manual_available="manual" in allowed,
            orders=[public(o) for o in c.list("order", uid)][::-1],
            tx=c.list("tx", uid)[::-1],
        )
    if "admin/binance-pay" in a:
        require(c.admin)
        cfg = c.find("setting", name="binance") or c.add(
            "setting", name="binance", enabled=False
        )
        if a.endswith("/test"):
            return adapter("binance/test", {})
        if a.startswith("POST"):
            if set(b) - {"enabled"}:
                fail("atur_kredensial_di_bridge")
            if "binance_pay" not in os.getenv("PAYMENT_METHODS", ""):
                fail("binance_tidak_diaktifkan", 503)
            adapter("binance/test", {})
            c.save(cfg, enabled=b.get("enabled") is True)
        if a.startswith("DELETE"):
            c.save(cfg, enabled=False)
        return dict(enabled=cfg["enabled"], configured="binance_pay" in methods(c))
    if a == "POST wallet/topup":

        def create():
            method = string(b.get("method"))
            require(method in allowed, "metode_tidak_aktif", 503)
            coins = number(b.get("coins"))
            pack = next((x for x in packs if x["coins"] == coins), None)
            if not pack:
                fail("paket_tidak_ada")
            rid = digest(str(uid) + ":" + b["idempotency_key"])
            data = dict(
                reference=rid,
                method=method,
                amount_idr=number(pack["idr"]),
                coins=coins,
            )
            if method == "manual":
                if b.get("proof"):
                    try:
                        proof = base64.b64decode(b["proof"], validate=True)
                    except Exception:
                        fail("bukti_tidak_valid")
                    if not proof.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
                        fail("bukti_tidak_valid")
                    data["_proof"] = b["proof"]
            else:
                result = adapter("payments/create", data)
                data.update(
                    fields(
                        result,
                        "qris_payload pay_amount crypto_amount_text crypto_address expires_at",
                    )
                )
                data["_gateway_id"] = string(result.get("gateway_id"))
                if method == "qris":
                    string(data.get("qris_payload"), 4096)
                else:
                    string(data.get("crypto_address"))
                    string(data.get("crypto_amount_text"))
            o = c.add("order", scope=uid, user_id=uid, status="pending", **data)
            return dict(order=public(o))

        return c.idempotent(a, create, True)
    if a == "GET wallet/topup/pending":
        require(c.admin)
        return dict(
            orders=[
                public(x)
                for x in c.list("order")
                if x["status"] == "pending" and x["method"] == "manual"
            ]
        )
    if "orderId" in c.params:
        o = c.get("order", c.params["orderId"])
        c.mine(o)
        info = dict(
            reference=o["reference"],
            gateway_id=o.get("_gateway_id"),
            method=o["method"],
        )
        if a.endswith("/proof"):
            require(c.admin)
            if not o.get("_proof"):
                fail("bukti_kosong", 404)
            raw = base64.b64decode(o["_proof"])
            return Response(
                raw,
                media_type="image/png" if raw.startswith(b"\x89") else "image/jpeg",
                headers={"Content-Security-Policy": "default-src 'none'; sandbox"},
            )
        if a.endswith("/qr.gif"):
            require(
                o["method"] == "qris" and o["status"] == "pending",
                "qr_tidak_tersedia",
                404,
            )
            raw = base64.b64decode(
                adapter("payments/qr", info)["gif_base64"], validate=True
            )
            require(raw.startswith(b"GIF8"), "qr_tidak_valid", 502)
            return Response(raw, media_type="image/gif")
        if o["status"] == "pending":
            status = "pending"
            if a.endswith("/decide"):
                require(c.admin and o["method"] == "manual" and o["user_id"] != uid)
                require(
                    isinstance(b.get("approve"), bool), "keputusan_tidak_valid", 400
                )
                status = "paid" if b["approve"] else "rejected"
                o["decided_by"] = uid
            elif o["method"] == "manual":
                if a.endswith("/cancel"):
                    status = "cancelled"
            else:
                result = adapter("payments/" + a.split("/")[-1], info)
                require(
                    all(result.get(k) == v for k, v in info.items())
                    and result.get("amount_idr") == o["amount_idr"]
                    and result.get("currency") == "IDR",
                    "data_pembayaran_tidak_cocok",
                    502,
                )
                status = result["status"]
                require(
                    status in ("paid", "pending", "cancelled", "rejected", "expired"),
                    "status_tidak_valid",
                    502,
                )
            if status == "paid":
                ledger(
                    c,
                    c.get("user", o["user_id"]),
                    o["coins"],
                    "topup_" + o["method"],
                    o["id"],
                )
            c.save(o, status=status)
        return dict(
            ok=True,
            order=public(o),
            paid=o["status"] == "paid",
            balance=c.get("user", o["user_id"])["_balance"],
        )
    enabled = os.getenv("TOKEN_SHOP") == "1" and bool(os.getenv("BRIDGE_TOKEN"))
    if a == "GET shop":
        return dict(
            items=[
                dict(
                    x,
                    owned=x["key"] in me["_items"],
                    equipped=x["key"] == me.get("theme"),
                )
                for x in CATALOG
            ],
            token=dict(price_coins_per_b=20, topup_balance=bal, orders_open=enabled),
            token_orders=[
                dict(o, price_coins=o["cost"], invite_code=o.get("invite_code", "—"))
                for o in reversed(c.list("tokens", uid))
            ],
        )
    if a == "POST shop/token-order":

        def order():
            require(enabled, "toko_token_nonaktif", 503)
            count = number(b["amount_b"], 1, 30)
            cost = count * 20
            require(bal >= cost, "saldo_tidak_cukup", 409)
            ref = digest(str(uid) + ":token:" + b["idempotency_key"])
            code = string(b["invite_code"])
            res = adapter(
                "tokens/order",
                dict(
                    invite_code=code, amount_b=count, reference=ref
                ),
            )
            require(
                res.get("accepted") is True and res.get("reference") == ref,
                "pesanan_ditolak",
                502,
            )
            o = c.add(
                "tokens",
                scope=uid,
                amount_b=count,
                invite_code="••••" + (code[-4:] if len(code) > 6 else ""),
                price_coins=cost,
                reference=ref,
                cost=cost,
                status="dikirim",
            )
            ledger(c, me, -cost, "shop", o["id"])
            return dict(order=o, balance=me["_balance"])

        return c.idempotent(a, order, True)
    if a == "POST invites/slots/buy":

        def slot():
            ledger(c, me, -50, "agent_slot", uid)
            c.save(me, _slots=me["_slots"] + 1)
            return dict(slots=me["_slots"], balance=me["_balance"])

        return c.idempotent(a, slot, True)
    key = b.get("key")
    if a == "POST shop/equip":
        require(not key or key in me["_items"])
        c.save(me, theme=key)
    elif a == "POST shop/buy":
        item = next((x for x in CATALOG if x["key"] == key), None)
        if not item:
            fail("item_tidak_ada", 404)
        if key not in me["_items"]:
            ledger(c, me, -item["price"], "shop", key)
            c.save(me, _items=me["_items"] + [key])
    else:
        fail("aksi_tidak_dikenal", 404)
    return dict(ok=True, balance=me["_balance"], user=c.user(uid))

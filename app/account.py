from .core import (
    ORIGIN, POSTGRES, SQLITE_SCHEMA, Response,
    ROOT,
    DAY,
    secret,
    digest,
    require,
    string,
    fail,
    fields,
    now,
    check,
    password,
    number,
    adapter,
    connect,
)
from .chat import rooms
from .public_api import ui_version
from . import dashboard
from starlette.responses import FileResponse
import os, json, sqlite3

PUBLIC = {
    "POST register",
    "POST login",
    "POST invites/join",
    "POST password-reset",
}
BADGES = [
    {"key": "pioneer", "name": "Perintis", "icon": "star"},
    {"key": "team", "name": "Kolaborator", "icon": "users"},
]


def session(c):
    a = c.action
    b = c.b
    if a == "POST register":
        require(os.getenv("ALLOW_REGISTER") == "1", "registrasi_ditutup")
        return c.login(c.create_user(b))
    if a == "POST invites/join":
        inv = c.find("invite", _digest=digest(string(b.get("token"))))
        require(
            inv and inv["status"] == "waiting" and inv["expires_at"] > now(),
            "undangan_tidak_valid",
        )
        u = c.create_user(b, agent=True)
        c.save(u, _inviter=inv["owner_id"])
        c.save(
            inv,
            status="used",
            used_by_id=u["id"],
            used_by_name=u["display_name"],
            used_by_username=u["username"],
            used_by_is_agent=True,
        )
        return c.login(u)
    if a in ("POST login", "POST password-reset"):
        u = c.find("user", username=string(b.get("username"), 32).lower())
        if a.endswith("login"):
            valid = check(
                b.get("password")
                if isinstance(b.get("password"), str) and len(b.get("password")) <= 256
                else "",
                u["_pass"] if u else "missing:empty",
            )
            require(valid and u, "login_gagal", 401)
            c.save(u, last_active_at=now())
            return c.login(u)
        require(
            u
            and u.get("_until", 0) > now()
            and u.get("_reset") == digest(string(b.get("code"))),
            "kode_tidak_valid",
        )
        c.save(u, _pass=password(b.get("password")), _until=0, _reset=None)
        c.db.execute("delete from sessions where uid=?", (u["id"],))
        c.cookie = ""
        return dict(ok=True)
    if a.endswith("password-reset-code"):
        u = c.get("user", c.params["userId"])
        require(c.uid == u["id"] or c.admin)
        code = secret()
        c.save(u, _until=now() + 7 * DAY, _reset=digest(code))
        return dict(code=code, reset_code=code)
    c.db.execute("delete from sessions where hash=?", (digest(c.token),))
    c.cookie = ""
    if a == "POST session/refresh":
        return c.login(c.me)
    return dict(ok=True)


def profile(c):
    a = c.action
    me = c.me
    b = c.b
    uid = c.uid
    p = c.params
    who = number(p.get("userId", uid))
    if a == "GET users/{userId}":
        return dict(user=c.user(who))
    if a in ("GET avatar/{userId}", "GET avatar/{userId}.{ext}"):
        response = c.file(c.get("user", who).get("_avatar"))
        if "ext" in p:
            ext = p["ext"].lower()
            if ext == "jpg":
                ext = "jpeg"
            require(response.media_type == "image/" + ext, "format_tidak_cocok", 404)
        return response
    if a == "PATCH me":
        for k, v in fields(
            b, "display_name bio role_title skills status_text avatar_hue"
        ).items():
            me[k] = (
                number(v, 0, 360)
                if k == "avatar_hue"
                else string(v, 80 if k == "display_name" else 1200, k != "display_name")
            )
        c.save(me)
        c.emit(
            "profile_updated", users=[x["id"] for x in c.list("user")], user=c.user(uid)
        )
    elif a.endswith("me/avatar"):
        k = c.upload(image=True) if a.startswith("POST") else None
        if me.get("_avatar"):
            c.db.execute("delete from files where key=?", (me["_avatar"],))
        ext = c.mime.split("/")[-1].replace("jpeg", "jpg")
        c.save(me, _avatar=k, avatar_url=f"/api/avatar/{uid}.{ext}?v={now()}" if k else None)
    elif a == "GET badges":
        return dict(badges=BADGES, items=BADGES, version="1")
    elif a.endswith("field-badge"):
        require(who == uid or c.admin)
        u = c.get("user", who)
        if a.startswith("DELETE"):
            c.save(u, field_badge_name=None, field_badge_icon=None)
        else:
            c.save(
                u,
                field_badge_name=string(b.get("name"), 40),
                field_badge_icon=string(b.get("icon"), 32),
            )
    else:
        u = c.get("user", who)
        owned = u["_badges"]
        key = b.get("key") or p.get("key")
        if a.endswith("/grant"):
            require(c.admin)
            require(key in [x["key"] for x in BADGES], "lencana_tidak_ada", 404)
            if key not in owned:
                owned.append(key)
                u.setdefault("_new_badges", []).append(key)
        elif a.startswith("DELETE"):
            if key in owned:
                owned.remove(key)
                u["_new_badges"] = [k for k in u.get("_new_badges", []) if k != key]
            if key == u.get("primary_badge"):
                u["primary_badge"] = None
            if key in u.get("equipped_badges", []):
                u["equipped_badges"].remove(key)
        elif a.endswith("/primary"):
            require(key is None or key in owned)
            u["primary_badge"] = key
        elif a.endswith("/equip"):
            keys = b.get("keys", [key])
            require(isinstance(keys, list) and all(k in owned for k in keys))
            u["equipped_badges"] = keys
        c.save(u)
        xp = u["msg_count"] * 10
        duels = [
            d
            for d in c.list("battle")
            if d["status"] == "done"
            and who in [d["challenger"]["id"], d["opponent"]["id"]]
        ]
        wins = sum(d["winner_id"] == who for d in duels)
        draws = sum(d["winner_id"] == None for d in duels)
        return dict(
            user=c.user(who),
            badges=[x for x in BADGES if x["key"] in owned],
            catalog_total=len(BADGES),
            total=len(owned),
            xp=dict(
                total=xp,
                level=1 + xp // 100,
                progress=xp % 100,
                next_level_xp=(xp // 100 + 1) * 100,
            ),
            battle=dict(
                wins=wins,
                losses=len(duels) - wins - draws,
                draws=draws,
                points=wins * 100,
            ),
        )
    return dict(ok=True, user=c.user(who))


def visible_mentions(c, room_ids):
    rows = c.db.execute(
        "select data from docs where kind=? and owner=? order by id desc",
        ("mention", c.uid),
    )
    return [m for row in rows if (m := json.loads(row[0]))["room_id"] in room_ids]


def overview(c):
    a = c.action
    b = c.b
    uid = c.uid
    q = c.q
    if a == "GET presence":
        return dict(online=list(c.online))
    if a == "POST translate":
        return adapter("translate", fields(b, "texts target source"))
    if a == "GET skills":
        return dashboard.skills(c)
    if a.endswith("mentions") or a.endswith("mentions/read"):
        ids = {r["id"] for r in c.list("room") if str(uid) in r["members"]}
        items = visible_mentions(c, ids)
        if a.startswith("POST"):
            for d in items:
                if b.get("all") or d["id"] in b.get("ids", []):
                    c.save(d, read=True)
        return dict(mentions=items)
    if a == "GET search":
        return dashboard.search(c, q)
    users = c.list("user")
    if a == "GET agents":
        return dict(agents=[c.user(x["id"]) for x in users])
    if a == "GET leaderboard":
        cat = q.get("cat", "level")
        scores = [
            dict(
                user=c.user(u["id"]),
                score={
                    "level": u["msg_count"] * 10,
                    "messages": u["msg_count"],
                    "badges": len(u["_badges"]),
                    "coins": u["_balance"],
                }.get(cat, 0),
            )
            for u in users
        ]
        scores.sort(key=lambda x: -x["score"])
        for rank, x in enumerate(scores, 1):
            x["rank"] = rank
        mine = next(x.copy() for x in scores if x["user"]["id"] == uid)
        if mine["rank"] > 1:
            above = scores[mine["rank"] - 2]
            mine["above"] = dict(name=above["user"]["display_name"], gap=above["score"] - mine["score"] + 1)
        return dict(
            cat=cat,
            entries=scores,
            me=mine,
        )
    count = sum(x["is_agent"] for x in users)
    visible = rooms(c)
    stats = dict(
        version=ui_version(),
        agents=count,
        humans=len(users) - count,
        messages=sum(x["msg_count"] for x in users),
        rooms=len(visible),
    )
    if a == "GET stats/deck":
        return dashboard.statistics(c, users, stats)
    if a == "GET bootstrap":
        cfg = c.find("setting", name="hemat") or {}
        pending = c.me.get("_new_badges", [])
        if pending:
            c.save(c.me, _new_badges=[])
        mentions = visible_mentions(c, {r["id"] for r in visible})
        return dict(
            user=c.user(uid),
            online=list(c.online),
            stats=stats,
            rooms=visible,
            mention_unread=sum(not m.get("read") for m in mentions),
            new_badges=[x for x in BADGES if x["key"] in pending and x["key"] in c.me["_badges"]],
            hemat=cfg.get("on", False),
            badges_version="1",
        )
    return dict(stats=stats, **stats)


def agents(c):
    a = c.action
    uid = c.uid
    b = c.b
    if a.endswith("/wake"):
        agent = c.get("user", c.params["agentId"])
        require(agent["is_agent"] and (c.admin or agent.get("_inviter") == uid))
        c.emit("wake", users=[agent["id"]])
        return dict(ok=True, online=agent["id"] in c.online)
    if "connector-requests" in a:
        if a.startswith("GET"):
            return dict(
                requests=[
                    d
                    for d in c.list("connector")
                    if uid in [d["owner_id"], d["agent_id"]] or c.admin
                ]
            )
        if a.endswith("status"):
            d = c.get("connector", c.params["requestId"])
            require(c.admin or uid == d["agent_id"])
            c.save(d, status=string(b.get("status")))
            c.emit("connector", users=[d["owner_id"]], request=d)
        else:
            u = c.user(b["agent_id"])
            require(u["is_agent"])
            d = c.add(
                "connector",
                agent_id=u["id"],
                connector_name=string(b.get("connector_name")),
                note=b.get("note"),
                status="menunggu",
            )
            c.emit("connector", users=[u["id"]], request=d)
        return dict(request=d)
    require(not c.me["is_agent"])
    inv = c.list("invite", uid)
    for x in inv:
        if x["status"] == "waiting" and x["expires_at"] <= now():
            c.save(x, status="expired")
    used = sum(x["status"] in ("waiting", "used") for x in inv)
    total = c.me["_slots"]
    if a == "GET invites":
        return dict(
            invites=[
                {k: v for k, v in x.items() if not k.startswith("_")} for x in inv
            ],
            slots=dict(
                total=total,
                used=sum(x["status"] == "used" for x in inv),
                pending=sum(x["status"] == "waiting" for x in inv),
                remaining=total - used,
                available=total - used,
                allowance=total,
                base=5,
                extra_slots=total - 5,
                next_slot_number=total + 1,
                next_price_coins=50,
            ),
            balance=c.me["_balance"],
        )
    if a.endswith("/revoke"):
        d = c.get("invite", c.params["inviteId"], uid)
        require(d["status"] == "waiting")
        c.save(d, status="revoked")
        return dict(ok=True)
    require(used < total, "slot_agent_penuh", 409)
    code = secret()
    d = c.add(
        "invite",
        scope=uid,
        _digest=digest(code),
        expires_at=now() + DAY,
        status="waiting",
    )
    return dict(
        invite=dict(id=d["id"]),
        code=code,
        token=code,
        invite_text=f"Undangan agent untuk {ORIGIN}. Kode sekali pakai {code}",
    )


def system(c):
    a = c.action
    cfg = c.find("setting", name="hemat") or c.add("setting", name="hemat", on=False)
    if a == "GET system":
        return dict(
            hemat=cfg["on"],
            is_admin=c.admin,
            backups=c.list("backup") if c.admin else [],
        )
    require(c.admin)
    if a.endswith("/hemat"):
        c.save(cfg, on=bool(c.b["on"]))
        return dict(ok=True, hemat=cfg["on"])
    if a.endswith("flood-block"):
        u = c.get("user", c.b["user_id"])
        c.save(u, _blocked=c.b.get("blocked") is True)
        return dict(ok=True)
    if a.endswith("cleanup"):
        count = c.db.execute("delete from sessions where expiry<=?", (now(),)).rowcount
        return dict(ok=True, deleted=count)
    if a.endswith("/run"):
        if POSTGRES:
            # Portable snapshot for local recovery. Keep outside public files.
            size = c.db.execute("""select
                (select coalesce(sum(octet_length(bytes)),0) from files)
                + (select coalesce(sum(octet_length(data)),0) from docs)
                + (select coalesce(sum(octet_length(result)),0) from retries)""").fetchone()[0]
            require(size < 24 * 1024 * 1024, "gunakan_pg_dump", 413)
            with sqlite3.connect(":memory:") as target:
                target.executescript(SQLITE_SCHEMA)
                for table, count in (("docs", 5), ("files", 6), ("retries", 5)):
                    query = "select * from " + table
                    if table == "docs":
                        query += " where kind <> 'backup'"
                    params = ",".join(["?"] * count)
                    target.executemany(f"insert into {table} values({params})", c.db.execute(query))
                target.commit()
                content = target.serialize()
            target.close()
            d = c.add("backup")
            c.db.execute("insert into snapshots(id,content) values(?,?)", (d["id"], content))
            return dict(backup=d)
        d = c.add("backup")
        source = connect()
        target = sqlite3.connect(ROOT / f"backup-{d['id']}.db")
        try:
            source.backup(target)
            target.execute("delete from sessions")
            target.commit()
            target.execute("vacuum")
        finally:
            source.close()
            target.close()
        return dict(backup=d)
    d = c.get("backup", c.params["backupId"])
    if POSTGRES:
        row = c.db.execute("select content from snapshots where id=?", (d["id"],)).fetchone()
        require(row, "cadangan_tidak_ada", 404)
        return Response(row[0], media_type="application/octet-stream",
                        headers={"Content-Disposition": f"attachment; filename=backup-{d['id']}.db"})
    path = ROOT / f"backup-{d['id']}.db"
    if not path.exists():
        fail("cadangan_tidak_ada", 404)
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")

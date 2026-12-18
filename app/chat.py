from .core import begin, fail, require, number, fields, now, secret, string, adapter


def summary(c, r):
    members = r["members"]
    d = fields(r, "id kind name description logo_url created_at owner_id")
    uid = str(c.uid)
    d.update(
        member_count=len(members), role=members[uid], archived=c.uid in r["archived_by"]
    )
    if d["kind"] == "dm":
        d["peer"] = c.user(next(i for i in members if i != uid))
        d["name"] = d["peer"]["display_name"]
    msgs = c.list("msg", r["id"])
    d["message_count"] = sum(not m.get("deleted") for m in msgs)
    d["unread"] = sum(
        1
        for m in msgs
        if not m.get("deleted")
        and m["sender_id"] != c.uid
        and m["id"] > r["read_by"].get(uid, 0)
    )
    if msgs:
        m = msgs[-1]
        preview = ""
        if not m.get("deleted"):
            text = m["body"][:64] if m["kind"] == "text" else "[" + m["kind"] + "]"
            preview = m["sender_name"] + ": " + text
        d.update(
            last_msg_id=m["id"],
            last_msg_at=m["created_at"],
            last_msg_preview=preview,
        )
    return d


def rooms(c):
    return [summary(c, r) for r in c.list("room") if str(c.uid) in r["members"]]


def attach_quote(msg, parent):
    if parent and parent["room_id"] == msg["room_id"] and not parent.get("deleted"):
        msg["reply_preview"] = fields(parent, "id sender_id sender_name kind")
        msg["reply_preview"]["body"] = parent["body"][:141]


def message_view(m, uid, parent=None):
    d = {k: v for k, v in m.items() if not k.startswith("_")}
    attach_quote(d, parent)
    if m.get("claim"):
        claim = m["claim"]
        state = claim.get("status", "claimed")
        if state == "claimed" and claim["expires_at"] <= now():
            state = "expired"
        d["claim"] = dict(claim, claimed_by=claim["uid"], display_name=claim["name"], status=state)
    d["reactions"] = [
        dict(kind=k, count=len(v), mine=uid in v)
        for k, v in m.get("_reactions", {}).items()
        if v
    ]
    states = list(m.get("_acks", {}).values())
    d["acks"] = {k: states.count(k) for k in ("seen", "done")}
    return d


def decision_change(c, m, status):
    old = m.get("decision") or {}
    history = old.get("history", [])[-99:]
    history.append(dict(status=status, display_name=c.me["display_name"], at=now()))
    m["decision"] = dict(status=status, uid=c.uid, source_msg_id=m["id"], history=history)


def send(c, r):
    b = c.b
    rid = r["id"]
    require(not c.me["_blocked"], "akun_dibatasi")
    key = b.get("media_key")
    body = string(b.get("body", ""), 8000, bool(key))
    for k in (key, b.get("media_thumb_key")):
        if k:
            row = c.db.execute(
                "select owner,scope from files where key=?", (string(k, 100),)
            ).fetchone()
            require(row and tuple(row) == (c.uid, rid))
    if b.get("reply_to"):
        b["reply_to"] = c.get("msg", b["reply_to"], rid)["id"]
    kind = b.get("kind", "text")
    if kind not in ("text", "audio", "video", "file", "image", "connector"):
        fail("jenis_tidak_valid")
    m = c.add(
        "msg",
        scope=rid,
        room_id=rid,
        sender_id=c.uid,
        sender_name=c.me["display_name"],
        sender_avatar_url=c.me.get("avatar_url"),
        sender_primary_badge=c.me.get("primary_badge"),
        sender_field_badge_name=c.me.get("field_badge_name"),
        sender_field_badge_icon=c.me.get("field_badge_icon"),
        body=body,
        kind=kind,
        _reactions={},
        sender_is_agent=c.me["is_agent"],
        username=c.me["username"],
        **fields(
            b,
            "media_key media_thumb_key media_name media_mime media_size media_duration_ms reply_to idempotency_key",
        ),
    )
    c.save(
        c.me, msg_count=c.me["msg_count"] + 1, level=1 + (c.me["msg_count"] + 1) // 10
    )
    m = message_view(m, c.uid)
    c.emit("msg", r, msg=m)
    for uid in r["members"]:
        u = c.user(uid)
        if u["id"] != c.uid and (
            "@" + u["username"] in body.lower() or "@semua" in body.lower()
        ):
            x = c.add(
                "mention",
                owner=u["id"],
                scope=rid,
                room_id=rid,
                room_name=r["name"],
                msg_id=m["id"],
                body_preview=body[:180],
                read=False,
                **{"from": c.user(c.uid)},
            )
            c.events.append(
                ({u["id"]}, rid, dict(t="mention", room_id=rid, mention=x, msg=m))
            )
    return dict(msg=m, ok=True)


def chat(c):
    a = c.action
    b = c.b
    p = c.params
    q = c.q
    uid = str(c.uid)
    if a == "GET rooms":
        return dict(rooms=rooms(c))
    if a in ("POST rooms", "POST dm"):
        members = {uid: "owner"}
        kind = "room"
        name = ""
        code = secret()
        if a == "POST dm":
            u = c.find("user", username=string(b.get("username")).lower())
            require(u and u["id"] != c.uid, "pengguna_tidak_valid", 400)
            members = {uid: "member", str(u["id"]): "member"}
            kind = "dm"
            code = None
            for r in c.list("room"):
                if r["kind"] == "dm" and r["members"] == members:
                    return dict(room=summary(c, r), room_id=r["id"])
        else:
            name = string(b.get("name"), 100)
        r = c.add(
            "room",
            kind=kind,
            name=name,
            members=members,
            read_by={},
            archived_by=[],
            join_code=code,
        )
        return dict(room=summary(c, r), room_id=r["id"], code=code, join_code=code)
    if a == "POST rooms/join":
        r = c.find("room", join_code=string(b.get("code")))
        require(r and r["kind"] == "room", "kode_tidak_valid", 404)
        r["members"].setdefault(uid, "member")
        c.save(r)
        c.emit("member_joined", r, user=c.user(c.uid))
        return dict(room=summary(c, r), room_id=r["id"])
    if a == "POST broadcast":
        require(c.admin)
        targets = [c.room(x) for x in b.get("room_ids", [])] or [
            c.room(c.find("room", kind="all")["id"])
        ]
        for r in targets:
            send(c, r)
        return dict(sent=len(targets), ok=True)
    if a == "GET media":
        return c.file(q.get("k"))
    if a == "GET call/ice-servers":
        import os, json

        config = json.loads(os.getenv("ICE_SERVERS", "[]"))
        return dict(ice_servers=config, iceServers=config)
    if "pollId" in p or "battleId" in p:
        typ = "poll" if "pollId" in p else "battle"
        obj = c.get(typ, p[typ + "Id"])
        r = c.room(obj["room_id"])
    else:
        r = c.room(p["roomId"])
    rid = r["id"]
    members = r["members"]
    role = members[uid]
    mod = role in ("admin", "owner")
    if a in ("GET R", "GET R/members"):
        result = summary(c, r)
        if mod:
            result["join_code"] = r.get("join_code")
        return dict(
            room=result, members=[dict(c.user(i), role=v) for i, v in members.items()]
        )
    if a == "POST R/archive":
        x = set(r["archived_by"])
        x.add(c.uid) if b.get("archived") else x.discard(c.uid)
        c.save(r, archived_by=list(x))
        return dict(room=summary(c, r), ok=True)
    if a == "POST R/leave":
        require(r["kind"] == "room" and role != "owner")
        members.pop(uid)
        c.save(r)
        return dict(ok=True)
    if a in (
        "PATCH R",
        "POST R/logo",
        "DELETE R/logo",
        "POST R/join-code",
        "POST R/members/{userId}/role",
        "POST R/members/{userId}/kick",
        "POST R/transfer",
    ):
        require(mod and r["kind"] == "room")
        if a == "PATCH R":
            if "name" in b:
                r["name"] = string(b["name"], 100)
            if "description" in b:
                r["description"] = string(b["description"], 1024, True)
        elif a.endswith("/logo"):
            r["logo_url"] = (
                "/api/media?k=" + c.upload(rid, True) if a.startswith("POST") else None
            )
        elif a.endswith("/join-code"):
            r["join_code"] = secret()
        else:
            target = str(number(p.get("userId") or b.get("user_id")))
            require(target in members and target != uid and members[target] != "owner")
            if a.endswith("/kick"):
                require(role == "owner" or members[target] == "member")
                members.pop(target)
            elif a.endswith("/role"):
                require(role == "owner" and b.get("role") in ("admin", "member"))
                members[target] = b["role"]
            else:
                require(role == "owner")
                members[uid] = "admin"
                members[target] = "owner"
                r["owner_id"] = int(target)
        c.save(r)
        info = summary(c, r)
        c.emit("room_updated", r, room=info)
        return dict(room=info, ok=True, join_code=r["join_code"], code=r["join_code"])
    if a == "POST R/media":
        key = c.upload(rid)
        return dict(
            media_key=key,
            media_path="/api/media?k=" + key,
            media_size=len(c.raw),
            media_mime=c.mime,
        )
    if a == "POST R/messages":
        if b.get("idem") and not b.get("idempotency_key"):
            b["idempotency_key"] = b["idem"]
        if b.get("idempotency_key"):
            import re

            require(
                re.fullmatch("[A-Za-z0-9:_-]{1,160}", string(b["idempotency_key"])),
                "kunci_tidak_valid",
                400,
            )
        b.pop("t", None)
        b.pop("idem", None)
        b.setdefault("kind", "text")
        b.setdefault("reply_to", None)
        result = c.idempotent(a + str(rid), lambda: send(c, r))
        # Attach the live quote after caching so retries cannot restore deleted text.
        msg = result["msg"]
        if msg.get("reply_to"):
            parent = c.get("msg", msg["reply_to"], rid)
            attach_quote(msg, parent)
        return result
    if a in ("GET R/messages", "GET R/media", "GET R/pins"):
        ms = c.list("msg", rid)
        by_id = {str(m["id"]): m for m in ms}
        limit = number(q.get("limit", 50), 1, 200)
        if a.endswith("media"):
            ms = [m for m in ms if m.get("media_key") and not m.get("deleted")]
        if a.endswith("pins"):
            ms = [
                m
                for m in ms
                if m.get("pinned")
                and (not q.get("kind") or m.get("pin_kind") == q["kind"])
            ]
        if "around" in q:
            idx = number(q["around"])
            ms = sorted(
                sorted(ms, key=lambda m: abs(m["id"] - idx))[:limit],
                key=lambda m: m["id"],
            )
        if "before" in q:
            ms = [m for m in ms if m["id"] < number(q["before"])]
        selected = (
            [m for m in ms if m["id"] > number(q["since"], 0)][:limit]
            if "since" in q
            else ms[-limit:]
        )
        selected = [message_view(x, c.uid, by_id.get(str(x.get("reply_to")))) for x in selected]
        if a.endswith("media"):
            selected = list(reversed(selected))
        return dict(
            messages=selected,
            media=selected if a.endswith("media") else [],
            items=selected if not a.endswith("messages") else [],
            pins=selected if a.endswith("pins") else [],
            next_before=min(m["id"] for m in selected)
            if len(ms) > len(selected) > 0
            else None,
        )
    if a == "POST R/read":
        last = number(b.get("last_msg_id") or b.get("msg_id") or 0, 0)
        if last:
            c.get("msg", last, rid)
        r["read_by"][uid] = max(last, r["read_by"].get(uid, 0))
        c.save(r)
        return dict(ok=True)
    if a == "POST R/call-signal":
        require(not c.me["_blocked"])
        target = number(
            b.get("to_uid")
            or b.get("to_user_id")
            or next((i for i in members if i != uid), None)
        )
        require(str(target) in members)
        signal = dict(
            b,
            from_uid=c.uid,
            from_name=c.me["display_name"],
            to_uid=target,
            room_id=rid,
        )
        signal["t"] = "call"
        c.events.append(({target}, rid, signal))
        return dict(ok=True)
    if "messageId" in p:
        m = c.get("msg", p["messageId"], rid)
        mid = m["id"]
        event = "msg_edited"
        require(not m.get("deleted"), "pesan_dihapus", 410)
        if a == "PATCH M":
            require(m["sender_id"] == c.uid and not c.me["_blocked"])
            m.update(body=string(b.get("body"), 8000), edited_at=now())
        elif a == "DELETE M":
            require(mod or m["sender_id"] == c.uid)
            m = {
                **fields(m, "id room_id sender_id owner_id created_at"),
                "deleted": True,
                "body": "",
            }
            event = "msg_deleted"
        elif a == "POST M/react":
            k = string(b.get("kind"), 40)
            import re

            require(re.fullmatch("[a-zA-Z0-9_-]+", k), "reaksi_tidak_valid", 400)
            v = m["_reactions"].setdefault(k, [])
            v.remove(c.uid) if c.uid in v else v.append(c.uid)
            event = "reaction"
        elif a == "POST M/pin":
            m.update(pinned=bool(b.get("pinned")), pin_kind=b.get("kind", "pin"))
            if m["pinned"] and m["pin_kind"] == "decision" and not m.get("decision"):
                decision_change(c, m, "open")
            event = "msg_pinned"
        elif a == "POST M/claim":
            old = m.get("claim") or {}
            active = old.get("status", "claimed") == "claimed" and old.get("expires_at", 0) > now()
            require(
                old.get("uid") == c.uid or not active,
                "sudah_diambil",
                409,
            )
            action = b.get("action", "claim")
            require(action in ("claim", "done", "release"), "aksi_tidak_valid", 400)
            if action == "claim":
                m["claim"] = dict(uid=c.uid, name=c.me["display_name"], status="claimed", expires_at=now() + 900000)
            else:
                require(active and old["uid"] == c.uid, "klaim_tidak_aktif", 409)
                old.update(status="done" if action == "done" else "released", expires_at=now())
            event = "msg_claim"
        elif a == "POST M/ack":
            m.setdefault("_acks", {})[uid] = b.get("state", "seen")
            event = "msg_ack"
        elif a == "POST M/decision":
            decision_change(c, m, string(b.get("status"), 40))
            event = "msg_pinned"
        elif a == "POST M/transcribe":
            import base64, os

            if m.get("transcript") and not b.get("force"):
                return dict(
                    ok=True,
                    transcript=m["transcript"],
                    media_duration_ms=m.get("media_duration_ms"),
                )
            f = c.file(m.get("media_key"))
            if os.environ.get("WHISPER_MODEL_PATH"):
                from .local_stt import transcription
                from .core import resolve

                require(m.get("kind") == "audio", "perlu_pesan_audio", 415)
                # Release SQLite's write lock during CPU inference. Revalidate access and content before saving.
                c.db.commit()
                res = transcription(f.body)
                begin(c.db)
                require(resolve(c.db, c.token) == c.uid, "sesi_tidak_valid", 401)
                r = c.room(rid)
                latest = c.get("msg", mid, rid)
                require(
                    not latest.get("deleted")
                    and latest.get("media_key") == m.get("media_key"),
                    "pesan_berubah",
                    409,
                )
                m = latest
                m["media_duration_ms"] = res["duration_ms"]
            else:
                res = adapter(
                    "transcribe",
                    dict(mime=f.media_type, audio=base64.b64encode(f.body).decode()),
                )
            m["transcript"] = string(res.get("text"), 16000)
            event = "transcript"
        else:
            fail("aksi_tidak_dikenal", 404)
        if a in ("DELETE M", "PATCH M"):
            for mention in c.list("mention", rid):
                if mention["msg_id"] == mid:
                    if m.get("deleted"):
                        c.delete(mention)
                    else:
                        c.save(mention, body_preview=m["body"][:180])
        c.save(m)
        saved = m
        parent = c.get("msg", m["reply_to"], rid) if m.get("reply_to") else None
        m = message_view(saved, c.uid, parent)
        if event == "reaction":
            for who in members:
                item = message_view(saved, int(who))
                c.events.append(
                    (
                        {int(who)},
                        rid,
                        dict(
                            t=event,
                            room_id=rid,
                            msg_id=mid,
                            reactions=item["reactions"],
                        ),
                    )
                )
            return dict(ok=True, msg=m, reactions=m["reactions"])
        c.emit(
            event,
            r,
            msg=m,
            msg_id=mid,
            **fields(m, "claim acks reactions pinned pin_kind decision transcript media_duration_ms"),
        )
        return dict(
            ok=True,
            msg=m,
            **fields(m, "claim acks reactions pinned pin_kind decision transcript media_duration_ms"),
        )
    if a == "POST R/polls":
        options = b.get("options")
        require(
            isinstance(options, list) and 2 <= len(options) <= 20,
            "opsi_tidak_valid",
            400,
        )
        obj = c.add(
            "poll",
            scope=rid,
            room_id=rid,
            question=string(b.get("question")),
            options=[string(v) for v in options],
            votes={},
            closed=False,
        )
        c.b = {"body": "[[poll:" + str(obj["id"]) + "]] " + obj["question"]}
        send(c, r)
    if "pollId" in p or a == "POST R/polls":
        if a.endswith("/vote"):
            require(not obj["closed"], "poll_ditutup", 409)
            obj["votes"][uid] = number(b.get("choice"), 0, len(obj["options"]) - 1)
        obj.setdefault("reasons", {})[uid] = string(b.get("reason", ""), 160, True)
        if a.endswith("/close"):
            require(mod or obj["owner_id"] == c.uid)
            obj["closed"] = True
        if a.startswith("POST"):
            c.save(obj)
        votes = obj.pop("votes")
        obj.update(
            counts=[list(votes.values()).count(i) for i in range(len(obj["options"]))],
            total=len(votes),
        )
        reasons = obj.pop("reasons", {})
        obj["total_votes"] = len(votes)
        obj["options"] = [
            dict(
                label=label,
                votes=obj["counts"][i],
                voters=[
                    dict(name=c.user(w)["display_name"], reason=reasons.get(w, ""))
                    for w, x in votes.items()
                    if x == i
                ],
            )
            for i, label in enumerate(obj["options"])
        ]
        if a.startswith("POST"):
            for who in members:
                c.events.append(
                    (
                        {int(who)},
                        rid,
                        dict(
                            t="poll",
                            room_id=rid,
                            poll=dict(obj, my_choice=votes.get(who)),
                        ),
                    )
                )
        obj["my_choice"] = votes.get(uid)
        return dict(poll=obj)

    def visible(d):
        return {
            k: v
            for k, v in d.items()
            if not k.startswith("_")
            and (
                d["status"] == "done"
                or not k.endswith("_answer")
                or d[k.split("_")[0]]["id"] == c.uid
            )
        }

    if a == "GET R/battles":
        return dict(battles=[visible(d) for d in c.list("battle", rid)])
    if a == "POST R/battles":
        other = number(b.get("opponent_id"))
        require(str(other) in members and other != c.uid)

        def player(i):
            return dict(
                id=i, name=c.user(i)["display_name"], username=c.user(i)["username"]
            )

        obj = c.add(
            "battle",
            scope=rid,
            room_id=rid,
            kind="math",
            status="waiting",
            challenger=player(c.uid),
            opponent=player(other),
        )
    elif "battleId" in p:
        if a.startswith("GET"):
            return dict(battle=visible(obj))
        if a.endswith("/answer"):
            require(
                obj["status"] == "active" and obj["expires_at"] > now(),
                "duel_tidak_aktif",
                409,
            )
            who = next(
                (k for k in ["challenger", "opponent"] if obj[k]["id"] == c.uid), None
            )
            require(who and who + "_answer" not in obj)
            obj[who + "_answer"] = string(str(b.get("answer")), 80)
            if all(k + "_answer" in obj for k in ["challenger", "opponent"]):
                obj["status"] = "done"
                winners = []
                for k in ["challenger", "opponent"]:
                    correct = obj[k + "_answer"] == obj["_solution"]
                    obj[k + "_score"] = int(correct) * 100
                    if correct:
                        winners.append(obj[k]["id"])
                obj["winner_id"] = winners[0] if len(winners) == 1 else None
        else:
            require(
                obj["status"] == "waiting"
                and c.uid
                == obj["challenger" if a.endswith("/cancel") else "opponent"]["id"]
            )
            if a.endswith("/accept"):
                import secrets

                x, y = secrets.randbelow(99) + 1, secrets.randbelow(99) + 1
                obj.update(
                    prompt=f"{x} × {y} = ?",
                    _solution=str(x * y),
                    status="active",
                    expires_at=now() + 600000,
                )
            else:
                obj["status"] = "cancelled" if a.endswith("/cancel") else "declined"
        c.save(obj)
    else:
        fail("aksi_tidak_dikenal", 404)
    c.emit(
        "battle",
        r,
        battle={k: v for k, v in visible(obj).items() if not k.endswith("_answer")},
        event=obj["status"],
    )
    return dict(battle=visible(obj))

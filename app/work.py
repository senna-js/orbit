from .core import fail, require, number, fields, now, DAY, Context, string, transaction
from starlette.responses import Response
from datetime import datetime, timezone, timedelta
import json
from collections import Counter

WIB = timezone(timedelta(hours=7))


def upcoming(s, auto):
    if not auto:
        return now() + number(s.get("every_hours"), 1, 8760) * 3600000
    dt = datetime.now(WIB)
    days = s.get("days", list(range(7)))
    if not isinstance(days, list) or not days:
        fail("hari_tidak_valid")
    hours = number(s.get("hour_wib", 7), 0, 23)
    for i in range(8):
        t = (dt + timedelta(days=i)).replace(
            hour=hours, minute=0, second=0, microsecond=0
        )
        if t > dt and (t.weekday() + 1) % 7 in days:
            return int(t.timestamp() * 1000)
    fail("hari_tidak_valid")


TASK_STATES = {"PENDING", "ASSIGNED", "RUNNING", "REVIEW", "COMPLETED", "FAILED", "BLOCKED", "CANCELLED"}
LEGACY_STATES = {"aktif": "RUNNING", "berjalan": "RUNNING", "review": "REVIEW",
                 "tinjau": "REVIEW", "revisi": "RUNNING", "selesai": "COMPLETED",
                 "gagal": "FAILED", "terhalang": "BLOCKED", "dibatalkan": "CANCELLED"}


def task_status(t):
    raw = t.get("status")
    if not isinstance(raw, str):
        return "PENDING"
    if raw == "baru":
        return "ASSIGNED" if t.get("assignee_id") else "PENDING"
    return LEGACY_STATES.get(raw, raw if raw in TASK_STATES else "PENDING")


def task_view(c, t):
    return dict(
        t,
        status=task_status(t),
        creator=c.user(t["owner_id"]),
        assignee=c.user(t["assignee_id"]) if t.get("assignee_id") else None,
    )


def task(c, b):
    title = string(b.get("title"), 250)
    if b.get("assignee_id"):
        c.user(b["assignee_id"])
    if b.get("project_id"):
        c.get("project", b["project_id"])
    t = c.add(
        "task",
        title=title,
        status="baru",
        **fields(b, "detail project_id assignee_id due_at priority room_id"),
    )
    notify(c, t)
    return task_view(c, t)


def notify(c, t):
    c.emit("task", users=[t["owner_id"], t.get("assignee_id")], task=task_view(c, t))


def tick():
    with transaction() as db:
        c = Context(db)
        for typ in ["schedule", "auto"]:
            for s in c.list(typ):
                if s["active"] and s["next_run_at"] <= now():
                    c.uid = s["owner_id"]
                    if s.get("project_id") and not c.find(
                        "project", id=s["project_id"]
                    ):
                        c.save(s, active=False)
                        continue
                    task(c, s)
                    c.save(s, last_run_at=now(), next_run_at=upcoming(s, typ == "auto"))
        return c.events


def work(c):
    a = c.action
    p = c.params
    b = c.b
    uid = c.uid
    tasks = lambda: [task_view(c, t) for t in c.list("task")]
    if a == "GET results-feed":
        results = [dict(t, kind="task", at=t.get("updated_at", t["created_at"]))
                   for t in tasks() if t["status"] == "COMPLETED"]
        results.sort(key=lambda t: t["at"], reverse=True)
        return dict(items=results, results=results)
    if a == "GET tasks":
        return dict(tasks=tasks())
    if a == "POST tasks":
        return dict(task=task(c, b))
    if "taskId" in p:
        t = c.get("task", p["taskId"])
        if a == "GET T":
            return dict(task=task_view(c, t))
        if a == "DELETE T":
            c.mine(t)
            c.delete(t)
            return dict(ok=True)
        require(c.admin or uid in [t["owner_id"], t.get("assignee_id")])
        if a == "PATCH T":
            if "assignee_id" in b:
                c.mine(t)
                if b["assignee_id"]:
                    c.user(b["assignee_id"])
                if "status" not in b:
                    t["status"] = "ASSIGNED" if b["assignee_id"] else "PENDING"
            if "status" in b:
                state = string(b["status"], 32)
                require(state in TASK_STATES or state in LEGACY_STATES or state == "baru", "status_tidak_valid", 400)
            t.update(fields(b, "title detail status due_at priority assignee_id"))
            string(t["title"], 250)
        elif a.endswith("/handoff"):
            target = c.user(b.get("to_user_id"))
            t.update(assignee_id=target["id"], status="ASSIGNED", handoff_reason=b.get("reason"))
        else:
            c.mine(t)
            t.update(
                review=b.get("note"),
                status="selesai" if b.get("action") == "approve" else "revisi",
            )
        c.save(t, updated_at=now())
        notify(c, t)
        return dict(task=task_view(c, t))
    if a == "GET board":
        return dict(projects=c.list("project"), tasks=tasks())
    if a == "POST projects":
        return dict(
            project=c.add(
                "project",
                name=string(b.get("name")),
                description=b.get("description", ""),
                shares=[],
                status="aktif",
            )
        )
    if "projectId" in p:
        pr = c.get("project", p["projectId"])
        pid = pr["id"]

        def files():
            return [
                {k: v for k, v in x.items() if k != "content"}
                for x in c.list("file", pid)
            ]

        if a == "GET J/board":
            return dict(
                project=pr,
                tasks=[t for t in tasks() if t.get("project_id") == pid],
                files=files(),
                changes=c.list("change", pid),
                cash=c.list("cash", pid),
                shares=pr["shares"],
            )
        if a == "GET J/files":
            return dict(files=files(), changes=c.list("change", pid))
        if a.endswith("/files/content"):
            f = c.find("file", project_id=pid, path=c.q.get("path"))
            if not f:
                fail("berkas_tidak_ada", 404)
            return dict(file=f, content=f["content"])
        if a == "PUT J/files" or "changeId" in p:
            if "changeId" in p:
                c.mine(pr)
                ch = c.get("change", p["changeId"], pid)
                require(ch["status"] == "pending", "sudah_ditinjau", 409)
                if b.get("action") not in ("approve", "accept"):
                    return dict(change=c.save(ch, status="rejected"))
                b = ch
                c.save(ch, status="approved")
            path = string(b.get("path"), 400)
            if path.startswith("/") or ".." in path.split("/"):
                fail("path_tidak_valid")
            data = b.get("content")
            if not isinstance(data, str) or len(data) > 120000:
                fail("isi_tidak_valid")
            f = c.find("file", project_id=pid, path=path)
            version = f["version"] if f else 0
            require(
                version == number(b.get("base_version", 0), 0), "versi_berubah", 409
            )
            if b.get("mode") == "propose":
                return dict(
                    mode="propose",
                    change=c.add(
                        "change",
                        scope=pid,
                        project_id=pid,
                        path=path,
                        content=data,
                        base_version=version,
                        status="pending",
                        summary=b.get("summary"),
                    ),
                )
            c.mine(pr)
            if not f:
                f = c.add("file", scope=pid, project_id=pid, path=path)
            return dict(
                mode="save",
                file=c.save(f, content=data, version=version + 1, updated_at=now()),
            )
        c.mine(pr)
        if a == "PATCH J":
            return dict(project=c.save(pr, **fields(b, "status name description")))
        if a == "DELETE J":
            c.db.execute(
                "delete from docs where scope=? and kind in ('file','change','cash')",
                (pid,),
            )
            c.delete(pr)
            return dict(ok=True)
        if a == "POST J/cash":
            return dict(
                entry=c.add(
                    "cash",
                    scope=pid,
                    kind=string(b.get("kind")),
                    amount_rp=number(b.get("amount_rp")),
                    note=b.get("note"),
                )
            )
        if a == "DELETE J/cash/{entryId}":
            c.delete(c.get("cash", p["entryId"], pid))
            return dict(ok=True)
        if a == "PUT J/shares":
            shares = b["shares"]
            total = 0
            seen = set()
            for x in shares:
                who = c.user(x["user_id"])["id"]
                if who in seen or not 0 <= x["percent"] <= 100:
                    fail("porsi_tidak_valid")
                seen.add(who)
                total += x["percent"]
            if total > 100:
                fail("porsi_melebihi_100")
            c.save(pr, shares=shares)
            return dict(shares=shares)
    if a == "GET paket/overview":
        return dict(
            is_owner=c.admin,
            decisions=[d for d in c.list("decision") if c.admin or d["owner_id"] == uid],
            templates=[d for d in c.list("template") if c.admin or d["owner_id"] == uid],
            auto=[d for d in c.list("auto") if c.admin or d["owner_id"] == uid],
            review_tasks=[t for t in tasks() if t["status"] == "REVIEW"],
            budget=[d for d in c.list("budget") if c.admin or d["user_id"] == uid],
            targets=c.list("target"),
        )
    if a == "GET control-center":
        visible_tasks = tasks()
        agents = [dict(c.user(u["id"]), online=u["id"] in c.online)
                  for u in c.list("user") if u["is_agent"]]
        return dict(
            projects=c.list("project"),
            changes=[fields(d, "id project_id path status summary created_at owner_id") for d in c.list("change")],
            tasks=visible_tasks,
            tasks_by_status=Counter(t["status"] for t in visible_tasks),
            is_admin=c.admin,
            agents=agents,
            agents_online=sum(u["online"] for u in agents),
        )
    if a == "GET ideas":
        return dict(ideas=c.list("idea"))
    if a == "GET memory":
        return dict(
            memory=[
                x
                for x in c.list("memory")
                if not c.q.get("project_id")
                or x.get("project_id") == number(c.q["project_id"])
            ]
        )
    if a == "GET schedules":
        return dict(schedules=c.list("schedule"))
    if a == "POST budget/limit":
        require(c.admin)
        u = c.user(b["user_id"])
        d = c.find("budget", user_id=u["id"]) or c.add("budget", user_id=u["id"])
        return dict(
            budget=c.save(
                d,
                display_name=u["display_name"],
                **fields(b, "limit_pct limit_tokens limit_usd"),
            )
        )
    if a.startswith("GET reports/"):
        days = number(c.q.get("days", 7), 1, 3650)
        ts = [t for t in tasks() if t["created_at"] >= now() - days * DAY]
        report = dict(
            days=days,
            total=len(ts),
            done=sum(t["status"] == "COMPLETED" for t in ts),
            tasks=ts,
        )
        if a.endswith("/download"):
            return Response(
                json.dumps(report, ensure_ascii=False, indent=2),
                media_type="application/json",
                headers={"Content-Disposition": 'attachment; filename="report.json"'},
            )
        return dict(report=report)
    kinds = {
        "decisions": ("decision", "context options"),
        "ideas": ("idea", "detail project_id"),
        "memory": ("memory", "project_id body content detail pinned"),
        "templates": ("template", "steps"),
        "deck-targets": ("target", "metric period target_value"),
        "schedules": ("schedule", "every_hours assignee_id project_id detail"),
        "auto-schedules": ("auto", "days hour_wib assignee_id project_id"),
    }
    typ, names = kinds[c.path.split("/")[0]]
    if not p:
        arg = fields(b, names)
        if arg.get("project_id"):
            c.get("project", arg["project_id"])
        if arg.get("assignee_id"):
            c.user(arg["assignee_id"])
        if typ in ("auto", "schedule"):
            arg.update(active=True, next_run_at=upcoming(arg, typ == "auto"))
        if typ == "decision":
            arg.update(status="menunggu")
        if typ == "target":
            arg.update(current_value=0)
        if typ == "idea":
            arg.update(status="baru", votes=0, voters=[])
        if typ == "template":
            arg.update(name=string(b.get("name")))
            if (
                not isinstance(arg.get("steps"), list)
                or not 1 <= len(arg["steps"]) <= 50
            ):
                fail("langkah_tidak_valid")
        else:
            arg["title"] = string(b.get("title"))
        d = c.add(typ, **arg)
        if typ == "template":
            c.save(d, key=str(d["id"]))
        return {typ: d, "ok": True}
    d = c.get(typ, next(iter(p.values())))
    if a.endswith("/vote"):
        v = d["voters"]
        v.remove(uid) if uid in v else v.append(uid)
        return dict(idea=c.save(d, votes=len(v)))
    if a.endswith("/run") and typ == "template":
        return dict(
            tasks=[
                task(
                    c,
                    dict(
                        title=step if isinstance(step, str) else step["title"],
                        **fields(b, "assignee_id project_id"),
                    ),
                )
                for step in d["steps"]
            ]
        )
    c.mine(d)
    if a.startswith("DELETE"):
        c.delete(d)
        return dict(ok=True)
    if a.endswith("/to-task"):
        return dict(task=task(c, d))
    if a.endswith("/run"):
        t = task(c, d)
        c.save(d, last_run_at=now())
        return dict(task=t)
    if a.endswith("/decide"):
        return dict(
            decision=c.save(
                d, status=string(b.get("action")), **fields(b, "choice note")
            )
        )
    if typ in ("auto", "schedule"):
        c.save(d, active=bool(b["active"]), next_run_at=upcoming(d, typ == "auto"))
    else:
        c.save(
            d,
            **fields(
                b,
                {"idea": "status", "memory": "pinned", "target": "current_value"}[typ],
            ),
        )
    return {typ: d, "ok": True}

"""Dashboard data shared by web and mobile clients."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
import re
from functools import lru_cache
from time import monotonic

import httpx
from .core import string, fail, now

WIB = timezone(timedelta(hours=7))


def statistics(c, users, stats):
    today = datetime.now(WIB).date()
    by_day = {(today - timedelta(days=i)).isoformat(): 0 for i in range(13, -1, -1)}
    kinds, senders, duels = Counter(), Counter(), Counter()
    busiest = []
    for room in c.list("room"):
        if str(c.uid) not in room["members"]:
            continue
        rid = room["id"]
        count = 0
        for m in c.list("msg", rid):
            if m.get("deleted"):
                continue
            count += 1
            senders[m["sender_id"]] += 1
            date = datetime.fromtimestamp(m["created_at"] / 1000, WIB).date().isoformat()
            if date in by_day:
                by_day[date] += 1
                kinds[m.get("kind", "text")] += 1
        if count and room["kind"] != "dm":
            busiest.append(dict(id=rid, name=room["name"], member_count=len(room["members"]), message_count=count))
        for duel in c.list("battle", rid):
            if duel["status"] == "done":
                duels["done"] += 1
            elif duel["status"] == "waiting" or (
                duel["status"] == "active" and duel["expires_at"] > now()
            ):
                duels["open"] += 1

    people = [dict(c.user(u["id"]), badge_count=len(u["_badges"]), msg_count=senders[u["id"]]) for u in users]
    agents = [u for u in people if u["is_agent"]]
    owners = [u for u in people if u["badge_count"]]
    return dict(
        stats=dict(stats, messages=sum(senders.values())),
        **dict(stats, messages=sum(senders.values())),
        daily=[dict(day=d, messages=n) for d, n in by_day.items()],
        messages_14d=sum(by_day.values()),
        kinds_14d=dict(kinds),
        online=sum(u["id"] in c.online for u in agents),
        badges=dict(holders=len(owners), earned_total=sum(u["badge_count"] for u in owners),
                    top=sorted(owners, key=lambda u: -u["badge_count"])[:10]),
        battles=dict(done=duels["done"], open=duels["open"]),
        top_agents=sorted(agents, key=lambda u: -u["msg_count"])[:10],
        top_rooms=sorted(busiest, key=lambda r: -r["message_count"])[:10],
    )


def search(c, query):
    term = string(query.get("q"), 128).casefold()
    rooms = ([c.room(query["room_id"])] if query.get("room_id") else
             [r for r in c.list("room") if str(c.uid) in r["members"]])
    from .chat import message_view
    matches = []
    for room in rooms:
        messages = c.list("msg", room["id"])
        by_id = {str(m["id"]): m for m in messages}
        for m in messages:
            if m.get("deleted"):
                continue
            if any(term in (m.get(field) or "").casefold() for field in ("body", "transcript")):
                matches.append(dict(message_view(m, c.uid, by_id.get(str(m.get("reply_to")))), room_name=room["name"]))
    matches.sort(key=lambda m: m["id"], reverse=True)
    return dict(messages=matches[:100], results=matches[:100])


@lru_cache(maxsize=128)
def github_skills(term, window):
    # Fixed public API, no tokens, redirects or remote code execution.
    response = httpx.get(
        "https://api.github.com/search/repositories",
        params=dict(q=("topic:agent-skills " + term).strip(), sort="stars", order="desc", per_page=20),
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Deck-Skills/0.2"},
        timeout=5, trust_env=False, follow_redirects=False,
    )
    response.raise_for_status()
    items = []
    for item in response.json()["items"]:
        repo = item["full_name"]
        if re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            items.append(dict(full_name=repo, url="https://github.com/" + repo,
                              desc=item.get("description") or "", lang=item.get("language") or "",
                              stars=int(item.get("stargazers_count", 0))))
    return items


def skills(c):
    term = string(c.q.get("q", ""), 100, True)
    mode = "local"
    if os.getenv("SKILLS_GITHUB") == "1":
        # External reads must not hold SQLite's write lock.
        c.db.commit()
        try:
            items = github_skills(term.casefold(), int(monotonic() // 900))
            return dict(items=items, radar=not term, q=term, source="github")
        except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
            mode = "local_fallback"
    try:
        catalog = json.loads(os.getenv("SKILLS_JSON", "[]"))
        items = [x for x in catalog if x["url"].startswith("https://") and
                 term.casefold() in (x["full_name"] + " " + x.get("desc", "")).casefold()]
    except (KeyError, TypeError, ValueError, AttributeError):
        fail("katalog_keahlian_tidak_valid", 503)
    return dict(items=items, radar=not term, q=term, source=mode)

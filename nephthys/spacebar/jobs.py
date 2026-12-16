import logging
import os
from datetime import datetime
from datetime import timedelta
from zoneinfo import ZoneInfo

from nephthys.spacebar import service as s
from nephthys.utils.env import env

zone = ZoneInfo(os.getenv("SUPPORT_TZ", "UTC"))
start = int(os.getenv("SUPPORT_START", "0"))
end = int(os.getenv("SUPPORT_END", "24"))
remind = timedelta(minutes=int(os.getenv("REMIND_MINUTES", "15")))
escalate = timedelta(minutes=int(os.getenv("ESCALATE_MINUTES", "60")))
follow = timedelta(hours=int(os.getenv("FOLLOWUP_HOURS", "48")))
stale = timedelta(hours=int(os.getenv("STALE_HOURS", "72")))
retention = int(os.getenv("RETENTION_DAYS", "90"))
categories = [
    "General",
    "Hackatime",
    "Projects",
    "Project Reviews",
    "Rewards",
    "Travel",
    "Visa",
    "Technical Support",
    "Bug Reports",
    "Other",
]


async def seed():
    async with s.pool().acquire() as db, db.transaction():
        binding = f"{s.public}:{s.private}"
        if await db.fetchval(
            "INSERT INTO support_event(event_key,action,body) VALUES('seed','seed',$1) ON CONFLICT DO NOTHING RETURNING event_key",
            binding,
        ):
            if await db.fetchval('SELECT EXISTS(SELECT FROM "Ticket")'):
                raise ValueError(
                    "Use a separate Spacebar database to protect existing tickets."
                )
            await db.executemany(
                'INSERT INTO "CategoryTag"(name,slug,description) VALUES($1,$2,$1) ON CONFLICT DO NOTHING',
                [(name, name.lower().replace(" ", "_")) for name in categories],
            )
        elif (
            await db.fetchval("SELECT body FROM support_event WHERE event_key='seed'")
            != binding
        ):
            raise ValueError("Spacebar database belongs to different channels.")


async def configure(scheduler):
    s.client.session = env.session
    auth = await s.client.auth_test()
    s.workspace_url = str(auth["url"]).rstrip("/") + "/"
    s.bot_id = str(auth["user_id"])
    for channel in (s.public, s.private):
        info = (await s.client.conversations_info(channel=channel))["channel"]
        if (
            not info
            or not info["is_member"]
            or bool(info["is_private"]) != (channel == s.private)
            or (channel == s.private and info.get("is_shared"))
        ):
            raise ValueError(
                "Invite the bot to a public help channel and a private, unshared helpers channel."
            )
    if retention < 1 or not (0 <= start < 24 and 0 <= end <= 24 and start != end):
        raise ValueError("Check support hours and retention")
    await seed()
    scheduler.add_job(tick, "interval", minutes=1, max_instances=1)
    if env.daily_summary:
        scheduler.add_job(
            summary, "cron", hour=int(os.getenv("SUMMARY_HOUR", "0")), timezone=zone
        )


def due(t, now):
    idle = now - t["lastMsgAt"]
    if idle >= stale:
        return "stale"
    if t["status"] == "PENDING" and idle >= follow and not t["reminded"]:
        return "followup"
    if t["unanswered"] and t["status"] != "ESCALATED":
        age = now - t["unanswered"]
        if age >= escalate:
            return "escalate"
        working = (
            start <= now.hour < end
            if start < end
            else now.hour >= start or now.hour < end
        )
        if working and age >= remind and not t["reminded"]:
            return "remind"


async def tick():
    db = s.pool()
    now = datetime.now(zone)
    for t in await db.fetch("""SELECT id,dirty,status,unanswered,"lastMsgAt",reminded,
       EXISTS(SELECT FROM support_event WHERE ticket=t.id AND outbound IS NOT NULL) queued
       FROM "Ticket" t WHERE dirty OR status NOT IN ('CLOSED','STALE')
       OR id IN (SELECT ticket FROM support_event WHERE outbound IS NOT NULL)"""):
        try:
            if t["dirty"]:
                await s.deliver(t["id"])
            elif t["queued"]:
                await s.flush(t["id"])
            if t["status"] not in s.terminal and (action := due(t, now)):
                await s.change(
                    t["id"],
                    f"{action}:{t['id']}:{t['lastMsgAt']}",
                    None,
                    action,
                    expected=(t["lastMsgAt"], t["status"], t["reminded"]),
                )
        except Exception as exc:  # noqa: BLE001 - isolate each delivery
            logging.warning(
                "Ticket %s scheduled delivery failed: %s", t["id"], type(exc).__name__
            )
    cutoff = now - timedelta(days=retention)
    await db.execute(
        """DELETE FROM "Ticket" WHERE status IN ('CLOSED','STALE') AND "lastMsgAt"<$1""",
        cutoff,
    )
    await db.execute(
        "DELETE FROM support_event WHERE ticket IS NULL AND action<>'seed' AND recorded<$1",
        cutoff,
    )
    await db.execute(
        """DELETE FROM "User" u WHERE NOT helper AND NOT admin AND "createdAt"<$1
    AND NOT EXISTS(SELECT FROM "Ticket" WHERE u.id IN ("assignedToId","openedById","closedById","reopenedById"))
    AND NOT EXISTS(SELECT FROM "CategoryTag" WHERE "createdById"=u.id)
    AND NOT EXISTS(SELECT FROM api_key WHERE user_id=u.id)
    AND NOT EXISTS(SELECT FROM support_event WHERE actor=u."slackId")""",
        cutoff,
    )


async def summary():
    db = s.pool()
    stats = await db.fetchrow("""SELECT count(*) total,count(*) FILTER(WHERE status NOT IN ('CLOSED','STALE')) active,
    count(*) FILTER(WHERE status='CLOSED') resolved,count(*) FILTER(WHERE "createdAt">now()-interval '24 hours') new,
    round(avg(extract(epoch FROM first_response-"createdAt")/60),1) response,
    round(avg(extract(epoch FROM "closedAt"-"createdAt")/60) FILTER(WHERE status='CLOSED'),1) resolution FROM "Ticket" """)
    lines = [
        f"Spacebar · {stats['new']} new in 24h · {stats['total']} retained · {stats['active']} open · {stats['resolved']} resolved",
        f"Average minutes to first reply: {stats['response'] if stats['response'] is not None else '—'} · resolution: {stats['resolution'] if stats['resolution'] is not None else '—'}",
    ]
    for name, sql in [
        (
            "Categories",
            """SELECT coalesce(c.name,'Uncategorized') label,count(*) n FROM "Ticket" t LEFT JOIN "CategoryTag" c ON t."categoryTagId"=c.id GROUP BY 1""",
        ),
        (
            "Handled by",
            """SELECT actor label,count(distinct ticket) n FROM support_event WHERE action IN ('answer','reply','resolve') GROUP BY 1""",
        ),
        (
            "Repeated questions",
            """SELECT min(title) label,count(*) n FROM "Ticket" WHERE question_key IS NOT NULL GROUP BY question_key HAVING count(*)>1""",
        ),
    ]:
        rows = await db.fetch(sql + " ORDER BY n DESC LIMIT 15")
        lines.append(
            name + " · " + (", ".join(f"{r['label']} ({r['n']})" for r in rows) or "—")
        )
    await s.client.chat_postMessage(
        channel=s.private,
        text="Spacebar daily support summary",
        blocks=[s.section(line) for line in lines],
    )

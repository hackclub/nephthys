from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict

from nephthys.database.tables import Ticket
from nephthys.database.tables import User
from nephthys.utils.old_tickets import get_unanswered_tickets
from nephthys.utils.ticket_methods import get_question_message_link


class LeaderboardEntry(TypedDict):
    user: User
    count: int


class OldestUnansweredTicket(TypedDict):
    id: int
    created_at: str
    age_minutes: float
    link: str


@dataclass
class OverallStatsResult:
    tickets_total: int
    tickets_open: int
    tickets_closed: int
    tickets_in_progress: int
    helpers_leaderboard: list[LeaderboardEntry]
    mean_hang_time_minutes_unresolved: float | None
    mean_hang_time_minutes_all: float | None
    mean_resolution_time_minutes: float | None
    oldest_unanswered_ticket: OldestUnansweredTicket | None

    def as_dict(self) -> dict:
        # Warning: Changing these keys will break the stats API
        # Note: These fields are documented for end users in api.md
        return {
            "tickets_total": self.tickets_total,
            "tickets_open": self.tickets_open,
            "tickets_closed": self.tickets_closed,
            "tickets_in_progress": self.tickets_in_progress,
            "helpers_leaderboard": [
                {
                    "id": entry["user"].id,
                    "slack_id": entry["user"].slack_id,
                    "count": entry["count"],
                }
                for entry in self.helpers_leaderboard
            ],
            "mean_hang_time_minutes_unresolved": self.mean_hang_time_minutes_unresolved,
            "mean_hang_time_minutes_all": self.mean_hang_time_minutes_all,
            "mean_resolution_time_minutes": self.mean_resolution_time_minutes,
            "oldest_unanswered_ticket": self.oldest_unanswered_ticket,
        }


OVERALL_STATS_SQL = """
SELECT
    COUNT(*)::int AS tickets_total,
    COUNT(*) FILTER (WHERE "status" = 'OPEN')::int AS tickets_open,
    COUNT(*) FILTER (WHERE "status" = 'CLOSED')::int AS tickets_closed,
    COUNT(*) FILTER (WHERE "status" = 'IN_PROGRESS')::int AS tickets_in_progress,
    CAST(
        AVG(EXTRACT(EPOCH FROM ("assignedAt" - "createdAt")) / 60.0)
        FILTER (WHERE "status" <> 'CLOSED' AND "assignedAt" IS NOT NULL)
        AS double precision
    ) AS mean_hang_time_minutes_unresolved,
    CAST(
        AVG(EXTRACT(EPOCH FROM ("assignedAt" - "createdAt")) / 60.0)
        FILTER (WHERE "assignedAt" IS NOT NULL)
        AS double precision
    ) AS mean_hang_time_minutes_all,
    CAST(
        AVG(EXTRACT(EPOCH FROM ("closedAt" - "createdAt")) / 60.0)
        FILTER (WHERE "closedAt" IS NOT NULL)
        AS double precision
    ) AS mean_resolution_time_minutes
FROM "Ticket"
"""

DAILY_STATS_SQL = """
WITH bounds AS (
    SELECT {}::timestamptz AS start_time, {}::timestamptz AS end_time
)
SELECT
    COUNT(*) FILTER (
        WHERE "createdAt" >= bounds.start_time
        AND "createdAt" < bounds.end_time
    )::int AS new_tickets_total,
    COUNT(*) FILTER (
        WHERE "createdAt" >= bounds.start_time
        AND "createdAt" < bounds.end_time
        AND "status" = 'CLOSED'
    )::int AS new_tickets_now_closed,
    COUNT(*) FILTER (
        WHERE "createdAt" >= bounds.start_time
        AND "createdAt" < bounds.end_time
        AND "status" = 'OPEN'
    )::int AS new_tickets_still_open,
    COUNT(*) FILTER (
        WHERE "createdAt" >= bounds.start_time
        AND "createdAt" < bounds.end_time
        AND "status" = 'IN_PROGRESS'
    )::int AS new_tickets_in_progress,
    COUNT(*) FILTER (
        WHERE "status" = 'CLOSED'
        AND "closedAt" IS NOT NULL
        AND "closedAt" >= bounds.start_time
        AND "closedAt" < bounds.end_time
    )::int AS closed_today,
    COUNT(*) FILTER (
        WHERE "status" = 'CLOSED'
        AND "closedAt" IS NOT NULL
        AND "closedAt" >= bounds.start_time
        AND "closedAt" < bounds.end_time
        AND "createdAt" >= bounds.start_time
        AND "createdAt" < bounds.end_time
    )::int AS closed_today_from_today,
    COUNT(*) FILTER (
        WHERE "assignedAt" IS NOT NULL
        AND "assignedAt" >= bounds.start_time
        AND "assignedAt" < bounds.end_time
        AND "status" = 'IN_PROGRESS'
    )::int AS assigned_today_in_progress,
    CAST(
        AVG(EXTRACT(EPOCH FROM ("assignedAt" - "createdAt")) / 60.0)
        FILTER (
            WHERE "createdAt" >= bounds.start_time
            AND "createdAt" < bounds.end_time
            AND "status" <> 'CLOSED'
            AND "assignedAt" IS NOT NULL
        )
        AS double precision
    ) AS mean_hang_time_minutes_unresolved,
    CAST(
        AVG(EXTRACT(EPOCH FROM ("assignedAt" - "createdAt")) / 60.0)
        FILTER (
            WHERE "createdAt" >= bounds.start_time
            AND "createdAt" < bounds.end_time
            AND "assignedAt" IS NOT NULL
        )
        AS double precision
    ) AS mean_hang_time_minutes_all,
    CAST(
        AVG(EXTRACT(EPOCH FROM ("closedAt" - "createdAt")) / 60.0)
        FILTER (
            WHERE "createdAt" >= bounds.start_time
            AND "createdAt" < bounds.end_time
            AND "closedAt" IS NOT NULL
        )
        AS double precision
    ) AS mean_resolution_time_minutes
FROM "Ticket"
CROSS JOIN bounds
"""

CLOSED_COUNTS_SQL = """
SELECT "closedById" AS user_id, COUNT(*)::int AS count
FROM "Ticket"
WHERE "closedById" IS NOT NULL
GROUP BY "closedById"
"""

DAILY_CLOSED_COUNTS_SQL = """
SELECT "closedById" AS user_id, COUNT(*)::int AS count
FROM "Ticket"
WHERE "closedById" IS NOT NULL
    AND "closedAt" >= {}::timestamptz
    AND "closedAt" < {}::timestamptz
GROUP BY "closedById"
"""


def _leaderboard_from_counts(
    rows: list[dict], helpers: list[User]
) -> list[LeaderboardEntry]:
    counts_by_id = {row["user_id"]: int(row["count"]) for row in rows}
    leaderboard: list[LeaderboardEntry] = [
        {"user": user, "count": counts_by_id[user.id]}
        for user in helpers
        if counts_by_id.get(user.id, 0) > 0
    ]
    leaderboard.sort(key=lambda entry: entry["count"], reverse=True)
    return leaderboard


def _optional_float(value: float | int | None) -> float | None:
    return float(value) if value is not None else None


@dataclass
class DailyStatsResult:
    """Processed statistics for a time interval
    (usually 24h but doesn't have to be)"""

    new_tickets_total: int
    new_tickets_now_closed: int
    new_tickets_still_open: int
    new_tickets_in_progress: int
    closed_today: int
    closed_today_from_today: int
    assigned_today_in_progress: int
    helpers_leaderboard: list[LeaderboardEntry]
    # Mean time to response for tickets created today and currently in-progress
    mean_hang_time_minutes_unresolved: float | None
    # Mean time to response for all tickets created today
    mean_hang_time_minutes_all: float | None
    # Mean time to resolution for tickets created today
    mean_resolution_time_minutes: float | None

    def as_dict(self) -> dict:
        # Warning: Changing these keys will break the stats API
        # Note: These fields are documented for end users in api.md
        return {
            "new_tickets_total": self.new_tickets_total,
            "new_tickets_now_closed": self.new_tickets_now_closed,
            "new_tickets_still_open": self.new_tickets_still_open,
            "new_tickets_in_progress": self.new_tickets_in_progress,
            "closed_today": self.closed_today,
            "closed_today_from_today": self.closed_today_from_today,
            "assigned_today_in_progress": self.assigned_today_in_progress,
            "helpers_leaderboard": [
                {
                    "id": entry["user"].id,
                    "slack_id": entry["user"].slack_id,
                    "count": entry["count"],
                }
                for entry in self.helpers_leaderboard
            ],
            "mean_hang_time_minutes_unresolved": self.mean_hang_time_minutes_unresolved,
            "mean_hang_time_minutes_all": self.mean_hang_time_minutes_all,
            "mean_resolution_time_minutes": self.mean_resolution_time_minutes,
        }


async def calculate_overall_stats() -> OverallStatsResult:
    rows = await Ticket.raw(OVERALL_STATS_SQL)
    overall = rows[0]

    helpers = await User.objects().where(User.helper.eq(True))
    if helpers:
        closed_rows = await Ticket.raw(CLOSED_COUNTS_SQL)
        helpers_leaderboard = _leaderboard_from_counts(closed_rows, helpers)
    else:
        helpers_leaderboard = []

    oldest_unanswered_tickets = await get_unanswered_tickets(limit=1)
    oldest_unanswered_ticket = (
        oldest_unanswered_tickets[0] if oldest_unanswered_tickets else None
    )
    now = datetime.now().astimezone()
    oldest_unanswered_ticket_info = (
        OldestUnansweredTicket(
            id=oldest_unanswered_ticket.id,
            created_at=oldest_unanswered_ticket.created_at.isoformat(),
            age_minutes=(now - oldest_unanswered_ticket.created_at).total_seconds()
            / 60,
            link=get_question_message_link(oldest_unanswered_ticket),
        )
        if oldest_unanswered_ticket
        else None
    )

    return OverallStatsResult(
        tickets_total=int(overall["tickets_total"]),
        tickets_open=int(overall["tickets_open"]),
        tickets_closed=int(overall["tickets_closed"]),
        tickets_in_progress=int(overall["tickets_in_progress"]),
        helpers_leaderboard=helpers_leaderboard,
        mean_hang_time_minutes_unresolved=_optional_float(
            overall["mean_hang_time_minutes_unresolved"]
        ),
        mean_hang_time_minutes_all=_optional_float(
            overall["mean_hang_time_minutes_all"]
        ),
        mean_resolution_time_minutes=_optional_float(
            overall["mean_resolution_time_minutes"]
        ),
        oldest_unanswered_ticket=oldest_unanswered_ticket_info,
    )


async def calculate_daily_stats(
    start_time: datetime, end_time: datetime
) -> DailyStatsResult:
    rows = await Ticket.raw(DAILY_STATS_SQL, start_time, end_time)
    daily = rows[0]

    helpers = await User.objects().where(User.helper.eq(True))
    if helpers:
        closed_rows = await Ticket.raw(DAILY_CLOSED_COUNTS_SQL, start_time, end_time)
        helpers_leaderboard = _leaderboard_from_counts(closed_rows, helpers)
    else:
        helpers_leaderboard = []

    return DailyStatsResult(
        closed_today=int(daily["closed_today"]),
        closed_today_from_today=int(daily["closed_today_from_today"]),
        assigned_today_in_progress=int(daily["assigned_today_in_progress"]),
        helpers_leaderboard=helpers_leaderboard,
        new_tickets_total=int(daily["new_tickets_total"]),
        new_tickets_now_closed=int(daily["new_tickets_now_closed"]),
        new_tickets_in_progress=int(daily["new_tickets_in_progress"]),
        new_tickets_still_open=int(daily["new_tickets_still_open"]),
        mean_hang_time_minutes_unresolved=_optional_float(
            daily["mean_hang_time_minutes_unresolved"]
        ),
        mean_hang_time_minutes_all=_optional_float(daily["mean_hang_time_minutes_all"]),
        mean_resolution_time_minutes=_optional_float(
            daily["mean_resolution_time_minutes"]
        ),
    )

from dataclasses import dataclass
from datetime import datetime
from typing import cast
from typing import TypedDict

from piccolo.columns import Column
from piccolo.columns import DoublePrecision
from piccolo.custom_types import Combinable
from piccolo.query.functions import Avg
from piccolo.query.functions import Case
from piccolo.query.functions import Cast
from piccolo.query.functions import Count
from piccolo.query.functions import Extract
from piccolo.query.functions import When
from piccolo.querystring import QueryString

from nephthys.database.enums import TicketStatus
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


def in_range(column: Column, start: datetime, end: datetime) -> Combinable:
    return (column >= start) & (column < end)


def minutes_between(end: Column, start: Column) -> QueryString:
    # Piccolo can't subtract two timestamp columns directly, so use its
    # composable expression class for the interval and native Extract for epoch.
    return Extract(QueryString("{} - {}", end, start), "epoch") / 60.0


def count_if(condition: Combinable, alias: str) -> QueryString:
    # Count's type signature only allows a Column, but it accepts any
    # QueryString at runtime, including a Case expression.
    case = cast(Column, Case(When(condition, then=1)))
    return Count(case).as_alias(alias)


def avg_if(expression: QueryString, condition: Combinable, alias: str) -> QueryString:
    return Cast(
        Avg(Case(When(condition, then=expression))), DoublePrecision()
    ).as_alias(alias)


async def helpers_leaderboard(
    closed_conditions: Combinable | None = None,
) -> list[LeaderboardEntry]:
    helpers = await User.objects().where(User.helper.eq(True))
    if not helpers:
        return []

    conditions = Ticket.closed_by.is_not_null()
    if closed_conditions is not None:
        conditions = conditions & closed_conditions

    closed_rows = await (
        Ticket.select(Ticket.closed_by.as_alias("user_id"), Count().as_alias("count"))
        .where(conditions)
        .group_by(Ticket.closed_by)
    )
    counts_by_id = {row["user_id"]: int(row["count"]) for row in closed_rows}
    leaderboard: list[LeaderboardEntry] = [
        {"user": user, "count": counts_by_id[user.id]}
        for user in helpers
        if counts_by_id.get(user.id, 0) > 0
    ]
    leaderboard.sort(key=lambda entry: entry["count"], reverse=True)
    return leaderboard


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
    hang_minutes = minutes_between(Ticket.assigned_at, Ticket.created_at)
    resolution_minutes = minutes_between(Ticket.closed_at, Ticket.created_at)

    rows = await Ticket.select(
        Count().as_alias("tickets_total"),
        count_if(Ticket.status == TicketStatus.OPEN, "tickets_open"),
        count_if(Ticket.status == TicketStatus.CLOSED, "tickets_closed"),
        count_if(Ticket.status == TicketStatus.IN_PROGRESS, "tickets_in_progress"),
        avg_if(
            hang_minutes,
            (Ticket.status != TicketStatus.CLOSED) & Ticket.assigned_at.is_not_null(),
            "mean_hang_time_minutes_unresolved",
        ),
        avg_if(
            hang_minutes,
            Ticket.assigned_at.is_not_null(),
            "mean_hang_time_minutes_all",
        ),
        avg_if(
            resolution_minutes,
            Ticket.closed_at.is_not_null(),
            "mean_resolution_time_minutes",
        ),
    )
    overall = rows[0]

    leaderboard = await helpers_leaderboard()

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
        helpers_leaderboard=leaderboard,
        mean_hang_time_minutes_unresolved=overall["mean_hang_time_minutes_unresolved"],
        mean_hang_time_minutes_all=overall["mean_hang_time_minutes_all"],
        mean_resolution_time_minutes=overall["mean_resolution_time_minutes"],
        oldest_unanswered_ticket=oldest_unanswered_ticket_info,
    )


async def calculate_daily_stats(
    start_time: datetime, end_time: datetime
) -> DailyStatsResult:
    created_in_range = in_range(Ticket.created_at, start_time, end_time)
    closed_in_range = in_range(Ticket.closed_at, start_time, end_time)
    assigned_in_range = in_range(Ticket.assigned_at, start_time, end_time)
    hang_minutes = minutes_between(Ticket.assigned_at, Ticket.created_at)
    resolution_minutes = minutes_between(Ticket.closed_at, Ticket.created_at)

    closed_today = (
        (Ticket.status == TicketStatus.CLOSED)
        & Ticket.closed_at.is_not_null()
        & closed_in_range
    )

    rows = await Ticket.select(
        count_if(created_in_range, "new_tickets_total"),
        count_if(
            created_in_range & (Ticket.status == TicketStatus.CLOSED),
            "new_tickets_now_closed",
        ),
        count_if(
            created_in_range & (Ticket.status == TicketStatus.OPEN),
            "new_tickets_still_open",
        ),
        count_if(
            created_in_range & (Ticket.status == TicketStatus.IN_PROGRESS),
            "new_tickets_in_progress",
        ),
        count_if(closed_today, "closed_today"),
        count_if(
            closed_today & created_in_range,
            "closed_today_from_today",
        ),
        count_if(
            Ticket.assigned_at.is_not_null()
            & assigned_in_range
            & (Ticket.status == TicketStatus.IN_PROGRESS),
            "assigned_today_in_progress",
        ),
        avg_if(
            hang_minutes,
            created_in_range
            & (Ticket.status != TicketStatus.CLOSED)
            & Ticket.assigned_at.is_not_null(),
            "mean_hang_time_minutes_unresolved",
        ),
        avg_if(
            hang_minutes,
            created_in_range & Ticket.assigned_at.is_not_null(),
            "mean_hang_time_minutes_all",
        ),
        avg_if(
            resolution_minutes,
            created_in_range & Ticket.closed_at.is_not_null(),
            "mean_resolution_time_minutes",
        ),
    )
    daily = rows[0]

    leaderboard = await helpers_leaderboard(closed_in_range)

    return DailyStatsResult(
        closed_today=int(daily["closed_today"]),
        closed_today_from_today=int(daily["closed_today_from_today"]),
        assigned_today_in_progress=int(daily["assigned_today_in_progress"]),
        helpers_leaderboard=leaderboard,
        new_tickets_total=int(daily["new_tickets_total"]),
        new_tickets_now_closed=int(daily["new_tickets_now_closed"]),
        new_tickets_in_progress=int(daily["new_tickets_in_progress"]),
        new_tickets_still_open=int(daily["new_tickets_still_open"]),
        mean_hang_time_minutes_unresolved=daily["mean_hang_time_minutes_unresolved"],
        mean_hang_time_minutes_all=daily["mean_hang_time_minutes_all"],
        mean_resolution_time_minutes=daily["mean_resolution_time_minutes"],
    )

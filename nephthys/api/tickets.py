from datetime import datetime

from starlette.requests import Request
from starlette.responses import JSONResponse

from nephthys.api.auth import authenticate_request
from nephthys.api.ticket import ticket_to_json
from nephthys.database.enums import TicketStatus
from nephthys.database.tables import TeamTag
from nephthys.database.tables import Ticket


async def tickets_list(req: Request):
    include_description = await authenticate_request(req)

    filter_status = req.query_params.get("status")
    if filter_status:
        try:
            filter_status = TicketStatus(filter_status.upper())
        except ValueError:
            return JSONResponse(
                {"error": f"Invalid status parameter: {filter_status}"}, status_code=400
            )
    filter_created_after = req.query_params.get("since") or req.query_params.get(
        "after"
    )
    if filter_created_after:
        try:
            filter_created_after = datetime.fromisoformat(filter_created_after)
        except ValueError:
            msg = f"created_after parameter is not a valid ISO datetime: {filter_created_after}"
            return JSONResponse({"error": msg}, status_code=400)
    filter_created_before = req.query_params.get("until") or req.query_params.get(
        "before"
    )
    if filter_created_before:
        try:
            filter_created_before = datetime.fromisoformat(filter_created_before)
        except ValueError:
            msg = f"created_before parameter is not a valid ISO datetime: {filter_created_before}"
            return JSONResponse({"error": msg}, status_code=400)

    if (
        (not filter_status or filter_status == TicketStatus.CLOSED)
        and not filter_created_after
        and not filter_created_before
    ):
        # Prevent returning a massive number of tickets by default
        # If they want them, they should set a big date range explicitly
        # (that may also be disallowed in the future if it impacts performance too much)
        msg = "Provided filters are too broad"
        tip = "Please provide a ?since= or ?until= parameter, or filter by ?status=open or ?status=in_progress"
        return JSONResponse({"error": msg, "tip": tip}, status_code=400)

    columns = [
        Ticket.id,
        Ticket.title,
        Ticket.status,
        Ticket.msg_ts,
        Ticket.created_at,
        Ticket.closed_at,
        Ticket.opened_by.id,
        Ticket.opened_by.slack_id,
        Ticket.opened_by.username,
        Ticket.closed_by.id,
        Ticket.closed_by.slack_id,
        Ticket.closed_by.username,
        Ticket.assigned_to.id,
        Ticket.assigned_to.slack_id,
        Ticket.assigned_to.username,
        Ticket.reopened_by.id,
        Ticket.reopened_by.slack_id,
        Ticket.reopened_by.username,
        Ticket.category_tag.slug,
        Ticket.team_tags(TeamTag.name),
    ]
    if include_description:
        columns.append(Ticket.description)

    query = Ticket.select(*columns).output(nested=True)

    if filter_status:
        query = query.where(Ticket.status == filter_status)
    if filter_created_after:
        query = query.where(Ticket.created_at >= filter_created_after)
    if filter_created_before:
        query = query.where(Ticket.created_at <= filter_created_before)

    tickets = await query.order_by(Ticket.created_at, Ticket.id)

    return JSONResponse(
        [ticket_to_json(t, include_description=include_description) for t in tickets]
    )

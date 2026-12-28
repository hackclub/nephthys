from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute
from starlette.routing import Mount
from starlette.routing import Route

from nephthys.utils.env import env


async def lobby_fallback(req: Request):
    SORRY = "Lobby is not available!\n\nThe maintainer of this Nephthys instance needs to set up HCA integration for the lobby and API keys to work. Sorry!"
    return Response(SORRY, status_code=501)


async def hca_not_configured(req: Request):
    return Response(
        "Hack Club Auth integration is not configured on this Nephthys instance",
        status_code=500,
    )


def lobby_routes() -> list[BaseRoute]:
    if not env.hca:
        return [
            Route(path="/lobby", endpoint=lobby_fallback, methods=["GET"]),
            Route(path="/oauth/callback", endpoint=hca_not_configured, methods=["GET"]),
        ]

    from nephthys.api.lobby.hack_club_auth import authorize
    from nephthys.api.lobby.hack_club_auth import log_in
    from nephthys.api.lobby.hack_club_auth import log_out
    from nephthys.api.lobby.lobby import api_keys
    from nephthys.api.lobby.lobby import create_api_key
    from nephthys.api.lobby.lobby import delete_api_key
    from nephthys.api.lobby.lobby import lobby

    return [
        Route(path="/oauth/callback", endpoint=authorize, methods=["GET"]),
        Mount(
            "/lobby",
            routes=[
                Route(path="/", endpoint=lobby, methods=["GET"]),
                Route(path="/login", endpoint=log_in, methods=["GET"]),
                Route(path="/logout", endpoint=log_out, methods=["GET"]),
                Route(path="/api_keys", endpoint=api_keys, methods=["GET"]),
                Route(
                    path="/api_keys/create", endpoint=create_api_key, methods=["POST"]
                ),
                Route(
                    path="/api_keys/{id}", endpoint=delete_api_key, methods=["DELETE"]
                ),
            ],
        ),
    ]

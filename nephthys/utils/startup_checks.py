"""Checks run once on startup, so that misconfiguration shows up straight away
instead of as a Bolt error the first time the bot needs something.

Only invalid Slack tokens stop startup. Everything else is logged, so that a
deployment which currently works keeps working.
"""

import logging

from openai import AuthenticationError
from openai import PermissionDeniedError
from slack_sdk.errors import SlackApiError

from nephthys.utils.ai import ai_client
from nephthys.utils.env import env


async def run_startup_checks():
    bot_user_id = await check_token("SLACK_BOT_TOKEN", env.slack_bot_token)
    user_id = await check_token("SLACK_USER_TOKEN", env.slack_user_token)
    await check_user_token_is_admin()
    await check_channel_membership("The bot", bot_user_id)
    await check_channel_membership("The user token's account", user_id)
    await check_ai_api_key()


async def check_token(name: str, token: str) -> str:
    """Returns the user ID the token belongs to, or raises if Slack rejects it."""
    try:
        identity = await env.slack_client.auth_test(token=token)
    except SlackApiError as e:
        raise RuntimeError(
            f"{name} failed Slack's auth.test: {e.response.get('error')}"
        ) from e
    return str(identity["user_id"])


async def check_user_token_is_admin():
    try:
        if not await env.workspace_admin_available():
            logging.warning(
                "SLACK_USER_TOKEN does not belong to a workspace admin, so some message deletion features won't be fully available"
            )
    except Exception:
        logging.warning(
            "Couldn't check whether SLACK_USER_TOKEN belongs to a workspace admin",
            exc_info=True,
        )


async def get_channel_ids(user_id: str) -> set[str]:
    """Lists the channels a user is in, as far as the bot token can see them."""
    channel_ids = set()
    cursor = None
    while True:
        response = await env.slack_client.users_conversations(
            user=user_id,
            types="public_channel,private_channel",
            exclude_archived=True,
            limit=999,
            cursor=cursor,
        )
        channel_ids.update(channel["id"] for channel in response.get("channels", []))
        cursor = response.get("response_metadata", {}).get("next_cursor")
        if not cursor:
            return channel_ids


async def check_channel_membership(who: str, user_id: str):
    channels = {
        "SLACK_HELP_CHANNEL": env.slack_help_channel,
        "SLACK_TICKET_CHANNEL": env.slack_ticket_channel,
        "SLACK_BTS_CHANNEL": env.slack_bts_channel,
        "SLACK_HEARTBEAT_CHANNEL": env.slack_heartbeat_channel,
    }
    try:
        joined = await get_channel_ids(user_id)
    except Exception:
        logging.warning(f"Couldn't list the channels for {user_id}", exc_info=True)
        return

    for name, channel_id in channels.items():
        # The heartbeat channel is optional
        if channel_id and channel_id not in joined:
            logging.error(
                f"{who} ({user_id}) doesn't appear to be in {name} ({channel_id}). Add it to the channel, or check the channel ID."
            )


async def check_ai_api_key():
    if not ai_client:
        return
    try:
        await ai_client.check_api_key()
    except (AuthenticationError, PermissionDeniedError) as e:
        logging.error(f"The AI provider rejected the API key: {e}")
    except Exception:
        logging.warning("Couldn't check the AI API key", exc_info=True)

# Spacebar Help Bot

Spacebar turns questions in `#spacebar-help` into tickets in a private `#spacebar-helpers` channel. Participants and helpers can keep talking in the original thread. Only the **Quick reply → Send publicly** action copies a helper's answer from the private channel. Ordinary private conversations stay there.

This project builds on [Hack Club Nephthys](https://github.com/hackclub/nephthys). The original [MIT license](LICENSE) and attribution remain in place. The Python package, CLI and Piccolo app still use the name `nephthys`. Other programs retain their [original workflow](docs/nephthys.md). The supplied environment templates and Slack manifest target Spacebar.

## Set up Slack

1. Create the public help channel and a **private, unshared** helpers channel. Copy the IDs from each channel's details. Use separate channels and an app for local testing.
2. In [Slack's app dashboard](https://api.slack.com/apps), choose **Create New App → From a manifest**. Select the workspace. Copy [manifest.yml](manifest.yml) and replace both placeholder URLs with your HTTPS origin followed by `/slack/events`. For local Socket Mode, enable `socket_mode_enabled` and omit both `request_url` fields from the manifest copy.
3. Enable the App Home tab and interactivity. The manifest subscribes to `message.channels`, `message.groups`, `app_home_opened` and `member_left_channel`. Bot scopes are `channels:history`, `channels:read`, `groups:history`, `groups:read`, `chat:write`, `reactions:write`, `users:read` and `chat:write.customize`. Private message events enable thread commands. No user token is needed.
4. Install the app when authorized. Reinstall after scope changes. Copy the bot token from OAuth & Permissions and signing secret from Basic Information into your local environment. For Socket Mode create an app-level token with `connections:write`.
5. Invite the bot to both channels. Add trusted helpers to the private channel. Membership grants helper rights. Removing a member revokes them. The bot checks membership again for commands, actions and submissions. List administrator Slack user IDs in `SPACEBAR_ADMINS` as well. Membership is required even for admins.
6. In HTTP mode, start the server and verify both Slack request URLs. Bolt validates signed HTTP requests. Use a public HTTPS tunnel for local HTTP development or use Socket Mode without a tunnel. Avoid inviting the bot to unrelated channels.

## Local setup

Use Python 3.13, [uv](https://docs.astral.sh/uv/), and PostgreSQL 14 or newer with a role that can create tables and types. Use a dedicated database per channel pair. Spacebar binds the database to the two channel IDs on first startup and refuses to take over existing unbound tickets.

```sh
uv sync --locked
createdb spacebar
cp -n .env.example .env
```

Fill in `.env` before starting. Keep it out of version control. The default DSN assumes local PostgreSQL access as your current user. For another server set a full PostgreSQL connection URI.

| Variable | Meaning |
| --- | --- |
| `PROGRAM` | Use `spacebar` to select these handlers and disable the legacy HTTP ticket and stats routes. |
| `DATABASE_URL` | Dedicated PostgreSQL DSN. |
| `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET` | Required Slack credentials. |
| `SLACK_HELP_CHANNEL`, `SLACK_TICKET_CHANNEL` | Public and private channel IDs respectively. |
| `SLACK_APP_TOKEN` | Local Socket Mode only. Leave empty for HTTP. |
| `SPACEBAR_ADMINS` | Comma-separated user IDs for category management and releasing other helpers’ tickets. |
| `SPACEBAR_FAQ` | Approved plain-text FAQ or link. Keep it short and free of secrets. |
| `SPACEBAR_FAQ_PREVIEW` | Optional approved excerpt shown below the FAQ link. Slack also receives a request to preview the link. Canvas access and workspace settings can affect the native preview. |
| `AI_API_KEY` | Optional [Hack Club AI key](https://ai.hackclub.com/keys). Store only in the runtime environment. |
| `AI_BASE_URL` | Defaults to `https://ai.hackclub.com/proxy/v1`. |
| `AI_MODEL` | Defaults to `google/gemini-2.5-flash` for all AI features. |
| `SUPPORT_TZ`, `SUPPORT_START`, `SUPPORT_END` | IANA timezone and integer local hours, inclusive start and exclusive end. Defaults to 0–24 UTC. Overnight windows are supported. |
| `REMIND_MINUTES`, `ESCALATE_MINUTES` | Unanswered reminder after 15 elapsed minutes during support hours and escalation after 60 elapsed minutes at any hour. Claiming alone does not count as answering. |
| `FOLLOWUP_HOURS`, `STALE_HOURS` | Public follow-up after 48 hours pending and stale after 72 hours inactive. |
| `DAILY_SUMMARY`, `SUMMARY_HOUR` | Enable private daily report and choose an hour from 0 to 23 in the support timezone. |
| `RETENTION_DAYS` | Positive number of days to keep inactive resolved or stale tickets. Defaults to 90. |
| `ENVIRONMENT`, `BASE_URL`, `PORT` | Set the runtime mode, origin and listening port. Defaults in the example suit local development. |

```sh
uv run --env-file .env piccolo migrations forwards nephthys --trace
uv run --env-file .env nephthys
```

Check `/health` for Slack and PostgreSQL connectivity. Ask a test question, check for one private card, claim it, try a private note, send an explicit reply, resolve it and reply as the author to verify reopening.

## Using tickets

Top-level participant questions create tickets. The bot acknowledges the question in its thread with the ticket number, configured `SPACEBAR_FAQ` text or link and a **Resolve** button. The original question gets `:cat-think:` while unresolved and a checkmark when resolved. Existing installations must add any missing bot scopes, including `reactions:write`, `users:read` and `chat:write.customize`, then reinstall the app. Keep Socket Mode enabled if already in use. The private card shows the ticket number, author, title, question preview, assignment, status, category and link to the full thread. The first helper reply claims an unassigned ticket. Concurrent claims are serialized. An author reply reopens a retained resolved or stale ticket. The card updates in place.

The ticket author and helpers can resolve or reopen from the public thread. **Reply in thread** opens the original question so the helper can send a native message with their own Slack profile. **Quick reply** opens a modal in the private channel. Choosing **Send publicly** lets the app use the submitting helper’s Slack display name and profile picture for that message. Slack may still show an app badge. When the profile is unavailable, the post identifies the helper with a mention. The overflow menu holds category, escalation, waiting and AI tools. Closing a ticket adds a new thread reply naming the resolver with a **Reopen ticket** button. Reopening by button, command or author reply adds a new notice with **Resolve**. The original acknowledgment and FAQ stay unchanged. Ordinary private notes are never forwarded.

When AI is configured, new questions can receive a labeled public AI suggestion after acknowledgment. This response is automatic and separate from private drafts. The author can choose **Resolve** or **I still need help**. The latter escalates the ticket privately. An AI reply leaves the ticket open and does not count as a human response. A helper can reply at any time. The bot skips sensitive input, provider failures and uncertain answers. Supply approved FAQ text for program facts. A link by itself is not fetched.

Use commands in a public question thread or its private ticket thread. Public commands remain visible to other channel members. Run sensitive commands privately.

| Who | Commands |
| --- | --- |
| Everyone | `?help`, `?faq`, `?status`, `?resolve`, `?reopen` on your own question |
| Helpers | `?claim`, `?unclaim` your ticket, `?assign @helper`, `?tag Project Reviews`, `?status` |
| Helpers | `?pending` to wait for the participant, `?escalate`, `?resolve`, `?reopen` |
| Admins in the private channel | `?addcategory Hardware`, `?renamecategory Hardware \| Devices`, `?removecategory Devices` |

The first start seeds General, Hackatime, Projects, Project Reviews, Rewards, Travel, Visa, Technical Support, Bug Reports and Other. General is reserved as the fallback. Removing a category leaves its tickets uncategorized. The category picker lists up to 100 names. Use `?tag` for any additional names.

App Home shows helpers up to ten tickets per queue and personal totals. The daily summary includes new tickets in the previous 24 hours, totals over retained records, average response and resolution times, and the leading categories, helpers and repeated questions.

## AI and data handling

Set `AI_API_KEY` only for deployments that comply with [Hack Club AI rules](https://docs.ai.hackclub.com/guide/rules.html). Access is for teens 18 and under. Do not use the bot to give others unrestricted AI access. Leave the key blank if eligibility is uncertain. Remove old OpenRouter settings and restart the bot after changing the environment.

The OpenAI SDK sends bearer-authenticated chat completions to Hack Club AI for titles, category selection, public AI suggestions, private summaries and private drafts. Check the [model catalog](https://ai.hackclub.com/proxy/v1/models) before enabling AI. The requested Gemini model was absent at implementation time. Set `AI_MODEL` to a supported ID if needed. No alternate provider is selected automatically.

Without a key, during outages or when a model is unavailable, tickets use the opening words and General for missing results. The bot validates category names against the database. Rate limits pause AI calls for the numeric Retry-After interval or 60 seconds by default. Helpers can still reply and manage tickets manually. Similar tickets are flagged using normalized question matches and title similarity, including AI-generated titles. They are never merged automatically.

**Suggest** and **Summarize** show private results to the requesting helper. Review the output against approved information, then copy and edit any answer in **Quick reply** before sending. Summaries use the opening question and up to 40 recent recorded participant and helper replies, with input limits. No private channel discussions are included. Text filters skip likely sensitive content but cannot guarantee anonymization. Leave provider keys unset if participant text must stay local.

Restrict database and backup access. The journal stores state transitions, assignments and public conversation text. Retention removes expired ticket records and associated history, then prunes unused participant records. Slack messages and backups follow their own retention settings. Configure these separately. Slack retries are deduplicated by root timestamp and event or interaction identifiers. Failed card updates and queued messages retry every minute. A network failure after Slack accepts a send can still produce a duplicate delivery.

## Production and Docker

Use a dedicated least-privilege database role, a private database network, TLS, a secret store and a backup before migrations. Set `ENVIRONMENT=production`, configure the public HTTPS `BASE_URL`, leave `SLACK_APP_TOKEN` empty and forward the Slack POST route through a reverse proxy without changing the request body. Keep health checks internal. Run a single scheduler instance. The container uses port 3000 by default.

```sh
docker build -t spacebar-help .
docker run --env-file .env -p 127.0.0.1:3000:3000 spacebar-help
```

Use a database hostname reachable from inside Docker. Use plain unquoted values in Docker's environment file. The entrypoint applies Piccolo migrations before startup. Set `RUN_MIGRATIONS=false` if your release process already applied them. The Spacebar migration extends the PostgreSQL status enum, adds timing and delivery fields and creates `support_event`. Restore a backup for schema rollback.

## Checks

Use a **disposable** database. The suite runs scheduling and retention queries, mocks Slack and AI, and skips integration tests when `SPACEBAR_TEST_DB` is absent.

```sh
createdb spacebar_test
export SPACEBAR_TEST_DB=postgresql://localhost/spacebar_test
DATABASE_URL="$SPACEBAR_TEST_DB" uv run piccolo migrations forwards nephthys
uv run python -m unittest discover -s tests -v
uv run pyright --pythonversion 3.13
uvx ruff check nephthys/spacebar tests nephthys/piccolo_migrations/*spacebar*
```

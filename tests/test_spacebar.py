"""Integration suite for a disposable migrated PostgreSQL database."""

import asyncio
import os
import time
import unittest
from unittest.mock import AsyncMock
from unittest.mock import patch


@unittest.skipUnless(
    os.getenv("SPACEBAR_TEST_DB"),
    "Set SPACEBAR_TEST_DB to a disposable migrated database",
)
class Workflow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = patch.dict(
            os.environ,
            {
                "DATABASE_URL": os.environ["SPACEBAR_TEST_DB"],
                "SLACK_HELP_CHANNEL": "C1",
                "SLACK_TICKET_CHANNEL": "C2",
                "SLACK_BOT_TOKEN": "xoxb-test",
                "SLACK_SIGNING_SECRET": "test",
                "PROGRAM": "spacebar",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        with patch("dotenv.load_dotenv", return_value=False):
            from nephthys.spacebar import bot
            from nephthys.spacebar import jobs
            from nephthys.spacebar import service
        self.bot, self.s, self.jobs = bot, service, jobs
        self.assertEqual(service.DB.config["dsn"], os.environ["SPACEBAR_TEST_DB"])
        await service.DB.start_connection_pool()
        self.addAsyncCleanup(service.DB.close_connection_pool)
        self.db = service.pool()
        self.client = AsyncMock()
        self.client.users_info.return_value = {
            "user": {
                "profile": {
                    "display_name": "Helper",
                    "image_192": "https://example.org/photo.png",
                }
            }
        }
        self.client.conversations_members.return_value = {"members": ["U1", "U2"]}
        self.ts = str(time.time())
        self.client.chat_postMessage.return_value = {"ts": "p" + self.ts}
        mock = patch.multiple(
            service,
            client=self.client,
            ai_client=None,
            admins={"U1"},
            configured_faq="https://example.org/faq",
        )
        mock.start()
        self.addCleanup(mock.stop)
        await jobs.seed()
        self.root = {
            "channel": "C1",
            "user": "U0",
            "text": "Project help?",
            "ts": self.ts,
        }
        await bot.message(self.root)
        self.tid = await self.db.fetchval(
            'SELECT id FROM "Ticket" WHERE "msgTs"=$1', self.ts
        )
        self.addAsyncCleanup(
            self.db.execute, 'DELETE FROM "Ticket" WHERE id=$1', self.tid
        )

    async def read(self):
        return await self.db.fetchrow(self.s.query + " WHERE t.id=$1", self.tid)

    async def send(self, user, text, private=False):
        await self.bot.message(
            {
                "channel": "C2" if private else "C1",
                "ts": str(time.time_ns()),
                "thread_ts": ("p" if private else "") + self.ts,
                "user": user,
                "text": text,
            }
        )

    async def test_retry_and_permissions(self):
        await self.bot.message(self.root)
        await self.bot.message(dict(self.root, ts="123", bot_id="B"))
        await self.send("U3", "?resolve")
        await self.send("U1", "?assign <@U3>")
        self.assertEqual((await self.read())["status"], "OPEN")
        calls = self.client.chat_postMessage.await_args_list
        self.assertEqual(len(calls), 2)
        reply, card = [call.kwargs for call in calls]
        self.assertEqual((reply["channel"], reply["thread_ts"]), ("C1", self.ts))
        self.assertIn(f"#{self.tid}", reply["text"])
        self.assertIn("https://example.org/faq", reply["text"])
        self.assertTrue(reply["unfurl_links"])
        self.assertTrue(reply["unfurl_media"])
        self.assertEqual(card["channel"], "C2")
        await self.send("U1", "?tag Travel")
        self.assertEqual((await self.read())["category"], "Travel")

    async def test_concurrent_claim(self):
        await asyncio.gather(self.send("U1", "?claim"), self.send("U2", "?claim"))
        self.assertEqual(
            await self.db.fetchval(
                "SELECT count(*) FROM support_event WHERE ticket=$1 AND action='claim'",
                self.tid,
            ),
            1,
        )
        await self.send("U1", "?assign <@U2>")
        self.assertEqual((await self.read())["owner"], "U2")

    async def test_resolution(self):
        await self.send("U1", "answer")
        self.assertEqual((await self.read())["owner"], "U1")
        self.client.chat_postMessage.return_value = {"ts": "closed" + self.ts}
        await self.send("U1", "?resolve", True)
        self.assertEqual((await self.read())["status"], "CLOSED")
        self.assertIn(
            "<@U1> has marked this as resolved", self.latest_public_reply()["text"]
        )
        self.assertIn("public_reopen", str(self.latest_public_reply()))
        await self.send("U0", "More help")
        self.assertIn("public_resolve", str(self.acknowledgment_update()))
        self.assertEqual((await self.read())["status"], "IN_PROGRESS")
        await self.jobs.summary()
        await self.bot.home("U1", True)

    async def test_forward(self):
        self.client.chat_postMessage.reset_mock()
        await self.send("U1", "private", True)
        ack = AsyncMock()
        view = {
            "id": self.ts,
            "private_metadata": f"U1:{self.tid}:reply",
            "state": {"values": {"input": {"value": {"value": "approved"}}}},
        }
        await self.bot.submit(ack, {"user": {"id": "U0"}, "view": view})
        self.client.chat_postMessage.assert_not_awaited()
        for _ in range(2):
            await self.bot.submit(ack, {"user": {"id": "U1"}, "view": view})
        self.client.chat_postMessage.assert_awaited_once()
        args = self.client.chat_postMessage.await_args.kwargs
        self.assertEqual(args["username"], "Helper")
        self.assertEqual(args["icon_url"], "https://example.org/photo.png")
        self.assertIsNone(args["blocks"])
        self.client.users_info.assert_awaited_once_with(user="U1")
        self.assertEqual(
            (args["channel"], args["thread_ts"], args["text"]),
            ("C1", self.ts, "approved"),
        )

    async def test_timers(self):
        for age, state in [(16, "OPEN"), (61, "ESCALATED"), (4400, "STALE")]:
            await self.db.execute(
                """UPDATE "Ticket" SET "lastMsgAt"=now()-$2::int*interval '1 minute',unanswered=now()-$2::int*interval '1 minute' WHERE id=$1""",
                self.tid,
                age,
            )
            await self.jobs.tick()
            self.assertEqual((await self.read())["status"], state)
        await self.send("U0", "Still need help")
        self.assertEqual((await self.read())["status"], "OPEN")

    async def test_categories(self):
        async def exists(name):
            return await self.db.fetchval(
                'SELECT id FROM "CategoryTag" WHERE name=$1', name
            )

        await self.send("U2", "?addcategory Sample", True)
        self.assertIsNone(await exists("Sample"))
        await self.send("U1", "?addcategory Sample", True)
        self.assertTrue(await exists("Sample"))
        await self.send("U1", "?renamecategory Sample | Sample Two", True)
        await self.send("U1", "?tag Sample Two", True)
        self.assertEqual((await self.read())["category"], "Sample Two")
        await self.send("U1", "?removecategory Sample Two", True)
        self.assertIsNone(await exists("Sample Two"))

    async def test_pending_and_failed_delivery(self):
        await self.send("U1", "?pending")
        await self.db.execute(
            """UPDATE "Ticket" SET "lastMsgAt"=now()-interval '49 hours' WHERE id=$1""",
            self.tid,
        )
        self.client.chat_postMessage.reset_mock()
        self.client.chat_postMessage.side_effect = TimeoutError
        await self.jobs.tick()
        self.client.chat_postMessage.side_effect = None
        await self.jobs.tick()
        await self.jobs.tick()
        self.assertEqual(self.client.chat_postMessage.await_count, 2)
        self.assertEqual(
            self.client.chat_postMessage.await_args.kwargs["thread_ts"], self.ts
        )
        await self.send("U0", "More info")
        self.assertEqual((await self.read())["status"], "OPEN")

    async def test_revoked_access(self):
        self.client.conversations_members.return_value = {"members": []}
        await self.bot.button(
            AsyncMock(),
            {
                "user": {"id": "U1"},
                "channel": {"id": "C2"},
                "actions": [
                    {
                        "action_id": "sb_claim",
                        "value": str(self.tid),
                        "action_ts": "123",
                    }
                ],
                "container": {"message_ts": "p" + self.ts},
            },
        )
        self.assertIsNone((await self.read())["owner"])
        await self.bot.opened({"user": "U1"})
        self.assertNotIn("Project help?", str(self.client.views_publish.await_args))

    async def test_signature_and_routes(self):
        from slack_bolt.request.async_request import AsyncBoltRequest
        from starlette.routing import Route

        from nephthys.utils.starlette import app

        self.assertEqual(
            {r.path for r in app.routes if isinstance(r, Route)},
            {"/slack/events", "/health"},
        )
        response = await self.bot.app.async_dispatch(
            AsyncBoltRequest(
                body='{"type":"url_verification","challenge":"hello"}',
                headers={
                    "content-type": "application/json",
                    "x-slack-signature": "v0=invalid",
                    "x-slack-request-timestamp": str(int(time.time())),
                },
            )
        )
        self.assertEqual(response.status, 401)

    async def test_channel_binding(self):
        with patch.object(self.s, "private", "C3"), self.assertRaises(ValueError):
            await self.jobs.seed()

    async def test_suggestion_is_private(self):
        provider = AsyncMock()
        with patch.object(self.s, "ai_client", provider):
            provider.chat.completions.create.return_value.usage = None
            provider.chat.completions.create.return_value.choices = [
                type(
                    "Choice", (), {"message": type("Message", (), {"content": "Draft"})}
                )
            ]
            self.client.chat_postMessage.reset_mock()
            await self.bot.button(
                AsyncMock(),
                {
                    "user": {"id": "U1"},
                    "channel": {"id": "C2"},
                    "actions": [{"action_id": "sb_suggest", "value": str(self.tid)}],
                    "container": {"message_ts": "p" + self.ts},
                },
            )
            self.client.chat_postMessage.assert_not_awaited()
            self.assertIn(
                "Draft", self.client.chat_postEphemeral.await_args.kwargs["text"]
            )
            self.assertFalse(self.s.sanitize("My email is a@example.org"))

    async def test_hack_club_chat(self):
        import json

        import httpx2
        from openai import AsyncOpenAI

        from nephthys.events import message_creation
        from nephthys.utils import ai

        def respond(request):
            self.assertEqual(
                str(request.url), "https://ai.hackclub.com/proxy/v1/chat/completions"
            )
            self.assertEqual(request.headers["authorization"], "Bearer test-only")
            data = json.loads(request.content)
            self.assertEqual(data["model"], "google/gemini-2.5-flash")
            prompt = data["messages"][0]["content"]
            answer = "Projects" if "Classify" in prompt else "Project review"
            return httpx2.Response(
                200,
                json={
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": answer},
                        }
                    ]
                },
            )

        with (
            patch.dict(
                os.environ,
                {
                    "AI_API_KEY": "test-only",
                    "AI_BASE_URL": "https://ai.hackclub.com/proxy/v1",
                },
            ),
            patch.object(ai.env, "ai_model", "google/gemini-2.5-flash"),
        ):
            with patch.object(
                ai,
                "AsyncOpenAI",
                side_effect=lambda **kw: AsyncOpenAI(
                    **kw,
                    http_client=httpx2.AsyncClient(
                        transport=httpx2.MockTransport(respond)
                    ),
                ),
            ):
                provider = ai.get_ai_client_from_environment()
            assert provider is not None
            self.addAsyncCleanup(provider.close)
            with (
                patch.object(self.s, "ai_client", provider),
                patch.object(message_creation, "ai_client", provider),
            ):
                self.assertEqual(
                    await self.s.classify("Help with project"),
                    ("Project review", "Projects"),
                )
                self.assertEqual(
                    await self.bot.assist(await self.read(), "summarize"),
                    "Project review",
                )

    async def test_ai_outage(self):
        import httpx2
        from openai import RateLimitError

        from nephthys.events import message_creation
        from nephthys.utils import ai

        provider = AsyncMock()
        call = provider.chat.completions.create
        with (
            patch.object(self.s, "ai_client", provider),
            patch.object(message_creation, "ai_client", provider),
            patch.object(ai, "_retry_at", 0),
        ):
            from types import SimpleNamespace

            call.return_value = SimpleNamespace(
                usage=None,
                choices=[
                    SimpleNamespace(message=SimpleNamespace(content="Unknown category"))
                ],
            )
            self.assertIsNone(
                await message_creation.generate_category_tag("Project help")
            )
            call.side_effect = TimeoutError
            self.assertEqual(
                await self.s.classify("Project help"), ("Project help", "General")
            )
            call.side_effect = RateLimitError(
                "limited",
                response=httpx2.Response(
                    429,
                    headers={"Retry-After": "30"},
                    request=httpx2.Request("POST", "https://example.invalid"),
                ),
                body=None,
            )
            ts = str(time.time())
            self.client.chat_postMessage.return_value = {"ts": "p" + ts}
            await self.bot.message({**self.root, "ts": ts})
            self.addAsyncCleanup(
                self.db.execute, 'DELETE FROM "Ticket" WHERE "msgTs"=$1', ts
            )
            ticket = await self.db.fetchrow(self.s.query + ' WHERE t."msgTs"=$1', ts)
            self.assertEqual(ticket["category"], "General")
            self.assertGreater(ai._retry_at, time.monotonic())
            call.reset_mock()
            self.assertIn("unavailable", await self.bot.assist(ticket, "suggest"))
            call.assert_not_awaited()
            await self.send("U1", "?claim")
            self.assertEqual((await self.read())["owner"], "U1")

    async def click(self, uid, action):
        await self.bot.public_button(
            AsyncMock(),
            {
                "channel": {"id": "C1"},
                "message": {"thread_ts": self.ts},
                "user": {"id": uid},
                "actions": [
                    {
                        "action_id": "public_" + action,
                        "action_ts": str(time.time_ns()),
                        "value": str(self.tid),
                    }
                ],
            },
        )

    def latest_public_reply(self):
        return next(
            c.kwargs
            for c in reversed(self.client.chat_postMessage.await_args_list)
            if c.kwargs["channel"] == "C1"
        )

    def acknowledgment_update(self):
        return next(
            c.kwargs
            for c in reversed(self.client.chat_update.await_args_list)
            if c.kwargs["channel"] == "C1" and c.kwargs["ts"] == "p" + self.ts
        )

    async def test_public_resolution(self):
        initial = self.client.chat_postMessage.await_args_list[0].kwargs
        self.assertEqual(
            initial["blocks"][-1]["elements"][0]["text"]["text"], "Resolve"
        )
        self.assertEqual(
            self.client.reactions_add.await_args.kwargs["name"],
            "cat-think",
        )
        await self.click("U3", "resolve")
        self.assertEqual((await self.read())["status"], "OPEN")
        self.client.chat_postMessage.return_value = {"ts": "closed" + self.ts}
        await self.click("U0", "resolve")
        self.assertEqual((await self.read())["status"], "CLOSED")
        self.assertEqual(
            self.client.reactions_add.await_args.kwargs["name"], "white_check_mark"
        )
        self.assertEqual(
            self.client.reactions_remove.await_args.kwargs["name"], "cat-think"
        )
        closed = self.acknowledgment_update()
        self.assertEqual(closed["ts"], "p" + self.ts)
        self.assertEqual(closed["blocks"][:-1], initial["blocks"][:-1])
        button = closed["blocks"][-1]["elements"][0]
        self.assertEqual(button["text"]["text"], "Resolved")
        self.assertEqual(button["action_id"], "public_resolved")
        reply = self.latest_public_reply()
        self.assertEqual(reply["thread_ts"], self.ts)
        self.assertFalse(reply["unfurl_links"])
        self.assertIn("<@U0> has marked this as resolved", reply["text"])
        self.assertEqual(reply["blocks"][0]["text"]["type"], "mrkdwn")
        self.assertTrue(reply["blocks"][0]["text"]["verbatim"])
        self.assertNotIn("#", reply["text"])
        self.assertEqual(reply["blocks"][0]["text"]["text"], reply["text"])
        self.assertIn(
            "Reply here or click Re-open thread", reply["blocks"][0]["text"]["text"]
        )
        self.assertEqual(
            reply["blocks"][-1]["elements"][0]["text"]["text"], "Re-open thread"
        )
        self.assertIn("public_reopen", str(reply))
        self.assertNotIn("public_resolve", str(reply))
        await self.click("U0", "reopen")
        self.assertEqual(self.acknowledgment_update()["blocks"], initial["blocks"])
        self.assertEqual(
            self.client.reactions_remove.await_args.kwargs["name"], "white_check_mark"
        )
        self.client.chat_postMessage.reset_mock()
        await self.click("U1", "resolve")
        self.assertIn(
            "<@U1> has marked this as resolved", self.latest_public_reply()["text"]
        )
        self.assertEqual((await self.read())["status"], "CLOSED")
        await self.send("U0", "?reopen")
        self.assertEqual((await self.read())["status"], "OPEN")

    async def test_public_ai_and_handoff(self):
        with patch.object(
            self.s, "complete", AsyncMock(return_value="Check the project dashboard.")
        ):
            await self.s.auto_answer(self.tid, "Project help?")
            await self.s.auto_answer(self.tid, "Project help?")
        replies = [
            c.kwargs
            for c in self.client.chat_postMessage.await_args_list
            if c.kwargs["channel"] == "C1"
        ]
        self.assertEqual(len(replies), 2)
        self.assertIn("public_resolve", str(replies[0]["blocks"]))
        self.assertIn("AI suggestion", replies[1]["text"])
        self.assertIn("public_human", str(replies[1]["blocks"]))
        self.assertIsNone((await self.read())["first_response"])
        await self.click("U0", "human")
        self.assertEqual((await self.read())["status"], "ESCALATED")
        self.assertEqual(
            self.client.chat_postMessage.await_args.kwargs["channel"], "C2"
        )
        await self.send("U1", "I can help.")
        self.assertEqual((await self.read())["owner"], "U1")

    async def test_late_ai_answer_suppressed(self):
        await self.send("U1", "Human answer")
        self.client.chat_postMessage.reset_mock()
        with patch.object(self.s, "complete", AsyncMock(return_value="Late draft")):
            await self.s.auto_answer(self.tid, "Project help?")
        self.client.chat_postMessage.assert_not_awaited()

    async def test_card_layout_and_overflow(self):
        from slack_sdk.models.blocks import Block

        t = dict(await self.read())
        for status in self.s.labels:
            for owner in (None, "U1"):
                blocks = self.s.card({**t, "status": status, "owner": owner}, "")[
                    "blocks"
                ]
                for block in Block.parse_all(blocks):
                    block.to_dict()
                ids = [a["action_id"] for a in blocks[-1]["elements"]]
                self.assertLessEqual(len(ids), 4)
                self.assertIn(
                    "sb_reopen" if status in self.s.terminal else "sb_resolve", ids
                )
                self.assertLessEqual(len(blocks[0]["accessory"]["options"]), 5)
        await self.bot.button(
            AsyncMock(),
            {
                "channel": {"id": "C2"},
                "user": {"id": "U1"},
                "actions": [
                    {
                        "action_id": "sb_more",
                        "selected_option": {"value": f"{self.tid}:pending"},
                        "action_ts": self.ts,
                    }
                ],
                "container": {"message_ts": "p" + self.ts},
            },
        )
        self.assertEqual((await self.read())["status"], "PENDING")
        self.client.reactions_add.assert_awaited_once()

    async def test_slow_reaction_does_not_lock_ticket(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow(**kwargs):
            started.set()
            await release.wait()

        self.client.reactions_add.side_effect = slow
        task = asyncio.create_task(self.send("U1", "?resolve"))
        try:
            await asyncio.wait_for(started.wait(), 2)
            async with self.db.acquire() as db, db.transaction():
                await db.fetchrow(
                    'SELECT id FROM "Ticket" WHERE id=$1 FOR UPDATE NOWAIT', self.tid
                )
            self.client.chat_update.assert_awaited()
        finally:
            release.set()
            await task
        self.client.chat_postMessage.reset_mock()
        await self.send("U1", "?reopen")
        self.client.chat_postMessage.assert_not_awaited()
        self.assertTrue(
            any(
                c.kwargs["channel"] == "C1"
                for c in self.client.chat_update.await_args_list
            )
        )

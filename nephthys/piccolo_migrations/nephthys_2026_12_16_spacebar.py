from nephthys.database.raw_migration import raw_migration

ID = "2026-12-16T00:00:00:000001"
VERSION = "1.34.0"
DESCRIPTION = "Spacebar ticket lifecycle and event journal"


async def forwards():
    return raw_migration(
        ID,
        "nephthys",
        DESCRIPTION,
        """
ALTER TYPE ticket_status ADD VALUE IF NOT EXISTS 'PENDING';
ALTER TYPE ticket_status ADD VALUE IF NOT EXISTS 'ESCALATED';
ALTER TYPE ticket_status ADD VALUE IF NOT EXISTS 'STALE';
ALTER TABLE "Ticket"
 ADD COLUMN first_response timestamptz,
 ADD COLUMN unanswered timestamptz,
 ADD COLUMN reminded boolean NOT NULL DEFAULT false,
 ADD COLUMN dirty boolean NOT NULL DEFAULT false,
 ADD COLUMN question_key text;
CREATE INDEX spacebar_questions ON "Ticket"(question_key);
CREATE TABLE support_event (
 event_key text PRIMARY KEY,
 ticket integer REFERENCES "Ticket"(id) ON DELETE CASCADE,
 actor text, action text NOT NULL, state text, assignee text, category text,
 body text, recorded timestamptz DEFAULT now(), outbound text
);
CREATE INDEX support_timeline ON support_event(ticket,recorded);
""",
    )

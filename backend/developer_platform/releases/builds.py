"""Build lease, immutable outcome and configuration draft storage."""

from uuid import uuid4

from sqlalchemy import text


class Builds:
    def __init__(self, db):
        self.db = db

    def one(self, sql, **args):
        return self.db.execute(text(sql), args).mappings().one_or_none()

    def queue(self, app, sha, generation):
        return self.one(
            """INSERT INTO releases.builds(app,sha,generation) VALUES(:app,:sha,:g) RETURNING *""",
            app=app,
            sha=sha,
            g=generation,
        )

    def history(self, app):
        return (
            self.db.execute(
                text(
                    "SELECT * FROM releases.builds WHERE app=:app ORDER BY generation DESC LIMIT 10"
                ),
                {"app": app},
            )
            .mappings()
            .all()
        )

    def claim(self):
        return self.one("""WITH q AS (SELECT id FROM releases.builds
             WHERE status='queued' OR (status='building' AND lease_until < now())
             ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)
             UPDATE releases.builds SET status='building', attempts=attempts+1,lease_until=now()+interval '100 seconds'
             WHERE id IN (SELECT id FROM q) RETURNING *""")

    def finish(self, build, status, digest=None, error=None):
        return self.one(
            """UPDATE releases.builds SET status=:s,digest=:pin,error=:e,lease_until=NULL
            WHERE id=:id AND attempts=:a AND status='building' RETURNING *""",
            s=status,
            pin=digest,
            e=error,
            id=build.id,
            a=build.attempts,
        )

    def staged(self, build):
        self.db.execute(
            text("UPDATE releases.builds SET status='staged' WHERE id=:id"),
            {"id": build.id},
        )

    def draft(self, target, baseline, actor, marker):
        return self.one(
            """INSERT INTO releases.configs VALUES(:id,:t,:b,:a,:m) RETURNING *""",
            id=uuid4(),
            t=target,
            b=baseline,
            a=actor,
            m=marker,
        )

    def config(self, id, actor, target):
        return self.one(
            "SELECT * FROM releases.configs WHERE id=:id AND actor=:actor AND target=:t",
            id=id,
            actor=actor,
            t=target,
        )

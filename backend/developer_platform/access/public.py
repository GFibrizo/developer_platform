"""Explicit local subjects only. No implicit production privileges."""

from sqlalchemy import text


class Memberships:
    def __init__(self, db):
        self.db = db

    def get(self, actor):
        return (
            self.db.execute(
                text("SELECT * FROM access.members WHERE actor=:actor"),
                {"actor": actor},
            )
            .mappings()
            .one_or_none()
        )

    def register(self, actor, team, role):
        self.db.execute(
            text(
                "INSERT INTO access.members VALUES (:actor,:team,:role) ON CONFLICT DO NOTHING"
            ),
            {"actor": actor, "team": team, "role": role},
        )

    def permits(self, actor, team, environment=None):
        member = self.get(actor)
        if not member or team != member.team:
            return False
        if environment is None:
            return True
        return member.role == "maintainer" or (
            environment == "staging" and member.role == "developer"
        )

    def share(self, actor, app):
        self.db.execute(
            text(
                "INSERT INTO access.collaboration VALUES (:actor,:app) ON CONFLICT DO NOTHING"
            ),
            {"actor": actor, "app": app},
        )

    def shared(self, actor):
        return list(
            self.db.scalars(
                text("SELECT app FROM access.collaboration WHERE actor=:actor"),
                {"actor": actor},
            )
        )

from psycopg.types.json import Jsonb
from sqlalchemy import text


class Observations:
    def __init__(self, db):
        self.db = db

    def record(self, target, data):
        return self.db.scalar(
            text("""INSERT INTO runtime.observations(target,data)
        VALUES(:target,:data) RETURNING id"""),
            {"target": target, "data": Jsonb(data)},
        )

    def latest(self, target):
        return (
            self.db.execute(
                text("""SELECT *, observed_at > clock_timestamp() - interval '15 seconds' AS fresh
        FROM runtime.observations WHERE target=:target ORDER BY id DESC LIMIT 1"""),
                {"target": target},
            )
            .mappings()
            .one_or_none()
        )

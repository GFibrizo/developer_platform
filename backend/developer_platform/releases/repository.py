from sqlalchemy import text


class Snapshots:
    def __init__(self, db):
        self.db = db

    def resolve(self, app, env, revision, artifact, settings):
        existing = self.db.scalar(
            text("""SELECT number FROM releases.snapshots WHERE app=:app AND environment=:env
           AND revision=:rev AND artifact=:artifact AND settings=:settings"""),
            {
                "app": app,
                "env": env,
                "rev": revision,
                "artifact": artifact,
                "settings": settings,
            },
        )
        if existing is None:
            existing = self.db.scalar(
                text(
                    "SELECT coalesce(max(number),0)+1 FROM releases.snapshots WHERE app=:a AND environment=:e"
                ),
                {"a": app, "e": env},
            )
            self.save(app, env, existing, revision, artifact, settings)
        return self.get(app, env, existing)

    def bind(self, artifact, digest):
        self.db.execute(
            text("""INSERT INTO releases.images VALUES (:artifact,:digest)
        ON CONFLICT DO NOTHING"""),
            {"artifact": artifact, "digest": digest},
        )
        stored = self.db.scalar(
            text("SELECT digest FROM releases.images WHERE artifact=:artifact"),
            {"artifact": artifact},
        )
        if stored != digest:
            raise ValueError(
                "A fixture image changed. Use the existing image or reset the isolated workspace."
            )

    def save(
        self, app, environment, number, revision, artifact, settings, origin="local"
    ):
        self.db.execute(
            text("""INSERT INTO releases.snapshots
        VALUES (:app,:env,:number,:revision,:artifact,:settings,'http-v1','fixture:v1',:origin)"""),
            {
                "app": app,
                "env": environment,
                "number": number,
                "revision": revision,
                "artifact": artifact,
                "settings": settings,
                "origin": origin,
            },
        )

    def get(self, app, environment, number):
        return (
            self.db.execute(
                text("""SELECT * FROM releases.snapshots LEFT JOIN releases.images USING (artifact)
        WHERE app=:app AND environment=:env AND number=:n"""),
                {"app": app, "env": environment, "n": number},
            )
            .mappings()
            .one()
        )

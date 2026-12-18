from sqlalchemy import text


class Catalog:
    def __init__(self, db):
        self.db = db

    def register(self, name, team, repository, branch="main", owner="maintainer"):
        self.db.execute(
            text("""INSERT INTO catalog.apps(name,team,repository,branch,owner)
         VALUES (:name,:team,:repository,:branch,:owner) ON CONFLICT DO NOTHING"""),
            {
                "name": name,
                "team": team,
                "repository": repository,
                "branch": branch,
                "owner": owner,
            },
        )

    def get(self, name):
        return (
            self.db.execute(
                text("SELECT * FROM catalog.apps WHERE name=:name"), {"name": name}
            )
            .mappings()
            .one_or_none()
        )

    def visible(self, team, shared):
        return (
            self.db.execute(
                text(
                    "SELECT * FROM catalog.apps WHERE team=:team OR name=ANY(:shared) ORDER BY name"
                ),
                {"team": team, "shared": shared},
            )
            .mappings()
            .all()
        )

    def connect(self, app, repository, port, health_path, replicas):
        self.db.execute(
            text("""INSERT INTO catalog.sources(app,repository,port,health_path,replicas)
        VALUES (:app,:repo,:port,:path,:n)"""),
            {
                "app": app,
                "repo": repository,
                "port": port,
                "path": health_path,
                "n": replicas,
            },
        )

    def sources(self):
        return (
            self.db.execute(text("SELECT * FROM catalog.sources ORDER BY app"))
            .mappings()
            .all()
        )

    def source(self, app, lock=False):
        return (
            self.db.execute(
                text(
                    "SELECT * FROM catalog.sources WHERE app=:app"
                    + (" FOR UPDATE" if lock else "")
                ),
                {"app": app},
            )
            .mappings()
            .one_or_none()
        )

    def track(self, app, sha):
        return self.db.scalar(
            text("""UPDATE catalog.sources SET head=:sha,generation=generation+1
           WHERE app=:app AND head IS DISTINCT FROM :sha RETURNING generation"""),
            {"app": app, "sha": sha},
        )

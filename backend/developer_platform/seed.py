import os

from .database import UnitOfWork
from .local import TARGET


def seed(u):
    if os.environ.get("PLATFORM_MODE") == "pilot":
        raise RuntimeError("Local fixtures are disabled in pilot mode")
    for number in (41, 42):
        digest = os.environ.get(f"APP{number}_DIGEST")
        if digest:
            u.releases.bind(f"fixture-{number}", digest)
        elif not u.db.engine.url.database.endswith("_test"):
            raise RuntimeError("Run make up to resolve the local sample image IDs")
    for actor, team, role in [
        ("maintainer", "Fulfillment", "maintainer"),
        ("viewer", "Fulfillment", "viewer"),
        ("developer", "Fulfillment", "developer"),
        ("operator", "Fulfillment", "operator"),
        ("platform", "Platform", "maintainer"),
    ]:
        u.access.register(actor, team, role)
    u.catalog.register("orders-api", "Fulfillment", "fulfillment/orders-api")
    u.catalog.register(
        "status-api", "Platform", "platform/status-api", owner="platform"
    )
    u.access.share("maintainer", "status-api")
    if not u.delivery.target(TARGET):
        for env, n, rev, artifact, settings in [
            ("production", 41, "8d03c31", "fixture-41", "prod-12"),
            ("production", 42, "a9ce217", "fixture-42", "prod-13"),
            ("staging", 57, "a9ce217", "fixture-42", "stage-18"),
        ]:
            u.releases.save("orders-api", env, n, rev, artifact, settings)
        u.delivery.register(TARGET, 41)


if __name__ == "__main__":
    with UnitOfWork() as u:
        seed(u)
        u.commit()

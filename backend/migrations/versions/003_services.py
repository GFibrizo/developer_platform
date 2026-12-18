"""Explicit ownership, app grants, Git imports, build receipts and configuration drafts."""

from alembic import op

revision = "003_services"
down_revision = "002_images"


def upgrade():
    op.execute("""
    ALTER TABLE catalog.apps ADD COLUMN owner text NOT NULL DEFAULT 'maintainer';
    UPDATE catalog.apps SET owner='platform' WHERE name='status-api';
    CREATE TABLE access.collaboration (actor text, app text, PRIMARY KEY(actor,app));
    CREATE TABLE catalog.sources (
        app text PRIMARY KEY REFERENCES catalog.apps(name) ON DELETE CASCADE,
        repository text NOT NULL UNIQUE, port int NOT NULL, health_path text NOT NULL,
        replicas int NOT NULL, head text, generation int NOT NULL DEFAULT 0);
    CREATE TABLE releases.builds (
        id bigserial PRIMARY KEY, app text NOT NULL, sha text NOT NULL, generation int NOT NULL,
        status text NOT NULL DEFAULT 'queued', lease_until timestamptz,
        digest text, error text, attempts int NOT NULL DEFAULT 0,
        created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(app,generation));
    CREATE TABLE releases.configs (
        id uuid PRIMARY KEY, target text NOT NULL, baseline int NOT NULL, actor text NOT NULL,
        marker text NOT NULL CHECK(length(marker) BETWEEN 1 AND 32));
    CREATE TABLE delivery.progress (
        operation uuid PRIMARY KEY REFERENCES delivery.operations ON DELETE CASCADE,
        state jsonb NOT NULL);
    CREATE INDEX outbox_pending ON delivery.outbox(event) WHERE published_at IS NULL;
    """)


def downgrade():
    op.execute("""
    DROP INDEX delivery.outbox_pending;
    DROP TABLE delivery.progress, releases.configs, releases.builds, catalog.sources, access.collaboration;
    ALTER TABLE catalog.apps DROP COLUMN owner;
    """)

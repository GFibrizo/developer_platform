"""Local application registrations, release snapshots and deployment ledger."""

from alembic import op

revision = "001_workspace"
down_revision = None


def upgrade():
    for name in ("catalog", "access", "releases", "delivery", "runtime"):
        op.execute(f"CREATE SCHEMA {name}")
    op.execute("""
    CREATE TABLE catalog.apps (
        name text PRIMARY KEY, team text NOT NULL, repository text NOT NULL, branch text NOT NULL
    );
    CREATE TABLE access.members (
        actor text PRIMARY KEY, team text NOT NULL, role text NOT NULL
    );
    CREATE TABLE releases.snapshots (
        app text, environment text, number integer, revision text NOT NULL,
        artifact text NOT NULL, settings text NOT NULL, template text NOT NULL,
        secret_ref text NOT NULL, origin text NOT NULL CHECK (origin = 'local'),
        PRIMARY KEY (app, environment, number)
    );
    CREATE FUNCTION releases.immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'release snapshots are immutable'; END $$;
    CREATE TRIGGER immutable_release BEFORE UPDATE OR DELETE ON releases.snapshots
        FOR EACH ROW EXECUTE FUNCTION releases.immutable();

    CREATE TABLE delivery.targets (
        target text PRIMARY KEY, stable int NOT NULL, generation bigint NOT NULL DEFAULT 0
    );
    CREATE TABLE delivery.plans (
        id uuid PRIMARY KEY, target text REFERENCES delivery.targets, actor text NOT NULL,
        generation bigint NOT NULL, baseline int NOT NULL, candidate int NOT NULL,
        strategy text NOT NULL, expires_at timestamptz NOT NULL,
        review jsonb NOT NULL, hash text NOT NULL
    );
    CREATE TABLE delivery.operations (
        id uuid PRIMARY KEY, plan_id uuid UNIQUE NOT NULL REFERENCES delivery.plans,
        target text NOT NULL REFERENCES delivery.targets, generation bigint NOT NULL,
        actor text NOT NULL, request_key text NOT NULL,
        phase text NOT NULL, step integer NOT NULL DEFAULT 0,
        finished boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (actor,request_key),
        UNIQUE(target,generation)
    );
    CREATE UNIQUE INDEX one_active ON delivery.operations(target) WHERE NOT finished;
    CREATE TABLE delivery.jobs (
        operation uuid PRIMARY KEY REFERENCES delivery.operations,
        due timestamptz NOT NULL DEFAULT now(), lease uuid, lease_until timestamptz,
        attempts integer NOT NULL DEFAULT 0, error text
    );
    CREATE TABLE delivery.events (
        id bigserial PRIMARY KEY, operation uuid NOT NULL REFERENCES delivery.operations,
        kind text NOT NULL, payload jsonb NOT NULL, happened_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE TABLE delivery.outbox (
        event bigint PRIMARY KEY REFERENCES delivery.events,
        published_at timestamptz
    );
    CREATE TABLE delivery.activity (
        event bigint PRIMARY KEY, operation uuid NOT NULL, kind text NOT NULL,
        payload jsonb NOT NULL, happened_at timestamptz NOT NULL
    );
    CREATE TABLE runtime.observations (
        id bigserial PRIMARY KEY, target text NOT NULL, data jsonb NOT NULL,
        observed_at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE INDEX latest ON runtime.observations(target, id DESC);
    """)


def downgrade():
    for name in ("runtime", "delivery", "releases", "access", "catalog"):
        op.execute(f"DROP SCHEMA {name} CASCADE")

"""Bind local artifact handles to the image configuration digests built on this host."""

from alembic import op

revision = "002_images"
down_revision = "001_workspace"


def upgrade():
    op.execute("""
        CREATE TABLE releases.images (
            artifact text PRIMARY KEY,
            digest text NOT NULL CHECK (digest ~ '^sha256:[a-f0-9]{64}$')
        );
        CREATE TRIGGER immutable_image BEFORE UPDATE OR DELETE ON releases.images
          FOR EACH ROW EXECUTE FUNCTION releases.immutable();
    """)


def downgrade():
    op.execute("DROP TABLE releases.images")

"""Composition root for the PostgreSQL adapters. Commands must explicitly commit."""

import os

from sqlalchemy import create_engine

from .access.public import Memberships
from .catalog.repository import Catalog
from .delivery.repository import Ledger
from .releases.builds import Builds
from .releases.repository import Snapshots
from .runtime.public import Observations

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)


class UnitOfWork:
    def __init__(self, source=engine):
        self.source = source

    def __enter__(self):
        self.db = self.source.connect()
        self.transaction = self.db.begin()
        self.access = Memberships(self.db)
        self.catalog = Catalog(self.db)
        self.releases = Snapshots(self.db)
        self.builds = Builds(self.db)
        self.delivery = Ledger(self.db)
        self.runtime = Observations(self.db)
        return self

    def commit(self):
        self.transaction.commit()

    def __exit__(self, *exc):
        try:
            if self.transaction.is_active:
                self.transaction.rollback()
        finally:
            self.db.close()

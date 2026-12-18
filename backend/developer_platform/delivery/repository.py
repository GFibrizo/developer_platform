"""PostgreSQL ledger. No network calls or commits inside this adapter."""

import hashlib
import json
from uuid import uuid4

from psycopg.types.json import Jsonb
from sqlalchemy import text

from .domain import Conflict
from .policy import METHODS
from .rollout import STRATEGIES, TERMINAL, Event


class Ledger:
    def __init__(self, db):
        self.db = db

    def one(self, sql, **params):
        return self.db.execute(text(sql), params).mappings().one_or_none()

    def register(self, target, stable):
        self.one(
            "INSERT INTO delivery.targets VALUES (:t,:s,0) ON CONFLICT DO NOTHING RETURNING target",
            t=target,
            s=stable,
        )

    def target(self, target, lock=False):
        return self.one(
            "SELECT * FROM delivery.targets WHERE target=:t"
            + (" FOR UPDATE" if lock else ""),
            t=target,
        )

    def recent(self, target):
        return (
            self.db.execute(
                text(
                    "SELECT id,phase,created_at,finished FROM delivery.operations WHERE target=:t ORDER BY generation DESC LIMIT 20"
                ),
                {"t": target},
            )
            .mappings()
            .all()
        )

    def current(self, target):
        return self.one(
            "SELECT * FROM delivery.operations WHERE target=:t ORDER BY generation DESC LIMIT 1",
            t=target,
        )

    def preview(self, target, actor, strategy, review):
        t = self.target(target)
        if (
            strategy not in (METHODS if "action" in review else STRATEGIES)
            or not t
            or (review["baseline"] or {"number": 0})["number"] != t.stable
        ):
            raise Conflict("Unsupported or stale deployment")
        body = dict(
            **{k: v for k, v in review.items() if k != "steps"},
            steps=review.get("steps", METHODS[strategy]),
            strategy=strategy,
            actor=actor,
            target=target,
            generation=t.generation,
        )
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        return self.one(
            """INSERT INTO delivery.plans VALUES
                (:id,:t,:a,:g,:b,:c,:s,now()+interval '5 minutes',:review,:hash) RETURNING *""",
            id=uuid4(),
            t=target,
            a=actor,
            g=t.generation,
            b=t.stable,
            c=review["candidate"]["number"],
            s=strategy,
            review=Jsonb(body),
            hash=digest,
        )

    def previous(self, target, stable):
        return self.one(
            """SELECT p.baseline FROM delivery.operations o JOIN delivery.plans p ON p.id=o.plan_id
            WHERE o.target=:target AND o.phase='verified' AND p.candidate=:stable AND p.baseline<>0
            ORDER BY o.generation DESC LIMIT 1""",
            target=target,
            stable=stable,
        )

    def progress(self, op_id):
        row = self.one(
            "SELECT state FROM delivery.progress WHERE operation=:id", id=op_id
        )
        return row.state if row else {}

    def save_progress(self, op_id, state):
        self.db.execute(
            text("""INSERT INTO delivery.progress VALUES (:id,:state)
         ON CONFLICT(operation) DO UPDATE SET state=excluded.state"""),
            {"id": op_id, "state": Jsonb(state)},
        )

    def plan(self, plan_id):
        return self.one(
            "SELECT *, expires_at > clock_timestamp() AS valid FROM delivery.plans WHERE id=:id",
            id=plan_id,
        )

    def replay(self, actor, key, plan_id):
        op = self.one(
            "SELECT * FROM delivery.operations WHERE actor=:a AND request_key=:k",
            a=actor,
            k=key,
        )
        if op and op.plan_id != plan_id:
            raise Conflict("Request key already used for another plan")
        return op

    def confirm(self, plan_id, actor, key):
        plan = self.plan(plan_id)
        if not plan or plan.actor != actor:
            raise Conflict("Invalid plan")
        t = self.target(plan.target, lock=True)
        existing = self.replay(actor, key, plan_id)
        if existing:
            return existing
        current = self.current(t.target)
        if (
            not self.plan(plan_id).valid
            or t.generation != plan.generation
            or t.stable != plan.baseline
            or (current and not current.finished)
        ):
            raise Conflict("Stale, expired or busy target. Review again.")
        self.db.execute(
            text("UPDATE delivery.targets SET generation=generation+1 WHERE target=:t"),
            {"t": t.target},
        )
        op = self.one(
            """INSERT INTO delivery.operations(id,plan_id,target,generation,actor,request_key,phase)
             VALUES (:id,:p,:t,:g,:a,:k,'preflight') RETURNING *""",
            id=uuid4(),
            p=plan_id,
            t=t.target,
            g=t.generation + 1,
            a=actor,
            k=key,
        )
        self.db.execute(
            text("INSERT INTO delivery.jobs(operation) VALUES (:id)"), {"id": op.id}
        )
        self.emit(
            op.id,
            Event("DeploymentConfirmed", "preflight"),
            {"actor": actor, "plan": plan.hash},
        )
        return op

    def emit(self, op_id, event, payload):
        eid = self.db.scalar(
            text("""INSERT INTO delivery.events(operation,kind,payload)
          VALUES (:id,:kind,:payload) RETURNING id"""),
            {
                "id": op_id,
                "kind": event.kind,
                "payload": Jsonb(dict(**payload, phase=event.phase, version=1)),
            },
        )
        self.db.execute(
            text("INSERT INTO delivery.outbox(event) VALUES (:e)"), {"e": eid}
        )

    def publish(self):
        # The local subscriber materializes activity. Re-delivery by event ID is harmless.
        self.db.execute(
            text("""WITH claimed AS (
          SELECT event FROM delivery.outbox WHERE published_at IS NULL ORDER BY event LIMIT 50 FOR UPDATE SKIP LOCKED
        ), projected AS (
          INSERT INTO delivery.activity SELECT e.id,e.operation,e.kind,e.payload,e.happened_at
          FROM claimed c JOIN delivery.events e ON e.id=c.event ON CONFLICT DO NOTHING
        ) UPDATE delivery.outbox SET published_at=now() WHERE event IN (SELECT event FROM claimed)""")
        )

    def operation(self, op_id):
        return self.one(
            """SELECT o.*,p.baseline,p.candidate,p.strategy,p.review,j.attempts,j.error,j.lease,j.lease_until
            FROM delivery.operations o JOIN delivery.plans p ON p.id=o.plan_id
            LEFT JOIN delivery.jobs j ON j.operation=o.id WHERE o.id=:id""",
            id=op_id,
        )

    def activity(self, op_id):
        return (
            self.db.execute(
                text(
                    "SELECT * FROM delivery.activity WHERE operation=:id ORDER BY event DESC"
                ),
                {"id": op_id},
            )
            .mappings()
            .all()
        )

    def claim(self, seconds=8):
        row = self.one(
            """WITH next AS (
             SELECT operation FROM delivery.jobs WHERE due<=now() AND (lease_until IS NULL OR lease_until<=now())
             ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED)
             UPDATE delivery.jobs SET lease=:lease,lease_until=now()+:seconds*interval '1 second',
             attempts=attempts+1 WHERE operation IN (SELECT operation FROM next) RETURNING operation""",
            lease=uuid4(),
            seconds=seconds,
        )
        return self.operation(row.operation) if row else None

    def owns(self, op):
        return (
            self.one(
                """SELECT j.operation FROM delivery.jobs j JOIN delivery.operations o ON o.id=j.operation
           JOIN delivery.targets t ON t.target=o.target
           WHERE j.operation=:id AND j.lease=:l AND j.lease_until>clock_timestamp()
           AND o.generation=t.generation AND o.phase=:phase FOR UPDATE OF j""",
                id=op.id,
                l=op.lease,
                phase=op.phase,
            )
            is not None
        )

    def checkpoint(self, op, event, facts, delay=1, error=None):
        if not self.owns(op):
            raise Conflict("Lost lease")
        if event:
            self.transition(op, event, facts)
            if event.phase in TERMINAL or event.phase == "blocked":
                return
        self.db.execute(
            text("""UPDATE delivery.jobs SET lease=NULL,lease_until=NULL,error=:error,
            due=now()+:delay*interval '1 second' WHERE operation=:id"""),
            {"id": op.id, "delay": delay, "error": error},
        )

    def transition(self, op, event, facts):
        done = event.phase in TERMINAL
        self.db.execute(
            text("""UPDATE delivery.operations SET step=step+1,phase=:phase,finished=:done
              WHERE id=:id"""),
            {"phase": event.phase, "done": done, "id": op.id},
        )
        if event.phase == "verified":
            self.db.execute(
                text("UPDATE delivery.targets SET stable=:c WHERE target=:t"),
                {"c": op.candidate, "t": op.target},
            )
        if done or event.phase == "blocked":
            self.db.execute(
                text("DELETE FROM delivery.jobs WHERE operation=:id"), {"id": op.id}
            )
        self.emit(op.id, event, facts)

    def approve(self, op_id, actor):
        job = self.one(
            "SELECT * FROM delivery.jobs WHERE operation=:id FOR UPDATE", id=op_id
        )
        op = self.operation(op_id)
        if not job or op.phase != "paused":
            raise Conflict("No canary awaiting approval")
        if "action" in op.review:
            self.save_progress(op_id, {"index": 2})
        self.transition(op, Event("CanaryApproved", "promoting"), {"actor": actor})
        self.db.execute(
            text(
                "UPDATE delivery.jobs SET due=now(),lease=NULL,lease_until=NULL WHERE operation=:id"
            ),
            {"id": op_id},
        )

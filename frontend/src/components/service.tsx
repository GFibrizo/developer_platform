"use client";
import { useEffect, useState } from "react";
import {
  ArrowUpRight,
  CheckCircle2,
  GitBranch,
  History,
  Box,
  CloudUpload,
} from "lucide-react";
import { api } from "@/lib/local";
import type { components } from "@/lib/local-schema";
import { Button } from "@/components/ui/button";
import { Shell, Notice } from "./shell";
import ReleasePlan, { Change, methods } from "./release-plan";

type Model = components["schemas"];
type Env = Model["Environment"];
type Op = Model["Operation"];
const failed = (op: Op) => ["rejected", "recovered"].includes(op.phase);
function text(e: unknown) {
  return e instanceof Error ? e.message : "Could not reach the API.";
}
function phase(value: string) {
  return (
    <span
      className={
        "pill capitalize " +
        (value === "verified"
          ? "bg-ok/10 text-ok"
          : ["blocked", "rejected", "failed", "recovered"].includes(value)
            ? "bg-destructive/10 text-destructive"
            : "bg-accent text-primary")
      }
    >
      {value.replaceAll("_", " ")}
    </span>
  );
}

function Environment({
  env,
  staged,
  review,
}: {
  env: Env;
  staged: Env;
  review: (action: string) => void;
}) {
  const staging = env.target.endsWith(".staging");
  const title = staging ? "Staging" : "Production";
  const { stable: s, operation: op, observed: obs } = env;
  const canDeploy =
    env.allowed && (!op || op.finished) && op?.phase !== "blocked";
  const promote =
    !staging && staged.stable && staged.stable.digest !== s?.digest;
  const retry = op && failed(op);
  return (
    <section
      aria-label={title}
      className="surface flex min-w-0 flex-col gap-4 p-5"
    >
      <header className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-base font-semibold">
          {staging ? (
            <Box className="size-4 text-primary" />
          ) : (
            <CloudUpload className="size-4 text-primary" />
          )}
          {title}
        </h2>
        {op && <a href={"?operation=" + op.id}>{phase(op.phase)}</a>}
      </header>
      {s ? (
        <div>
          <div className="flex flex-wrap items-center gap-2 text-lg font-medium">
            <CheckCircle2 className="size-4 text-ok" />#{s.number} ·{" "}
            {s.settings}
            {env.url && (
              <a
                className="ml-auto flex items-center gap-1 text-xs text-primary hover:underline"
                href={env.url}
                target="_blank"
                rel="noreferrer"
              >
                Open {title.toLowerCase()}
                <ArrowUpRight className="size-4" />
              </a>
            )}
          </div>
          <div className="mono mt-2 flex flex-wrap gap-x-1 text-muted-foreground">
            <span>Last verified · {s.revision.slice(0, 9)}</span>
            <span>{s.digest?.slice(0, 19)}</span>
          </div>
        </div>
      ) : (
        <p className="text-muted-foreground">
          {staging
            ? "Waiting for a verified build."
            : "No production release yet."}
        </p>
      )}
      {!obs ? (
        <p role="status">Current route unknown</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {Object.entries(obs.counts).map(([k, n]) => (
            <div key={k} className="rounded-lg bg-muted px-3 py-2 text-xs">
              #{k} · {obs.healthy[k] ?? 0}/{n} healthy{" "}
              {obs.weights[k] != null && " · " + obs.weights[k] + "% traffic"}
              {op?.phase === "analyzing" && (
                <p>
                  {obs.metrics[k]?.requests ?? 0} requests ·{" "}
                  {obs.metrics[k]?.errors ?? 0} errors · p95{" "}
                  {obs.metrics[k]?.p95 ?? "—"} ms
                </p>
              )}
            </div>
          ))}
        </div>
      )}
      <div className="mt-auto flex flex-wrap items-center gap-2 border-t pt-4">
        {canDeploy ? (
          <>
            {retry && (
              <Button size="sm" onClick={() => review("retry")}>
                Retry release
              </Button>
            )}
            {promote && (
              <Button
                size="sm"
                variant={retry ? "outline" : "default"}
                onClick={() => review("promote")}
              >
                Promote staging
              </Button>
            )}
            {s && !staging && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => review("config")}
              >
                Change settings
              </Button>
            )}
            {env.previous && !staging && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => review("rollback")}
              >
                Roll back
              </Button>
            )}
            {staging && !retry && (
              <p className="eyebrow">
                New commits to main deploy automatically.
              </p>
            )}
            {!staging && !s && !promote && !retry && (
              <p className="eyebrow">Verify staging to unlock production.</p>
            )}
          </>
        ) : (
          <p className="eyebrow">
            {!env.allowed
              ? "Read-only access"
              : op?.phase === "blocked"
                ? "Resolve the route conflict before deploying."
                : "Deployment in progress"}
          </p>
        )}
      </div>
    </section>
  );
}

function Activity({
  op,
  env,
  refresh,
}: {
  op: Op;
  env: Env;
  refresh: () => void;
}) {
  const [error, fail] = useState(""),
    [pending, setPending] = useState(false);
  async function approve() {
    setPending(true);
    fail("");
    try {
      await api("operations/" + op.id + "/approve", {});
      refresh();
    } catch (e) {
      fail(text(e));
      setPending(false);
    }
  }
  return (
    <section
      aria-label="Deployment activity"
      className="surface min-w-0 space-y-4 p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold">
          <History className="size-4 text-primary" />
          Deployment activity
        </h2>
        <span role="status">{phase(op.phase)}</span>
      </div>
      <p className="break-words">
        {op.review.target} · {methods[op.strategy]} · #{op.candidate} ·{" "}
        {op.actor}
      </p>
      {op.phase === "paused" && (
        <div className="space-y-2 rounded-xl bg-muted p-4">
          <p>
            5% of requests go to the candidate. A maintainer must approve the
            switch to 100%.
          </p>
          {env.allowed && (
            <Button disabled={pending} onClick={approve}>
              Approve 100% traffic
            </Button>
          )}
        </div>
      )}
      {op.phase === "analyzing" && (
        <div className="space-y-2 rounded-xl bg-muted p-4">
          <p>
            Waiting for samples from both releases. Generate local traffic
            within 45 seconds.
          </p>
          <code className="mono break-all">
            make exercise APP={op.review.target.split(".")[0]} MODE=load
          </code>
        </div>
      )}
      {(op.error || error) && (
        <p role="alert" className="text-destructive">
          {error || op.error}
        </p>
      )}
      <details className="rounded-xl border p-3">
        <summary className="cursor-pointer font-medium text-primary">
          Compare code and settings
        </summary>
        <div className="mt-3">
          <Change review={op.review} />
        </div>
      </details>
      <ol className="divide-y">
        {op.events.map((e) => (
          <li
            key={e.event}
            className="flex flex-wrap justify-between gap-1 py-2.5 text-xs"
          >
            <span>
              {e.kind.replace(/([a-z])([A-Z])/g, "$1 $2")}
              {e.payload.actor && " · " + e.payload.actor}
              {e.payload.plan && (
                <span className="mono" title={e.payload.plan}>
                  {" "}
                  · {e.payload.plan.slice(0, 10)}
                </span>
              )}
              {e.payload.evidence && (
                <span className="text-muted-foreground">
                  {" "}
                  · Evidence {e.payload.evidence}
                </span>
              )}
            </span>
            <span className="mono">
              {Object.entries(
                op.strategy === "rolling"
                  ? e.payload.counts || {}
                  : e.payload.weights || {},
              )
                .map(
                  ([k, v]) =>
                    "#" +
                    k +
                    " · " +
                    v +
                    (op.strategy === "rolling" ? " replicas" : "%"),
                )
                .join(" / ")}
            </span>
            <time className="text-muted-foreground">
              {new Date(e.happened_at).toLocaleTimeString()}
            </time>
          </li>
        ))}
      </ol>
    </section>
  );
}

export default function Service({ name }: { name: string }) {
  const [service, setService] = useState<
    Model["Imported"] | Model["EmptyWorkspace"]
  >();
  const [selected, setSelected] = useState<Op>();
  const [error, fail] = useState(""),
    [version, bump] = useState(0);
  const [draft, setDraft] = useState<{ env: Env; action: string }>();
  const refresh = () => bump((v) => v + 1);
  useEffect(() => {
    let active = true,
      timer: ReturnType<typeof setTimeout>;
    const id = new URLSearchParams(location.search).get("operation");
    async function poll() {
      try {
        const [data, operation] = await Promise.all([
          api<Model["Imported"] | Model["EmptyWorkspace"]>(
            "apps/" + encodeURIComponent(name),
          ),
          id ? api<Op>("operations/" + encodeURIComponent(id)) : null,
        ]);
        if (operation && operation.review.target.split(".")[0] !== name)
          throw Error("This operation belongs to another app.");
        if (active) {
          setService(data);
          setSelected(operation ?? undefined);
          fail("");
        }
      } catch (e) {
        if (active) fail(text(e));
      }
      if (active) timer = setTimeout(poll, 1200);
    }
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [name, version]);
  if (error || !service)
    return (
      <Shell name={name}>
        {error ? (
          <Notice error={error} reload={refresh} />
        ) : (
          <p>Loading app…</p>
        )}
      </Shell>
    );
  const header = (
    <div>
      <h1 className="text-3xl font-semibold tracking-tight">
        {service.app.name}
      </h1>
      <p className="mt-2 flex flex-wrap items-center gap-1.5 text-muted-foreground">
        <GitBranch className="size-4" />
        {service.app.repository} · {service.app.branch} · {service.app.team}
      </p>
    </div>
  );
  if (!("production" in service))
    return (
      <Shell name={name}>
        {header}
        <section className="surface space-y-3 p-6">
          No deployments yet. This catalog entry has no connected runtime.
        </section>
      </Shell>
    );
  const { production, staging, builds } = service;
  const envs = [staging, production];
  const history = envs
    .flatMap((env) =>
      env.history.map((row) => ({ ...row, env: env.target.split(".")[1] })),
    )
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
  const op =
    selected ??
    (production.operation && !production.operation.finished
      ? production.operation
      : envs.find((e) => e.operation?.id === history[0]?.id)?.operation);
  return (
    <Shell name={name}>
      {header}
      <div className="grid gap-4 md:grid-cols-2">
        {envs.map((env) => (
          <Environment
            key={env.target}
            env={env}
            staged={staging}
            review={(action) => setDraft({ env, action })}
          />
        ))}
      </div>
      <div className="grid items-start gap-4 lg:grid-cols-[1.5fr_1fr]">
        {op ? (
          <Activity
            key={op.id}
            op={op}
            env={op.review.target === production.target ? production : staging}
            refresh={refresh}
          />
        ) : (
          <section className="surface p-6">
            Your first deployment will appear here when the build succeeds.
          </section>
        )}
        <aside className="min-w-0 space-y-4">
          <section aria-label="Builds" className="surface p-5">
            <h2 className="mb-2 text-base font-semibold">Builds</h2>
            <ol className="divide-y">
              {builds.map((b) => (
                <li key={b.id} className="space-y-1 py-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="mono">
                      {b.sha.slice(0, 9)} · attempt {b.attempts}
                    </span>
                    {phase(b.status === "staged" ? "published" : b.status)}
                  </div>
                  {b.digest && (
                    <p className="mono break-all text-muted-foreground">
                      {b.digest}
                    </p>
                  )}
                  {b.error && (
                    <p className="break-all text-destructive">{b.error}</p>
                  )}
                </li>
              ))}
            </ol>
          </section>
          <section className="surface p-5">
            <h2 className="mb-2 text-base font-semibold">Release history</h2>
            <ul className="divide-y">
              {history.map((h) => (
                <li key={h.id}>
                  <a
                    className={
                      "flex flex-wrap items-center justify-between gap-2 py-3 text-xs hover:underline " +
                      (h.id === op?.id ? "text-primary" : "")
                    }
                    href={"?operation=" + h.id}
                  >
                    <span className="capitalize">
                      {h.env} · {new Date(h.created_at).toLocaleString()}
                    </span>
                    {phase(h.phase)}
                  </a>
                </li>
              ))}
            </ul>
          </section>
        </aside>
      </div>
      {draft && (
        <ReleasePlan
          {...draft}
          close={() => setDraft(undefined)}
          accepted={(result) => {
            setDraft(undefined);
            location.assign("?operation=" + result.id);
          }}
        />
      )}
    </Shell>
  );
}

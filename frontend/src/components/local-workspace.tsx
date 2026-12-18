"use client";

import { useEffect, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Database,
  GitBranch,
  Globe2,
  Layers2,
  Moon,
  ClipboardList,
  Sun,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import type { components } from "@/lib/local-schema";

type Model = components["schemas"];
type Workspace = Model["LocalWorkspace"];
type Operation = Model["Operation"];

import { api } from "@/lib/local";
function time(value: string) {
  return new Date(value).toLocaleTimeString();
}
function label(phase: string) {
  return phase.replaceAll("_", " ").replace(/^./, (s) => s.toUpperCase());
}
function Evidence({ op }: { op: Operation }) {
  return (
    <div className="divide-y">
      {op.events.length === 0 && (
        <p className="p-5 text-muted-foreground">
          Waiting for the activity projection…
        </p>
      )}
      {op.events.map((e) => {
        const facts = e.payload;
        const status = facts.probes?.[op.candidate]?.status;
        return (
          <div
            key={e.event}
            id={"event-" + e.event}
            className="flex gap-3 px-5 py-4"
          >
            <span
              className={
                "mt-1.5 size-2 shrink-0 rounded-full " +
                (status === 503 ? "bg-destructive" : "bg-primary")
              }
            />
            <div className="grow">
              <p className="font-medium">
                {e.kind.replace(/([a-z])([A-Z])/g, "$1 $2")}
              </p>
              <div className="mt-1 text-xs leading-5 text-muted-foreground">
                {facts.evidence ? (
                  <>
                    Probe #{facts.evidence} · Release {op.candidate} · HTTP{" "}
                    {status} · {facts.route?.weight42}% to #42
                  </>
                ) : (
                  <>
                    #{op.baseline} → #{op.candidate} · {op.actor}
                  </>
                )}
              </div>
            </div>
            <time className="eyebrow shrink-0">{time(e.happened_at)}</time>
          </div>
        );
      })}
    </div>
  );
}

function ReleaseSummary({ op, data }: { op: Operation; data: Workspace }) {
  const { baseline, candidate } = op.review;
  const last = op.events.find((e) => e.payload.evidence);
  const status = last?.payload.probes?.[op.candidate]?.status;
  const traffic = last?.payload.route?.weight42;
  const changes = [
    ["Commit", baseline?.revision, candidate.revision],
    ["Settings", baseline?.settings, candidate.settings],
  ];
  const description: Record<string, string> = {
    rejected: "The candidate failed its private check before traffic moved.",
    recovered:
      "A check failed after traffic moved. The previous route was restored and verified.",
    paused:
      "The canary is waiting for approval. Private checks are still running.",
    verified: "The endpoint and settings matched the reviewed candidate.",
    blocked:
      "The deployment stopped. Check the route and operation history before proceeding.",
  };
  return (
    <aside aria-label="Release summary" className="surface space-y-4 p-5">
      <h2 className="flex items-center gap-2 font-semibold">
        <ClipboardList className="size-4 text-primary" /> Release summary
      </h2>
      <p className="leading-6">
        {description[op.phase] ??
          "The worker is checking this deployment. Follow its progress in the timeline."}
      </p>
      {last && (
        <div className="space-y-2 rounded-xl bg-muted p-3 text-xs">
          <div className="flex justify-between gap-2">
            <span>Probe · #{candidate.number}</span>
            <span
              className={
                status && status >= 400
                  ? "font-semibold text-destructive"
                  : "font-medium"
              }
            >
              {status ? "HTTP " + status : "Unknown"}
            </span>
          </div>
          {traffic !== undefined && (
            <div className="flex justify-between gap-2">
              <span>Traffic at check</span>
              <span>
                #41 · {100 - traffic}% &nbsp; #42 · {traffic}%
              </span>
            </div>
          )}
          <a
            className="inline-block text-primary hover:underline"
            href={"#event-" + last.event}
          >
            Inspect probe #{last.payload.evidence} ↗
          </a>
        </div>
      )}
      <details className="border-t pt-3">
        <summary className="cursor-pointer font-medium text-primary">
          Compare changes
        </summary>
        <table className="mt-3 w-full text-left text-xs">
          <thead>
            <tr>
              <th scope="col">Release</th>
              <th scope="col">#{baseline?.number}</th>
              <th scope="col">#{candidate.number}</th>
            </tr>
          </thead>
          <tbody>
            {changes.map(([field, before, after]) => (
              <tr className="border-t" key={field}>
                <th className="py-2 font-medium" scope="row">
                  {field}
                </th>
                <td className="mono">{before}</td>
                <td className="mono">{after}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      {data.operation?.id === op.id &&
        data.observed?.probes["42"]?.status === 503 && (
          <p className="text-xs leading-5 text-muted-foreground">
            To restore the local test dependency, run{" "}
            <code className="font-semibold">make healthy</code> in the repo,
            then check the probe again.
          </p>
        )}
    </aside>
  );
}

export default function LocalWorkspace() {
  const [data, setData] = useState<Workspace>();
  const [history, setHistory] = useState<Operation>();
  const [strategy, setStrategy] = useState("blue-green");
  const [plan, setPlan] = useState<Model["Prepared"]>();
  const [loading, setLoading] = useState(false);
  const [offline, setOffline] = useState("");
  const [error, setError] = useState("");
  const [dark, setDark] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const theme = localStorage.getItem("platform-theme");
    setDark(
      theme
        ? theme === "dark"
        : matchMedia("(prefers-color-scheme: dark)").matches,
    );
  }, []);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);
  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const sync = async () => {
      try {
        const next = await api<Workspace>("apps/orders-api");
        const id = new URLSearchParams(location.search).get("operation");
        const selected =
          id && id !== next.operation?.id
            ? await api<Operation>("operations/" + encodeURIComponent(id))
            : undefined;
        if (selected && selected.review.target !== next.target) {
          throw Error("This operation belongs to another app.");
        }
        if (alive) {
          setData(next);
          setHistory(selected);
          setOffline("");
        }
      } catch (e) {
        if (alive) setOffline(e instanceof Error ? e.message : "Disconnected");
      }
      if (alive) timer = setTimeout(sync, 1200);
    };
    void sync();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [refresh]);
  async function run(action: () => Promise<void>) {
    if (loading) return;
    setLoading(true);
    setError("");
    try {
      await action();
      setRefresh((x) => x + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Change unavailable");
      setPlan(undefined);
    } finally {
      setLoading(false);
    }
  }
  if (!data || offline)
    return (
      <main className="mx-auto max-w-lg px-4 py-24">
        <div className="surface space-y-4 p-6">
          <p>{offline || "Loading local workspace…"}</p>
          {offline && (
            <>
              <Button onClick={() => setRefresh((x) => x + 1)}>
                Reconnect
              </Button>{" "}
              <a href="/apps/orders-api">Latest operation</a>
            </>
          )}
        </div>
      </main>
    );
  const live = data.operation;
  const op = history || live;
  const obs = data.observed;
  const weight = obs?.route.weight42;
  const busy = loading || !data.allowed || !obs;
  const review = plan?.review;
  return (
    <>
      <header className="border-b bg-card">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 sm:px-8">
          <div className="tile grid size-8 place-items-center rounded-[10px] text-white">
            <Layers2 className="size-5" />
          </div>
          <a className="font-semibold hover:text-primary" href="/">
            My apps
          </a>
          <span className="hidden text-muted-foreground sm:inline">
            /　{data.app.team}
          </span>
          <span className="pill ml-auto bg-muted text-muted-foreground">
            <Database className="size-3.5" />
            Local · PostgreSQL
          </span>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Toggle theme"
            onClick={() => {
              localStorage.setItem("platform-theme", dark ? "light" : "dark");
              setDark(!dark);
            }}
          >
            {dark ? <Sun /> : <Moon />}
          </Button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-9 sm:px-8">
        <div className="mb-7 flex flex-wrap items-center justify-between gap-5">
          <div>
            <h1 className="text-3xl font-semibold tracking-tight">
              {data.app.name}
            </h1>
            <p className="mt-2 flex items-center gap-2 text-muted-foreground">
              <GitBranch className="size-4" />
              {data.app.repository} · {data.app.branch}
            </p>
          </div>
          {!history && data.allowed && live?.finished && (
            <div className="flex flex-wrap gap-2">
              <select
                aria-label="Strategy"
                value={strategy}
                onChange={(e) => setStrategy(e.target.value)}
                className="rounded-lg border bg-card px-3 py-2"
              >
                <option value="blue-green">Blue-Green</option>
                <option value="canary">Canary · 5%</option>
              </select>
              <Button
                disabled={busy}
                onClick={() =>
                  run(async () =>
                    setPlan(
                      await api("environments/" + data.target + "/plans", {
                        strategy,
                      }),
                    ),
                  )
                }
              >
                Review {data.candidate === 41 ? "rollback" : "retry"}{" "}
                <ArrowRight />
              </Button>
            </div>
          )}
          {!history && data.allowed && live?.phase === "paused" && (
            <Button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await api("operations/" + live.id + "/approve", {});
                })
              }
            >
              Approve 100% traffic <ArrowRight />
            </Button>
          )}
          {history && (
            <a className="text-primary" href="/apps/orders-api">
              Return to latest operation →
            </a>
          )}
        </div>
        {error && (
          <p role="alert" className="mb-4 text-destructive">
            {error}
          </p>
        )}
        <div className="grid items-start gap-5 min-[900px]:grid-cols-[minmax(0,1.85fr)_minmax(310px,1fr)]">
          <div className="min-w-0 space-y-5">
            <section className="surface space-y-4 p-5">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 font-semibold">
                  <Globe2 className="size-4" />
                  Production
                </h2>
                <span className="eyebrow">
                  {obs && data.observed_at
                    ? "Observed " + time(data.observed_at)
                    : "Stale · routing unknown"}
                </span>
              </div>
              <div className="flex items-end justify-between">
                {[41, 42].map((n) => (
                  <div key={n} className={n === 42 ? "text-right" : ""}>
                    <p className="text-xl font-semibold">
                      #{n}{" "}
                      <span className="font-mono text-sm text-muted-foreground">
                        {weight === undefined
                          ? "—"
                          : (n === 42 ? weight : 100 - weight) + "%"}
                      </span>
                    </p>
                    <span
                      className={
                        "mono " +
                        (obs?.probes[n].status === 503
                          ? "text-destructive"
                          : "text-muted-foreground")
                      }
                    >
                      {obs
                        ? obs.probes[n].settings + " · " + obs.probes[n].status
                        : "Unknown"}
                    </span>
                  </div>
                ))}
              </div>
              <div
                className={
                  "h-2 overflow-hidden rounded-full " +
                  (obs ? "bg-primary" : "bg-muted")
                }
              >
                <div
                  className="h-full bg-ok transition-all"
                  style={{
                    width: weight === undefined ? 0 : 100 - weight + "%",
                  }}
                />
              </div>
              <div className="flex flex-wrap justify-between gap-2 text-xs text-muted-foreground">
                <span className="flex items-center gap-1.5">
                  <CheckCircle2 className="size-3.5 text-ok" />
                  Last verified #{data.stable}
                </span>
                <span>
                  Staging{" "}
                  {obs
                    ? "#" + obs.staging.release + " · " + obs.staging.status
                    : "unknown"}
                </span>
              </div>
            </section>
            {op && (
              <section className="surface">
                <div className="space-y-2 border-b p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="font-semibold">
                      #{op.baseline} → #{op.candidate} ·{" "}
                      {op.strategy === "canary" ? "Canary" : "Blue-Green"}
                    </h2>
                    <span className="pill bg-accent text-primary" role="status">
                      {label(op.phase)}
                    </span>
                  </div>
                  <a
                    href={"?operation=" + op.id}
                    className="mono text-muted-foreground hover:underline"
                  >
                    Operation {op.id.slice(0, 8)} ↗
                  </a>
                  {op.error && <p className="text-destructive">{op.error}</p>}
                </div>
                <Evidence op={op} />
              </section>
            )}
          </div>
          <div className="space-y-5">
            {op && <ReleaseSummary key={op.id} op={op} data={data} />}
            <section className="surface p-5">
              <h2 className="mb-2 font-semibold">Recent operations</h2>
              {data.history.map((item) => (
                <a
                  className="flex items-center justify-between gap-3 border-t py-3 hover:text-primary"
                  href={"?operation=" + item.id}
                  key={item.id}
                >
                  <span>{label(item.phase)}</span>
                  <span className="mono text-muted-foreground">
                    {time(item.created_at)} ↗
                  </span>
                </a>
              ))}
            </section>
          </div>
        </div>
        <Dialog
          open={!!plan}
          onOpenChange={(open) => {
            if (!open) setPlan(undefined);
          }}
        >
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Review production change</DialogTitle>
              <DialogDescription>
                {data.app.name} · Local Docker services
              </DialogDescription>
            </DialogHeader>
            {review && plan && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  {[review.baseline!, review.candidate].map((s) => (
                    <div
                      key={s.number}
                      className="rounded-xl border p-4 leading-6"
                    >
                      <strong>
                        #{s.number} · {s.settings}
                      </strong>
                      <div className="mono mt-2">{s.revision}</div>
                      {s.digest && (
                        <div
                          title={s.digest}
                          className="mono mt-1 text-muted-foreground"
                        >
                          {s.digest.slice(0, 16)}…
                        </div>
                      )}
                    </div>
                  ))}
                </div>
                <p>
                  {review.strategy === "canary" ? "Canary" : "Blue-Green"} ·{" "}
                  {review.steps.join("% → ")}%
                </p>
                <p className="text-muted-foreground">
                  {review.gates.join(" · ")}. Recovery target #
                  {review.baseline!.number}.
                </p>
                <p className="eyebrow">
                  Plan {plan.hash.slice(0, 10)} · Expires{" "}
                  {time(plan.expires_at)}
                </p>
                <DialogFooter>
                  <Button variant="outline" onClick={() => setPlan(undefined)}>
                    Cancel
                  </Button>
                  <Button
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        const result = await api<Model["Accepted"]>(
                          "plans/" + plan.id + "/confirm",
                          {},
                          plan.id,
                        );
                        window.history.replaceState(
                          null,
                          "",
                          "?operation=" + result.id,
                        );
                        setPlan(undefined);
                      })
                    }
                  >
                    Confirm deployment
                  </Button>
                </DialogFooter>
              </>
            )}
          </DialogContent>
        </Dialog>
      </main>
    </>
  );
}

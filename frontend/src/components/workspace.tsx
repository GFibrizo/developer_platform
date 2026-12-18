"use client";

import { useEffect, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  CircleDashed,
  FlaskConical,
  GitBranch,
  GitCommitHorizontal,
  Globe2,
  Layers2,
  Moon,
  Radio,
  RotateCcw,
  ClipboardList,
  Sun,
  Workflow,
  XCircle,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ActiveRollout, Comparison, Progress, SelectStrategy } from "./rollout";
import { cn } from "@/lib/utils";
import { readWorkspace, send, type WorkspaceData } from "@/lib/api";

type Panel = "review" | "comparison" | "evidence" | null;
type Update = Promise<WorkspaceData>;

function Environment({
  release,
  active,
}: {
  release: WorkspaceData["stable"];
  active?: boolean;
}) {
  const production = release.environment === "production";
  const Icon = production ? Globe2 : FlaskConical;
  return (
    <div className="surface p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-medium capitalize">
          <Icon className="size-4 text-muted-foreground" />
          {release.environment}
        </div>
        <span
          className={cn(
            "pill",
            active ? "bg-accent text-primary" : "bg-ok/10 text-ok",
          )}
        >
          <span className="size-1.5 rounded-full bg-current" />
          {active ? "Updating" : "Healthy"}
        </span>
      </div>
      <div className="mt-6 flex items-center gap-3">
        <span className="text-2xl font-semibold tracking-tight">
          #{release.number}
        </span>
        <span className="mono inline-flex items-center gap-1 rounded-md bg-muted px-2 py-1 text-muted-foreground">
          <GitCommitHorizontal className="size-3.5" />
          {release.commit}
        </span>
      </div>
      <div className="mt-3 flex items-center justify-between gap-2 border-t pt-3 text-xs text-muted-foreground">
        <span>{active ? "Recovery point" : "Verified release"}</span>
        <span className="mono">{release.settings}</span>
      </div>
    </div>
  );
}

function ReleaseSummary({
  data,
  openEvent,
}: {
  data: WorkspaceData;
  openEvent: (index: number) => void;
}) {
  const { delivery, stable, candidate } = data;
  const index = delivery.initial ? 1 : 0;
  const event = delivery.history[index];
  return (
    <aside
      aria-label="Release summary"
      className="surface min-w-0 space-y-4 p-5"
    >
      <h2 className="flex items-center gap-2 font-semibold">
        <ClipboardList className="size-4 text-primary" /> Release summary
      </h2>
      <div className="space-y-2 rounded-xl bg-muted p-4" aria-live="polite">
        <p className="font-semibold">{event.title}</p>
        <p className="leading-6 text-muted-foreground">{event.detail}</p>
      </div>
      <dl className="space-y-2">
        <div className="flex justify-between">
          <dt>Last verified</dt>
          <dd>#{stable.number}</dd>
        </div>
        <div className="flex justify-between">
          <dt>Candidate</dt>
          <dd>#{candidate.number}</dd>
        </div>
      </dl>
      <div className="flex flex-wrap gap-2 border-t pt-4">
        <Button variant="outline" size="sm" onClick={() => openEvent(index)}>
          <Radio />
          {delivery.initial ? "Failed probe" : "Latest event"}
        </Button>
        {delivery.initial && (
          <Button variant="outline" size="sm" onClick={() => openEvent(0)}>
            Stable route
          </Button>
        )}
      </div>
    </aside>
  );
}

export default function Workspace() {
  const [data, setData] = useState<WorkspaceData>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const [event, setEvent] = useState(0);
  const [tab, setTab] = useState("overview");
  const [strategy, setStrategy] = useState("");
  const [dark, setDark] = useState(false);

  async function update(pending: Update) {
    setError("");
    setBusy(true);
    try {
      setData(await pending);
      setPanel(null);
    } catch (cause) {
      setPanel(null);
      setError(
        cause instanceof Error
          ? cause.message
          : "Could not update the workspace.",
      );
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    const preference = localStorage.getItem("platform-theme");
    setDark(
      preference
        ? preference === "dark"
        : matchMedia("(prefers-color-scheme:dark)").matches,
    );
    void update(readWorkspace());
  }, []);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  const warning = error && (
    <div
      role="alert"
      className="my-5 flex items-center justify-between gap-4 rounded-xl border border-destructive/30 bg-card p-4 text-destructive"
    >
      {error}
      <Button variant="outline" onClick={() => update(readWorkspace())}>
        Refresh
      </Button>
    </div>
  );
  if (!data)
    return (
      <div className="mx-auto max-w-xl px-4 py-20">
        {warning || "Loading release workspace…"}
      </div>
    );
  const { app, delivery, stable, candidate, staging } = data;
  const { history, revision } = delivery;
  const active = !!delivery.strategy;
  const choices = data.strategies.filter((item) => item.production_update);
  const selected = choices.find((item) => item.key === strategy) ?? choices[0];
  const detail = history[event] ?? history[0];
  const openEvent = (i: number) => {
    setEvent(i);
    setPanel("evidence");
  };
  function review(key?: string) {
    setStrategy(
      key ?? (delivery.action === "Retry" ? "canary-safe" : "blue-green"),
    );
    setPanel("review");
  }
  return (
    <>
      <header className="border-b bg-card">
        <div className="mx-auto flex h-16 max-w-[1240px] items-center gap-2 px-4 sm:gap-4 sm:px-8">
          <div className="mr-1 flex items-center gap-2 font-semibold tracking-tight">
            <div className="tile grid size-8 place-items-center rounded-[10px] text-white">
              <Layers2 className="size-5" />
            </div>
            <span className="hidden text-base min-[370px]:inline">
              Platform
            </span>
          </div>
          <span className="hidden text-border sm:inline">/</span>
          <span className="hidden font-medium text-muted-foreground sm:inline">
            {app.team}
          </span>
          <div className="grow" />
          <span className="pill bg-muted text-muted-foreground">
            <FlaskConical className="size-3.5" />
            Local demo
          </span>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Reset demo"
            title="Reset demo"
            disabled={busy}
            onClick={() => {
              setTab("overview");
              void update(send("/v1/demo/reset", { revision }));
            }}
          >
            <RotateCcw />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            title="Toggle theme"
            aria-label="Toggle theme"
            onClick={() => {
              localStorage.setItem("platform-theme", dark ? "light" : "dark");
              setDark(!dark);
            }}
          >
            {dark ? <Sun /> : <Moon />}
          </Button>
          <span
            className="hidden size-8 place-items-center rounded-full bg-accent text-xs font-semibold text-primary sm:grid"
            title="Demo maintainer"
          >
            DM
          </span>
        </div>
      </header>
      <main className="mx-auto max-w-[1240px] px-4 py-7 sm:px-8 sm:py-10">
        <div className="mb-7 flex flex-wrap items-center justify-between gap-5">
          <div>
            <div className="flex items-center gap-3">
              <h1 className="text-3xl font-semibold tracking-[-0.045em] sm:text-4xl">
                {app.name}
              </h1>
              <Badge
                variant="outline"
                className="bg-card text-muted-foreground"
              >
                HTTP service
              </Badge>
            </div>
            <div className="mt-2 flex items-center gap-2 text-[13px] text-muted-foreground">
              <GitBranch className="size-4" />
              {app.repository}
              <span>·</span>
              <span className="mono">{app.branch}</span>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              className="bg-card"
              onClick={() => setPanel("comparison")}
            >
              Compare changes
            </Button>
            {!active && (
              <Button disabled={busy} onClick={() => review()}>
                Review {delivery.action === "Retry" ? "retry" : "rollback"}
                <ArrowRight />
              </Button>
            )}
          </div>
        </div>
        {warning}
        <ActiveRollout
          data={data}
          busy={busy}
          check={(signal) =>
            update(send("/v1/demo/check", { revision, signal }))
          }
        />
        <div className="grid items-start gap-6 min-[900px]:grid-cols-[minmax(0,1.85fr)_minmax(325px,1fr)]">
          <Tabs value={tab} onValueChange={setTab} className="min-w-0 gap-5">
            <TabsList
              variant="line"
              className="h-11 w-full justify-start gap-3 rounded-none border-b"
            >
              <TabsTrigger value="overview" className="flex-none">
                <Layers2 />
                Overview
              </TabsTrigger>
              <TabsTrigger value="strategies" className="flex-none">
                <Workflow />
                Strategies
              </TabsTrigger>
            </TabsList>
            <TabsContent value="overview" className="space-y-5">
              <div className="grid gap-4 min-[550px]:grid-cols-2">
                <Environment release={stable} active={active} />
                <Environment release={staging} />
              </div>
              <section className="surface">
                <div className="flex items-center justify-between border-b px-5 py-4">
                  <h2 className="text-[15px] font-semibold">
                    Release activity
                  </h2>
                  <span className="eyebrow">UTC</span>
                </div>
                {history.map((record, i) => {
                  const [Icon, tint] =
                    record.status === "failed"
                      ? ([
                          XCircle,
                          "text-destructive bg-destructive/10",
                        ] as const)
                      : record.status === "success"
                        ? ([CheckCircle2, "text-ok bg-ok/10"] as const)
                        : ([CircleDashed, "text-primary bg-accent"] as const);
                  return (
                    <button
                      key={i}
                      onClick={() => openEvent(i)}
                      className="flex w-full items-center gap-3 border-b px-4 py-4 text-left last:rounded-b-2xl last:border-0 hover:bg-muted/60 sm:px-5"
                    >
                      <span
                        className={cn(
                          "grid size-8 shrink-0 place-items-center rounded-full",
                          tint,
                        )}
                      >
                        <Icon className="size-4" />
                      </span>
                      <span className="grow">
                        <span className="block font-medium">
                          {record.title}
                        </span>
                        <span className="mt-0.5 block text-xs leading-5 text-muted-foreground">
                          {record.detail}
                        </span>
                      </span>
                      <span className="mono text-muted-foreground">
                        {record.time}
                      </span>
                      <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
                    </button>
                  );
                })}
              </section>
            </TabsContent>
            <TabsContent value="strategies" className="space-y-3">
              {data.strategies.map((item) => (
                <div className="surface space-y-3 p-5" key={item.key}>
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="font-semibold">{item.name}</h2>
                    {!item.production_update ? (
                      <Badge variant="secondary">Special workflow</Badge>
                    ) : (
                      <Button
                        disabled={active || busy}
                        variant="outline"
                        size="sm"
                        onClick={() => review(item.key)}
                      >
                        Review
                        <ArrowRight />
                      </Button>
                    )}
                  </div>
                  <p className="text-muted-foreground">{item.description}</p>
                  <Progress strategy={item} />
                </div>
              ))}
            </TabsContent>
          </Tabs>
          <ReleaseSummary data={data} openEvent={openEvent} />
        </div>
        <div className="mt-7 text-center text-xs text-muted-foreground">
          Local simulation · Changes stay in the demo workspace
        </div>
      </main>
      <Dialog
        open={!!panel}
        onOpenChange={(open) => {
          if (!open) setPanel(null);
        }}
      >
        <DialogContent className="max-h-[90dvh] overflow-y-auto bg-card sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>
              {panel === "evidence"
                ? detail.title
                : panel === "comparison"
                  ? "Compare releases"
                  : delivery.action + " · #" + candidate.number}
            </DialogTitle>
            <DialogDescription>
              {app.name} ·{" "}
              {panel === "evidence" ? detail.time + " UTC" : "Production"} ·
              Local demo
            </DialogDescription>
          </DialogHeader>
          {panel === "evidence" ? (
            <p className="rounded-lg bg-muted p-4">{detail.detail}</p>
          ) : (
            <Comparison data={data} />
          )}
          {panel === "review" && (
            <SelectStrategy
              items={choices}
              selected={selected}
              onChange={setStrategy}
            />
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setPanel(null)}>
              {panel === "review" ? "Cancel" : "Close"}
            </Button>
            {panel === "review" && (
              <Button
                disabled={busy}
                onClick={() => {
                  setTab("overview");
                  void update(
                    send("/v1/demo/confirm", {
                      revision,
                      strategy: selected.key,
                    }),
                  );
                }}
              >
                Start simulation
                <ArrowRight />
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

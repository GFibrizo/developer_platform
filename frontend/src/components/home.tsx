"use client";
import { useState, useEffect } from "react";
import {
  GitBranch,
  ArrowUpRight,
  Search,
  Box,
  Users,
  Layers,
  Activity,
  ArrowRight,
  Plus,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Shell, Notice } from "./shell";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, actor } from "@/lib/local";
import type { components } from "@/lib/local-schema";
import ImportApp from "./import-app";
type App = components["schemas"]["Listing"];
const filters = [
  ["all", "All apps"],
  ["owned", "Owned"],
  ["collaborating", "Collaborating"],
];
export default function Home() {
  const [data, setData] = useState<App[]>(),
    [error, setError] = useState(""),
    [query, setQuery] = useState(""),
    [scope, setScope] = useState("all"),
    [open, setOpen] = useState(false),
    [version, bump] = useState(0),
    [canImport, setCanImport] = useState(false);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    setCanImport(["developer", "maintainer", "platform"].includes(actor()));
    async function refresh() {
      try {
        const result = await api<App[]>("apps");
        if (active) {
          setData(result);
          setError("");
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Offline");
      }
      if (active) timer = setTimeout(refresh, 5000);
    }
    void refresh();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [version]);
  const matches = (a: App) =>
    (a.name + " " + a.repository + " " + a.team)
      .toLowerCase()
      .includes(query.trim().toLowerCase());
  const shown = data?.filter(
    (a) => (scope === "all" || scope === a.relationship) && matches(a),
  );
  return (
    <Shell>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-[-0.045em] sm:text-4xl">
            My apps
          </h1>
          <p className="mt-2 text-muted-foreground">
            Services you own and work on across teams.
          </p>
        </div>
        {canImport && (
          <Button onClick={() => setOpen(true)}>
            <Plus />
            Import app
          </Button>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-3">
        <Tabs value={scope} onValueChange={setScope}>
          <TabsList variant="line" className="h-auto gap-1 sm:gap-3">
            {filters.map(([key, title]) => (
              <TabsTrigger
                key={key}
                className="gap-1.5 px-1 py-2 text-xs sm:px-2 sm:text-sm"
                value={key}
              >
                {title}
                <span className="rounded-md bg-muted px-1.5 font-mono text-[11px] text-muted-foreground">
                  {data?.filter((a) => key === "all" || key === a.relationship)
                    .length ?? "–"}
                </span>
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <div className="flex h-9 w-full items-center gap-2 rounded-lg border bg-card px-3 focus-within:ring-2 focus-within:ring-primary sm:w-64">
          <Search className="size-4 text-muted-foreground" />
          <input
            type="search"
            aria-label="Search apps"
            className="min-w-0 grow outline-none"
            placeholder="Search apps or teams"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>
      {error ? (
        <Notice error={error} reload={() => bump(version + 1)} />
      ) : !shown ? (
        <p role="status">Loading apps…</p>
      ) : shown.length === 0 ? (
        <div className="surface space-y-3 p-12 text-center">
          <Box className="mx-auto size-6 text-primary" />
          <h2 className="font-semibold">
            {data?.length ? "No matching apps" : "No apps yet"}
          </h2>
          <p className="text-muted-foreground">
            {data?.length
              ? "Try a different search or filter."
              : "Apps will appear here when you join a team or import a repository."}
          </p>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {shown.map((a) => (
            <article
              key={a.name}
              className="surface relative flex min-w-0 flex-col transition hover:border-primary/50 hover:shadow-md"
            >
              <a
                href={"/apps/" + a.name}
                aria-label={"Open " + a.name}
                className="group grow rounded-t-2xl p-5"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2.5">
                    <span
                      className={
                        "grid size-10 place-items-center rounded-xl " +
                        (a.relationship === "owned"
                          ? "bg-accent text-primary"
                          : "bg-teal-500/10 text-ok")
                      }
                    >
                      {a.relationship === "owned" ? (
                        <Layers className="size-5" />
                      ) : (
                        <Activity className="size-5" />
                      )}
                    </span>
                    <div className="min-w-0">
                      <h2 className="break-all text-lg font-semibold tracking-tight group-hover:text-primary">
                        {a.name}
                      </h2>
                      <p className="eyebrow">
                        {a.team} · {a.role}
                      </p>
                    </div>
                  </div>
                  <ArrowUpRight className="size-4 shrink-0 text-muted-foreground" />
                </div>
                <div className="my-5 flex items-center gap-1.5 text-muted-foreground">
                  <GitBranch className="size-3.5" />
                  <span className="mono truncate">{a.repository}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Production</span>
                  <span className="flex items-center gap-2 font-medium">
                    <span
                      className={
                        "size-2 rounded-full " +
                        (a.health === "healthy"
                          ? "bg-ok"
                          : a.health === "unhealthy"
                            ? "bg-destructive"
                            : "bg-muted-foreground/50")
                      }
                    />
                    {a.stable
                      ? "#" + a.stable + " · " + a.health
                      : "No release"}
                  </span>
                </div>
                <div className="mt-2 flex justify-between">
                  <span className="text-muted-foreground">Staging</span>
                  <span>{a.staging ? "#" + a.staging : "—"}</span>
                </div>
              </a>
              <footer className="flex items-center justify-between border-t px-5 py-3 text-xs">
                <span className="flex items-center gap-1.5 text-muted-foreground">
                  <Users className="size-3.5" />
                  {a.relationship === "owned" ? "Owned" : "Collaborating"}
                </span>
                {a.operation_id ? (
                  <a
                    className={
                      "flex items-center gap-1.5 hover:underline " +
                      (["rejected", "blocked"].includes(a.phase)
                        ? "text-destructive"
                        : "text-primary")
                    }
                    href={"/apps/" + a.name + "?operation=" + a.operation_id}
                  >
                    {a.phase === "rejected"
                      ? "Failed candidate"
                      : a.phase.replaceAll("_", " ")}
                    <ArrowRight className="size-3" />
                  </a>
                ) : (
                  <span className="text-muted-foreground">
                    {a.managed ? "Staging only" : "Catalog only"}
                  </span>
                )}
              </footer>
            </article>
          ))}
        </div>
      )}
      {open && <ImportApp close={() => setOpen(false)} />}
    </Shell>
  );
}

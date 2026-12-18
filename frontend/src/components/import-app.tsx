"use client";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { api } from "@/lib/local";
import type { components } from "@/lib/local-schema";

type Repository = Omit<components["schemas"]["ImportRequest"], "replicas"> & {
  name: string;
};
export default function ImportApp({ close }: { close: () => void }) {
  const [list, setList] = useState<Repository[]>(),
    [selected, select] = useState<Repository>(),
    [error, fail] = useState(""),
    [busy, setBusy] = useState(false);
  const lock = useRef(false);
  useEffect(() => {
    api<Repository[]>("repositories")
      .then((entries) => {
        setList(entries);
        select(entries[0]);
      })
      .catch((e) => fail(e.message));
  }, []);
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v && !lock.current) close();
      }}
    >
      <DialogContent className="max-h-[90dvh] overflow-auto">
        <DialogHeader>
          <DialogTitle>Import app</DialogTitle>
          <DialogDescription>
            Choose a trusted local repository. Each merge to main builds once
            and deploys to staging.
          </DialogDescription>
        </DialogHeader>
        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        {!list && !error ? (
          <p>Looking up repositories…</p>
        ) : list && !selected ? (
          <p>All available repositories are connected.</p>
        ) : (
          list &&
          selected && (
            <form
              className="space-y-4"
              onSubmit={async (e) => {
                e.preventDefault();
                if (lock.current) return;
                lock.current = true;
                setBusy(true);
                fail("");
                const fields = new FormData(e.currentTarget);
                try {
                  const app = await api<components["schemas"]["Service"]>(
                    "apps",
                    {
                      team: selected.team,
                      repository: selected.repository,
                      branch: selected.branch,
                      port: Number(fields.get("port")),
                      health_path: String(fields.get("health_path")).trim(),
                      replicas: Number(fields.get("replicas")),
                    } satisfies components["schemas"]["ImportRequest"],
                  );
                  location.assign("/apps/" + app.name);
                } catch (e) {
                  fail(
                    e instanceof Error
                      ? e.message
                      : "Could not import the app.",
                  );
                  lock.current = false;
                  setBusy(false);
                }
              }}
            >
              <label className="block">
                Team
                <select
                  className="field"
                  value={selected.team}
                  onChange={(e) =>
                    select(list.find((r) => r.team === e.target.value))
                  }
                >
                  {Array.from(new Set(list.map((r) => r.team))).map((team) => (
                    <option key={team}>{team}</option>
                  ))}
                </select>
              </label>
              <label className="block">
                Repository
                <select
                  className="field"
                  value={selected.name}
                  onChange={(e) =>
                    select(list.find((r) => r.name === e.target.value))
                  }
                >
                  {list
                    .filter((r) => r.team === selected.team)
                    .map((r) => (
                      <option key={r.name} value={r.name}>
                        {r.repository}
                      </option>
                    ))}
                </select>
              </label>
              <fieldset
                key={selected.name}
                className="grid grid-cols-2 gap-3 rounded-xl bg-muted p-4"
              >
                <legend className="eyebrow">
                  Runtime settings · {selected.branch}
                </legend>
                <label>
                  Port
                  <input
                    className="field"
                    name="port"
                    required
                    type="number"
                    min={1024}
                    max={65535}
                    defaultValue={selected.port}
                  />
                </label>
                <label>
                  Replicas
                  <input
                    className="field"
                    name="replicas"
                    required
                    type="number"
                    min={1}
                    max={4}
                    defaultValue={4}
                  />
                </label>
                <label className="col-span-full">
                  Health path
                  <input
                    className="field"
                    name="health_path"
                    required
                    defaultValue={selected.health_path}
                  />
                </label>
              </fieldset>
              <DialogFooter>
                <Button
                  disabled={busy}
                  variant="outline"
                  type="button"
                  onClick={close}
                >
                  Cancel
                </Button>
                <Button disabled={busy}>
                  {busy ? "Connecting…" : "Import and build"}
                </Button>
              </DialogFooter>
            </form>
          )
        )}
      </DialogContent>
    </Dialog>
  );
}

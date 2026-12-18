"use client";
import { useRef, useState } from "react";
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

type Model = components["schemas"];
export const methods: Record<string, string> = {
  initial: "Initial",
  "blue-green": "Blue-Green",
  canary: "Canary",
  "canary-safe": "Canary-Safe",
  rolling: "Rolling Update",
};
const actions: Record<string, string> = {
  promote: "Promote staging",
  config: "Change settings",
  retry: "Retry release",
  rollback: "Roll back",
  stage: "Stage build",
};

export function Change({ review: r }: { review: Model["Review"] }) {
  const rolling = r.strategy === "rolling";
  return (
    <div className="space-y-3 text-sm">
      <div className="grid gap-3 sm:grid-cols-2">
        {[r.baseline, r.candidate].map((s, i) => (
          <div key={i} className="min-w-0 rounded-xl bg-muted p-3">
            <p className="eyebrow mb-2">
              {i ? "Candidate" : "Verified baseline"}
            </p>
            {s ? (
              <>
                <p className="font-medium">
                  #{s.number} · {s.settings}
                </p>
                <p className="mono my-1">Commit {s.revision.slice(0, 9)}</p>
                <div className="mono break-all text-muted-foreground">
                  {s.digest}
                </div>
                <p className="mono mt-2 break-all">{s.secret_ref}</p>
              </>
            ) : (
              <p>First release</p>
            )}
          </div>
        ))}
      </div>
      <p>
        <b>{methods[r.strategy]}</b> ·{" "}
        {r.steps.map((step) => step + (rolling ? "" : "%")).join(" → ")}{" "}
        {rolling ? "new replicas" : "traffic"}
      </p>
      <p>
        Capacity up to {r.capacity} replicas · {r.replicas} steady · {r.port}
        {r.health_path}
      </p>
      <ul className="ml-4 list-disc space-y-1 text-muted-foreground">
        {r.gates.map((g) => (
          <li key={g}>{g}</li>
        ))}
      </ul>
      <p>
        {r.recovery
          ? "Recovery restores #" + r.recovery + " and its settings."
          : "No previous release to restore."}{" "}
        Database migrations and external writes need separate recovery.
      </p>
    </div>
  );
}

export default function ReleasePlan({
  env,
  action,
  close,
  accepted,
}: {
  env: Model["Environment"];
  action: string;
  close: () => void;
  accepted: (op: Model["Accepted"]) => void;
}) {
  const [strategy, setMethod] = useState(Object.keys(env.strategies)[0]);
  const [marker, setMarker] = useState("");
  const [plan, setPlan] = useState<Model["Prepared"]>();
  const [error, fail] = useState(""),
    [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const base = "environments/" + env.target + "/";
  async function submit() {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    fail("");
    try {
      if (plan) {
        const result = await api<Model["Accepted"]>(
          "plans/" + plan.id + "/confirm",
          {},
          plan.id,
        );
        accepted(result);
        return;
      }
      const config =
        action === "config"
          ? await api<{ id: string }>(base + "configs", { marker })
          : null;
      setPlan(
        await api<Model["Prepared"]>(base + "plans", {
          strategy,
          action,
          config_id: config?.id,
        }),
      );
    } catch (e) {
      fail(
        (e instanceof Error ? e.message : "Could not reach the API.") +
          (plan ? " Check activity and review again before confirming." : ""),
      );
      setPlan(undefined);
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }
  return (
    <Dialog
      open
      onOpenChange={(v) => {
        if (!v && !locked.current) close();
      }}
    >
      <DialogContent className="max-h-[92dvh] gap-5 overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{plan ? "Review release" : actions[action]}</DialogTitle>
          <DialogDescription>
            {env.target}{" "}
            {plan &&
              " · " +
                plan.review.actor +
                " · expires " +
                new Date(plan.expires_at).toLocaleTimeString()}
          </DialogDescription>
        </DialogHeader>
        {error && (
          <p className="text-destructive" role="alert">
            {error}
          </p>
        )}
        {plan ? (
          <>
            <Change review={plan.review} />
            <p className="mono break-all text-muted-foreground">
              Plan {plan.hash}
            </p>
          </>
        ) : (
          <>
            {action === "config" && (
              <label>
                Settings marker
                <input
                  className="field"
                  placeholder="prod-v2"
                  value={marker}
                  onChange={(e) => setMarker(e.target.value)}
                  maxLength={32}
                />
                <span className="eyebrow">
                  Use letters, numbers, hyphens or underscores. Never enter
                  secrets.
                </span>
              </label>
            )}
            <label>
              Deployment strategy
              <select
                className="field"
                value={strategy}
                onChange={(e) => setMethod(e.target.value)}
              >
                {Object.keys(env.strategies).map((key) => (
                  <option key={key} value={key}>
                    {methods[key]}
                  </option>
                ))}
              </select>
            </label>
            <p className="text-muted-foreground">
              {env.blocker ||
                (!env.stable
                  ? "Initial is the only strategy available before the first release."
                  : "The next step shows the exact release, traffic and recovery plan.")}
            </p>
          </>
        )}
        <DialogFooter>
          <Button
            variant="outline"
            disabled={busy}
            onClick={() => (plan ? setPlan(undefined) : close())}
          >
            {plan ? "Edit" : "Cancel"}
          </Button>
          <Button
            disabled={busy || !strategy || (action === "config" && !marker)}
            onClick={submit}
          >
            {busy ? "Working…" : plan ? "Confirm deployment" : "Review plan"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

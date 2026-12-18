import {
  AlertCircle,
  ArrowRight,
  Check,
  CirclePause,
  FlaskConical,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";
import type { WorkspaceData, Strategy, Signal } from "@/lib/api";

export function Progress({
  strategy,
  index,
}: {
  strategy: Strategy;
  index?: number;
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {strategy.steps.map((value, i) => (
        <span key={value} className="flex items-center gap-1.5">
          {i > 0 && <ArrowRight className="size-3 text-muted-foreground" />}
          <span
            className={cn(
              "mono rounded-md bg-muted px-2 py-1",
              index === i && "bg-primary text-primary-foreground",
            )}
          >
            {strategy.key === "all-in"
              ? ["Stop", "Replace", "Start"][i]
              : strategy.unit === " tasks"
                ? value + "/" + strategy.steps.at(-1) + " tasks"
                : value + strategy.unit}
          </span>
        </span>
      ))}
    </div>
  );
}

export function SelectStrategy({
  items,
  selected,
  onChange,
}: {
  items: Strategy[];
  selected: Strategy;
  onChange: (key: string) => void;
}) {
  return (
    <div className="space-y-3">
      <Select value={selected.key} onValueChange={onChange}>
        <SelectTrigger
          aria-label="Deployment strategy"
          className="w-full bg-card"
        >
          <SelectValue />
        </SelectTrigger>
        <SelectContent position="popper">
          {items.map((item) => (
            <SelectItem key={item.key} value={item.key}>
              {item.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <p className="text-sm leading-6 text-muted-foreground">
        {selected.description}
      </p>
      <Progress strategy={selected} />
    </div>
  );
}

export function Comparison({ data }: { data: WorkspaceData }) {
  const { stable, candidate } = data;
  const differences = [
    ["Release", "#" + stable.number, "#" + candidate.number],
    ["Commit", stable.commit, candidate.commit],
    ["Image", stable.image, candidate.image],
    ["Settings", stable.settings, candidate.settings],
    [
      "Timeout",
      stable.timeout_seconds + " s",
      candidate.timeout_seconds + " s",
    ],
  ];
  return (
    <div className="overflow-hidden rounded-xl border bg-card">
      {[["", "Baseline", "Candidate"], ...differences].map(
        ([label, from, to], i) => (
          <div
            key={label}
            className={cn(
              "grid grid-cols-[1fr_1fr_auto_1fr] items-center gap-1 border-b px-3 py-2.5 text-xs last:border-b-0",
              i === 0 && "bg-muted text-muted-foreground",
            )}
          >
            <span className="text-muted-foreground">{label}</span>
            <span className={cn(i && "font-mono")}>{from}</span>
            <ArrowRight
              className={cn("size-3 text-muted-foreground", !i && "invisible")}
            />
            <span
              className={cn(
                "text-right",
                i && "font-mono font-medium text-primary",
              )}
            >
              {to}
            </span>
          </div>
        ),
      )}
    </div>
  );
}

export function ActiveRollout({
  data,
  check,
  busy,
}: {
  data: WorkspaceData;
  check: (signal: Signal) => void;
  busy: boolean;
}) {
  const { strategy, step, held } = data.delivery;
  if (!strategy || step === null) return null;
  const final = step === strategy.steps.length - 1;
  return (
    <section
      className="surface mb-5 space-y-4 border-primary/30 p-5"
      aria-live="polite"
    >
      <div className="flex flex-wrap items-center gap-2">
        <FlaskConical className="size-4 text-primary" />
        <h2 className="font-semibold">
          {strategy.name} · Release #{data.candidate.number}
        </h2>
        <span className="pill bg-accent text-primary">
          {held
            ? "On hold"
            : !step
              ? "Preflight"
              : final
                ? "Verifying"
                : "In progress"}
        </span>
      </div>
      <Progress strategy={strategy} index={step} />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-md text-muted-foreground">
          {held
            ? "Waiting for evidence. No further exposure until checks pass."
            : "Simulate a check result to see whether this rollout can continue."}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button
            disabled={busy}
            size="sm"
            variant="outline"
            onClick={() => check("failed")}
          >
            <AlertCircle />
            Fail
          </Button>
          <Button
            disabled={busy}
            size="sm"
            variant="outline"
            onClick={() => check("missing")}
          >
            <CirclePause />
            No data
          </Button>
          <Button disabled={busy} size="sm" onClick={() => check("healthy")}>
            <Check />
            {final ? "Verify release" : "Pass check"}
          </Button>
        </div>
      </div>
    </section>
  );
}

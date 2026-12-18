"use client";
import { useEffect, useState, type ReactNode } from "react";
import { Layers2, Sun, Moon, ChevronRight, ChevronDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { actor } from "@/lib/local";

export function Shell({
  name,
  children,
}: {
  name?: string;
  children: ReactNode;
}) {
  const [dark, setDark] = useState(false);
  const [viewer, setViewer] = useState("maintainer");
  useEffect(() => {
    setViewer(actor());
    const pref = localStorage.getItem("platform-theme");
    setDark(
      pref
        ? pref === "dark"
        : matchMedia("(prefers-color-scheme:dark)").matches,
    );
  }, []);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);
  return (
    <>
      <header className="border-b bg-card">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 sm:px-8">
          <a
            href="/"
            aria-label="My apps"
            className="flex items-center gap-3 font-semibold tracking-tight"
          >
            <span className="tile grid size-8 place-items-center rounded-[10px] text-white">
              <Layers2 className="size-5" />
            </span>
            <span className="hidden sm:inline">
              {name ? "My apps" : "Platform"}
            </span>
          </a>
          {name && (
            <>
              <ChevronRight className="size-4 text-muted-foreground" />
              <span className="max-w-36 truncate">{name}</span>
            </>
          )}
          <div className="ml-auto flex items-center gap-3">
            <span className="pill hidden bg-muted text-muted-foreground sm:flex">
              <span className="size-1.5 rounded-full bg-ok" />
              Local workspace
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
            <label className="relative flex cursor-pointer items-center gap-2">
              <span className="grid size-8 place-items-center rounded-full bg-accent text-xs font-semibold uppercase text-primary">
                {viewer.slice(0, 2)}
              </span>
              <span className="hidden capitalize sm:inline">{viewer}</span>
              <ChevronDown className="size-3" />
              <select
                aria-label="Local identity"
                className="absolute inset-0 size-full cursor-pointer opacity-0"
                value={viewer}
                onChange={(e) => {
                  localStorage.setItem("platform-actor", e.target.value);
                  location.assign("/");
                }}
              >
                {[
                  "maintainer",
                  "developer",
                  "viewer",
                  "platform",
                  "operator",
                ].map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-8 sm:py-10">
        {children}
      </main>
    </>
  );
}
export function Notice({
  error,
  reload,
}: {
  error: string;
  reload: () => void;
}) {
  return (
    <div className="surface space-y-3 p-6">
      <p role="alert">{error}</p>
      <Button variant="outline" onClick={reload}>
        Try again
      </Button>
    </div>
  );
}

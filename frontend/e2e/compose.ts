import { execFileSync } from "node:child_process";
import { expect } from "@playwright/test";

const project = process.env.COMPOSE_PROJECT_NAME || "";
export function compose(...args: string[]) {
  if (!/^platform-drill-[0-9]+$/.test(project))
    throw Error("Use make test-live in a disposable workspace");
  return execFileSync("docker", ["compose", "-p", project, ...args], {
    cwd: "..",
    timeout: 40_000,
    encoding: "utf8",
  });
}

export function crashAfterShift() {
  // Stop without cleanup after the proxy accepts the write and before the database commit.
  const code =
    "import os,time\nfrom developer_platform.worker import tick,LocalRuntime\nr=LocalRuntime()\nfor i in range(40):\n tick(r,lambda:os._exit(86))\n time.sleep(0.15)";
  let exitCode;
  try {
    compose("run", "--rm", "--no-deps", "-T", "worker", "python", "-c", code);
  } catch (e) {
    exitCode = (e as { status: number }).status;
  }
  expect(exitCode).toBe(86);
}

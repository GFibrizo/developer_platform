import { compose, crashAfterShift } from "./compose";
import { test, expect } from "@playwright/test";

test("a real worker can die after a route switch and resume", async ({
  page,
  request,
}) => {
  // Includes two database operations and multiple Docker Desktop restarts.
  // Each rollout assertion still has its own bounded wait.
  test.setTimeout(360000);
  const action = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const phase = async (name: string) =>
    expect(page.getByRole("status").filter({ hasText: name })).toBeVisible({
      timeout: 25000,
    });
  const stable = async () =>
    (await request.get("http://127.0.0.1:8311/")).json();
  const state = async () =>
    (await request.get("/api/v1/apps/orders-api")).json();
  await page.goto("/apps/orders-api");
  await phase("Rejected");
  await expect(page.getByText(/Release 42 · HTTP 503/).first()).toBeVisible();
  const original = await state();
  const first = original.operation.id;
  compose(
    "exec",
    "-T",
    "db",
    "pg_dump",
    "-U",
    "workspace",
    "-Fc",
    "-f",
    "/tmp/before.dump",
    "workspace",
  );
  await page.getByRole("link", { name: "My apps" }).click();
  await page.getByRole("link", { name: "Open orders-api" }).click();
  await phase("Rejected");
  expect(original.observed.staging.digest).toMatch(/^sha256:[0-9a-f]{64}$/);
  expect(original.observed.staging.digest).toBe(
    original.operation.review.candidate.digest,
  );
  expect(original.observed.production.digest).toBe(
    original.operation.review.baseline.digest,
  );
  const summary = page.getByRole("complementary", { name: "Release summary" });
  await expect(page.getByText("Release assistant")).toHaveCount(0);
  await expect(summary).toContainText("HTTP 503");
  await expect(summary).toContainText("#41 · 100%");
  const probe = original.operation.events.find(
    (event: { payload: { evidence?: number } }) => event.payload.evidence,
  );
  await expect(
    summary.getByRole("link", { name: /Inspect probe/ }),
  ).toHaveAttribute("href", "#event-" + probe.event);
  await summary.getByText("Compare changes").press("Enter");
  const comparison = summary.getByRole("table");
  await expect(comparison).toContainText(
    original.operation.review.baseline.revision,
  );
  await expect(comparison).toContainText(
    original.operation.review.candidate.revision,
  );
  await expect(comparison).toContainText("prod-12");
  await expect(comparison).toContainText("prod-13");
  await action("Toggle theme").click();
  expect(await stable()).toMatchObject({ release: 41, settings: "prod-12" });
  compose("restart", "api");
  await expect
    .poll(
      async () => {
        try {
          return (await state()).operation.id;
        } catch {
          return null;
        }
      },
      { timeout: 20000 },
    )
    .toBe(first);
  await page.reload();
  await phase("Rejected");
  compose("exec", "-T", "app42", "touch", "/data/healthy");
  await expect(page.getByText("prod-13 · 200")).toBeVisible({ timeout: 15000 });
  compose("stop", "worker");
  await page.getByLabel("Strategy").selectOption("canary");
  await action("Review retry").click();
  await action("Confirm deployment").press("Enter");
  await phase("Preflight");
  crashAfterShift();
  const route = async () =>
    (await request.get("http://127.0.0.1:8311/route")).json();
  const shifted = await route();
  expect(shifted.weight42).toBe(5);
  expect((await state()).operation.phase).toBe("shifting");
  compose("start", "worker");
  await phase("Paused");
  expect(await route()).toEqual(shifted);
  await page.reload();
  await action("Approve 100% traffic").click();
  await phase("Verified");
  expect(await stable()).toMatchObject({ release: 42, settings: "prod-13" });
  const promoted = await route();
  compose("exec", "-T", "db", "createdb", "-U", "workspace", "restored");
  compose(
    "exec",
    "-T",
    "db",
    "pg_restore",
    "-U",
    "workspace",
    "-d",
    "restored",
    "/tmp/before.dump",
  );
  const check = compose(
    "run",
    "--rm",
    "--no-deps",
    "-T",
    "-e",
    "DATABASE_URL=postgresql+psycopg://workspace@db/restored",
    "worker",
    "python",
    "-m",
    "developer_platform.inspect_restore",
  );
  expect(check).toContain("RECONCILIATION REQUIRED");
  expect(check).toContain("shipping-api.production BASELINE VERIFIED");
  expect(await route()).toEqual(promoted);
  await page.setViewportSize({ width: 390, height: 850 });
  await page.goto("/apps/orders-api");
  await action("Review rollback").click();
  await action("Confirm deployment").click();
  await expect(page.getByText("Last verified #41")).toBeVisible({
    timeout: 20000,
  });
  await phase("Verified");
  expect(await stable()).toMatchObject({ release: 41, settings: "prod-12" });
  await page.goto("/apps/orders-api?operation=" + first);
  await phase("Rejected");
  await expect(page.getByText(/Release 42 · HTTP 503/).first()).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  // Trip the dependency during a second canary to verify automatic recovery.
  await page.goto("/apps/orders-api");
  await page.getByLabel("Strategy").selectOption("canary");
  await action("Review retry").click();
  await action("Confirm deployment").click();
  await phase("Paused");
  compose(
    "exec",
    "-T",
    "app42",
    "python",
    "-c",
    "from pathlib import Path; Path('/data/healthy').unlink()",
  );
  await phase("Recovered");
  expect(await stable()).toMatchObject({ release: 41, settings: "prod-12" });
  // Keep the shutdown grace period within the command timeout, even when
  // Compose stops dependent services in sequence.
  compose("stop", "--timeout", "4", "worker", "api", "portal", "db");
  expect(await stable()).toMatchObject({ release: 41, settings: "prod-12" });
});

import { compose, crashAfterShift } from "./compose";
import { test, expect } from "@playwright/test";

test("developer imports and stages, maintainer reviews, retries and recovers", async ({
  page,
  request,
  context,
}) => {
  test.setTimeout(220000);
  const run = (...args: string[]) =>
    compose("exec", "-T", "runner", "python3", ...args);
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const env = (name: string) => page.getByRole("region", { name, exact: true });
  const state = async () =>
    (await request.get("/api/v1/apps/shipping-api")).json();
  const wait = async (phase: string) =>
    expect(env("Deployment activity").getByRole("status")).toHaveText(phase, {
      timeout: 30000,
    });
  const plan = async (action: string, method: string, marker?: string) => {
    await button(action).click();
    if (marker) await page.getByLabel("Settings marker").fill(marker);
    await page.getByLabel("Deployment strategy").selectOption(method);
    await button("Review plan").click();
    await expect(button("Confirm deployment")).toBeVisible();
  };
  async function confirm() {
    const before = page.url();
    await button("Confirm deployment").click();
    await page.waitForURL(
      (url) => url.href !== before && url.searchParams.has("operation"),
    );
  }
  await page.goto("/");
  await page.getByLabel("Local identity").selectOption("developer");
  await expect(page.getByLabel("Local identity")).toHaveValue("developer");
  await button("Import app").click();
  await page.getByLabel("Repository").selectOption("shipping-api");
  await page.getByLabel("Health path").fill("broken");
  await button("Import and build").click();
  await expect(page.getByRole("alert")).toContainText("health path");
  await page.getByLabel("Health path").fill("/healthz");
  await button("Import and build").click();
  const openStage = page.getByRole("link", { name: "Open staging" });
  await expect(openStage).toBeVisible({ timeout: 60000 });
  const first = await state();
  const staged = await (await request.get(first.staging.url)).json();
  expect(staged.digest).toBe(first.builds[0].digest);
  await expect(button("Promote staging")).toHaveCount(0);
  await page.getByLabel("Local identity").selectOption("maintainer");
  await page.getByRole("tab", { name: /Collaborating/ }).click();
  await page.getByRole("link", { name: "Open shipping-api" }).click();
  await plan("Promote staging", "initial");
  await expect(page.getByRole("dialog")).toContainText("No previous release");
  // An independent tab reviews the same baseline. Its confirmation must expire.
  const other = await context.newPage();
  await other.goto(page.url());
  await other.getByRole("button", { name: "Promote staging" }).click();
  await other.getByRole("button", { name: "Review plan" }).click();
  await expect(
    other.getByRole("button", { name: "Confirm deployment" }),
  ).toBeVisible();
  let confirmations = 0;
  page.on("request", (r) => {
    if (r.url().endsWith("/confirm")) confirmations++;
  });
  await button("Confirm deployment").evaluate((button) => {
    if (button instanceof HTMLButtonElement) {
      button.click();
      button.click();
    }
  });
  await page.waitForURL(/operation=/);
  await wait("verified");
  expect(confirmations).toBe(1);
  await other.getByRole("button", { name: "Confirm deployment" }).click();
  await expect(other.getByRole("alert")).toContainText("review again");
  await expect(
    other.getByRole("button", { name: "Confirm deployment" }),
  ).toHaveCount(0);
  await other.close();
  const live = await state();
  expect(live.production.stable.digest).toBe(staged.digest);
  expect(live.production.stable.settings).toBe("prod-1");
  expect(live.production.history).toHaveLength(1);
  expect(live.builds).toHaveLength(1);
  const sha = run("builds.py", "shipping-api").trim();
  await expect(env("Staging")).toContainText(sha.slice(0, 9), {
    timeout: 50000,
  });
  run("drill.py", "shipping-api", "probe", "2");
  await plan("Promote staging", "blue-green");
  await confirm();
  await wait("rejected");
  expect((await state()).production.stable.digest).toBe(staged.digest);
  run("drill.py", "shipping-api", "clear", "0");
  await plan("Retry release", "blue-green");
  await confirm();
  await wait("verified");
  expect((await state()).production.stable.revision).toBe(sha);
  await plan("Roll back", "blue-green");
  await confirm();
  await wait("verified");
  const restored = await state();
  expect(restored.production.stable).toEqual(live.production.stable);
  expect(restored.builds).toHaveLength(2);
  await plan("Change settings", "canary", "second-marker");
  await expect(page.getByRole("dialog")).toContainText("second-marker");
  compose("stop", "worker");
  await confirm();
  crashAfterShift();
  const shifted = JSON.parse(run("drill.py", "shipping-api", "clear", "0"));
  const saved = (await state()).production.operation;
  expect(saved.phase).toBe("shifting");
  expect(shifted.weights[String(saved.candidate)]).toBe(5);
  expect(shifted.operation).toBe(saved.id);
  compose("start", "worker");
  await wait("paused");
  const resumed = (await state()).production.observed;
  expect(resumed.since).toBe(shifted.since);
  expect(resumed.sequence).toBe(shifted.sequence);
  expect(resumed.operation).toBe(saved.id);
  const link = page.url();
  compose("restart", "worker", "api");
  await expect
    .poll(
      async () => {
        try {
          return (await state()).production.operation.phase;
        } catch {
          return "";
        }
      },
      { timeout: 35000 },
    )
    .toBe("paused");
  await page.goto("/");
  await page.goto(link);
  await wait("paused");
  await button("Approve 100% traffic").click();
  await wait("verified");
  await expect(env("Production")).toContainText("second-marker");
  await plan("Roll back", "blue-green");
  await confirm();
  await wait("verified");
  const result = await state();
  expect(result.production.stable).toEqual(live.production.stable);
  expect(result.builds).toHaveLength(2);
  expect((await request.get(result.production.url)).status()).toBe(200);
  console.log(
    "Verified import and recovery",
    staged.digest,
    result.production.stable.settings,
    result.production.operation.id,
  );
  await page.setViewportSize({ width: 390, height: 850 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});

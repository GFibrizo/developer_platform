import { test, expect } from "@playwright/test";
test("catalog scopes ownership, collaboration and direct links", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "My apps" })).toBeVisible();
  const owned = page.getByRole("link", { name: "Open orders-api" });
  const collab = page.getByRole("link", { name: "Open status-api" });
  await expect(owned).toBeVisible();
  await expect(collab).toBeVisible();
  await page.getByRole("tab", { name: /Owned/ }).click();
  await expect(collab).toHaveCount(0);
  await page.getByRole("tab", { name: /Collaborating/ }).click();
  await expect(owned).toHaveCount(0);
  await collab.click();
  await expect(page.getByText(/no connected runtime/)).toBeVisible();
  await page.goto("/");
  await page.getByLabel("Local identity").selectOption("platform");
  await expect(owned).toHaveCount(0);
  await expect(collab).toBeVisible();
  await page.goto("/apps/orders-api");
  await expect(page.getByText(/No access/)).toBeVisible();
  expect(
    (
      await request.get("/api/v1/apps/orders-api", {
        headers: { "X-Local-Actor": "platform" },
      })
    ).status(),
  ).toBe(403);
});
for (const theme of ["light", "dark"]) {
  test(
    theme + " loading, empty, unavailable, denied and stale data",
    async ({ page }) => {
      await page.addInitScript(
        (t) => localStorage.setItem("platform-theme", t),
        theme,
      );
      await page.setViewportSize({
        width: theme === "dark" ? 390 : 1280,
        height: 850,
      });
      let release!: () => void;
      const wait = new Promise<void>((resolve) => {
        release = resolve;
      });
      await page.route("**/api/v1/apps", async (route) => {
        await wait;
        await route.fulfill({ json: [] });
      });
      await page.goto("/");
      await expect(page.getByText("Loading apps…")).toBeVisible();
      release();
      await expect(page.getByText("No apps yet")).toBeVisible();
      await page.unrouteAll();
      await page.route("**/api/v1/apps/orders-api", (r) =>
        r.fulfill({ status: 403, json: { detail: "Access denied" } }),
      );
      await page.goto("/apps/orders-api");
      await expect(page.getByText("Access denied")).toBeVisible();
      await page.unrouteAll();
      await page.route("**/api/v1/apps/orders-api", (r) => r.abort());
      await page.reload();
      await expect(
        page.getByRole("button", { name: "Reconnect" }),
      ).toBeVisible();
      await page.unrouteAll();
      await page.route("**/api/v1/apps/orders-api", async (r) => {
        const data = await (await r.fetch()).json();
        await r.fulfill({ json: { ...data, observed: null } });
      });
      await page.reload();
      await expect(page.getByText(/Stale · routing unknown/)).toBeVisible();
      await expect(
        page.getByRole("button", { name: "Review retry" }),
      ).toBeDisabled();
      await page.goto("/");
      await page.getByLabel("Search apps").fill("missing");
      await expect(page.getByText("No matching apps")).toBeVisible();
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
    },
  );
}

import { test, expect } from "@playwright/test";
import { pathToFileURL } from "node:url";

test("offline prototype links directly to evidence and release actions", async ({
  page,
}) => {
  await page.goto(pathToFileURL("../docs/portal.html").href);
  const summary = page.getByRole("complementary", { name: "Release summary" });
  const dialog = page.getByRole("dialog");
  await expect(summary).toContainText("HTTP 503");
  await summary.getByRole("button", { name: /Failed probe/ }).click();
  await expect(dialog).toContainText("0% to candidate");
  await page.keyboard.press("Escape");
  await summary.getByRole("button", { name: "Compare changes" }).click();
  await expect(dialog).toContainText("prod-13");
  await page.keyboard.press("Escape");
  for (const action of ["Review retry", "Review rollback"]) {
    await summary.getByRole("button", { name: action }).click();
    await dialog.locator("#confirm").click();
  }
  await expect(summary).toContainText("Rollback verified");
  await page.getByRole("button", { name: "Reset demo" }).click();
  await expect(summary).toContainText("Candidate 42 rejected");
});

for (const width of [1280, 390]) {
  test("recover, retry and roll back at width " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 });
    await page.goto("/");
    const button = (name: string) =>
      page.getByRole("button", { name, exact: true });
    const click = async (name: string) => button(name).click();
    const activity = (title: string) =>
      page.getByRole("button", { name: new RegExp("^" + title) }).first();
    await expect(
      page.getByRole("complementary", { name: "Release summary" }),
    ).toContainText("HTTP 503");
    await expect(page.getByRole("textbox", { name: /Ask/ })).toHaveCount(0);
    await click("Failed probe");
    await expect(page.getByRole("dialog")).toContainText("HTTP 503");
    await page.keyboard.press("Escape");
    await click("Stable route");
    await expect(page.getByRole("dialog")).toContainText("HTTP 200");
    await page.keyboard.press("Escape");
    await click("Compare changes");
    await expect(page.getByRole("dialog")).toContainText("prod-13");
    await page.keyboard.press("Escape");
    await click("Review retry");
    await button("Start simulation").press("Enter");
    await click("Pass check");
    await expect(page.getByText("In progress", { exact: true })).toBeVisible();
    await click("No data");
    await expect(page.getByText("On hold", { exact: true })).toBeVisible();
    await expect(page.getByText("5%", { exact: true })).toHaveClass(
      /bg-primary/,
    );
    await click("Fail");
    await expect(activity("Release 41 restored")).toBeVisible();
    await click("Reset demo");
    await expect(activity("Release 41 restored")).toHaveCount(0);
    await click("Review retry");
    await click("Start simulation");
    await click("Pass check");
    await expect(page.getByText("In progress", { exact: true })).toBeVisible();
    await click("Pass check");
    await click("Verify release");
    await expect(activity("Release 42 verified")).toBeVisible();
    await click("Review rollback");
    await click("Start simulation");
    await click("Pass check");
    await click("Verify release");
    await expect(activity("Release 41 verified")).toBeVisible();
    await expect(page.getByText("prod-12", { exact: true })).toBeVisible();
    await click("Reset demo");
    await expect(activity("Candidate 42 rejected")).toBeVisible();
  });
}

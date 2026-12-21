import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("cashier opens the drawer, sells in cash and closes it", async ({ page }) => {
  await signIn(page, "cajero", "Cajero-Demo-2026");
  await expect(page).toHaveURL(/\/pos$/);
  await page.getByTestId("branch-picker").selectOption({ label: "Otay" });
  await page.goto("/t/casacafe/reports");
  const drawer = page.getByTestId("cash-drawer");
  await expect(drawer.getByTestId("cash-status")).toBeVisible();
  // Leftover open drawer from an earlier run: close it first.
  if ((await drawer.getByTestId("cash-status").textContent())?.includes("abierta")) {
    await drawer.getByTestId("cash-counted").fill("0");
    await drawer.getByTestId("cash-close").click();
  }
  await expect(drawer.getByTestId("cash-status")).toHaveText("Caja cerrada");
  await drawer.getByTestId("cash-float-input").fill("500");
  await drawer.getByTestId("cash-open").click();
  await expect(drawer.getByTestId("cash-status")).toHaveText("Caja abierta");
  await expect(drawer.getByTestId("cash-float")).toHaveText("$500.00");

  // A cash sale of a Concha ($28) at Otay.
  await page.goto("/t/casacafe/pos");
  await page.getByTestId("pos-product").filter({ hasText: "Concha" }).click();
  await page.getByTestId("pos-charge").click();
  await expect(page.getByTestId("pos-done-title")).toBeVisible();

  await page.goto("/t/casacafe/reports");
  await expect(drawer.getByTestId("cash-expected")).toHaveText("$528.00");
  await drawer.getByTestId("cash-counted").fill("525");
  await expect(drawer.getByTestId("cash-preview")).toHaveText("Faltan $3.00.");
  await drawer.getByTestId("cash-close").click();
  await expect(drawer.getByTestId("cash-status")).toHaveText("Caja cerrada");
  await expect(drawer.getByTestId("cash-history").getByRole("row").nth(1)).toContainText("-$3.00");
  // A cashier sees the drawer but not the sales report.
  await expect(page.getByTestId("sales-report")).toHaveCount(0);
});

test("the owner sees sales by day, product and payment method", async ({ page }) => {
  await signIn(page, "admin", "CasaCafe-Demo-2026");
  await expect(page).toHaveURL(/\/admin$/);
  await page.getByRole("navigation").getByRole("link", { name: "Reportes" }).click();
  const report = page.getByTestId("sales-report");
  await expect(report.getByTestId("report-orders")).not.toHaveText("0");
  await expect(report.getByTestId("report-by-day")).toBeVisible();
  await expect(report.getByTestId("report-by-product")).toContainText("Concha");
  await expect(report.getByTestId("report-by-method")).toContainText("Efectivo");
  await report.getByRole("radio", { name: "Hoy" }).click();
  await expect(report.getByTestId("report-by-day")).toHaveCount(0);
});

import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("cashier opens the drawer, sells in cash and closes it", async ({ page, browser }) => {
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
  // A cashier sees the drawer but not the sales or customer reports.
  await expect(page.getByTestId("sales-report")).toHaveCount(0);
  await expect(page.getByTestId("customers-report")).toHaveCount(0);
  await expect(page.getByTestId("cash-history-report")).toHaveCount(0);

  // The owner finds that corte among the past ones, with its orders.
  const owner = await (await browser.newContext()).newPage();
  await signIn(owner, "admin", "CasaCafe-Demo-2026");
  await expect(owner).toHaveURL(/\/admin$/);
  await owner.goto("/t/casacafe/reports");
  const history = owner.getByTestId("cash-history-report");
  await history.getByTestId("cash-only-diff").check();
  const row = history.getByTestId("cash-history-row").first();
  await expect(row).toContainText("Faltan $3.00");
  await row.click();
  const detail = owner.getByTestId("cash-detail");
  await expect(detail.getByTestId("detail-difference")).toHaveText("Faltan $3.00");
  await expect(detail.getByTestId("cash-detail-orders")).toContainText("#");
  await expect(detail).toContainText("El corte no se modifica");
  // The manager records that the $3 turned up: the corte stays, the correction is added.
  await detail.getByTestId("correction-amount").fill("3");
  await detail.getByTestId("correction-reason").fill("Estaban en el sobre");
  await detail.getByTestId("correction-save").click();
  await expect(detail.getByTestId("cash-corrections")).toContainText("Estaban en el sobre");
  await expect(detail.getByTestId("detail-difference")).toHaveText("Faltan $3.00");
  await expect(detail.getByTestId("detail-adjusted")).toHaveText("Exacto");
  await owner.keyboard.press("Escape");
  await expect(detail).not.toBeVisible();
  await expect(row.getByTestId("cash-corrected")).toContainText("-$3.00");
});

test("the owner sees sales by day, product and payment method", async ({ page }) => {
  await signIn(page, "admin", "CasaCafe-Demo-2026");
  await expect(page).toHaveURL(/\/admin$/);
  await page.getByRole("navigation").getByRole("link", { name: "Reportes" }).click();
  const report = page.getByTestId("sales-report");
  await expect(report.getByTestId("report-orders")).not.toHaveText("0");
  await expect(report.getByTestId("report-by-day")).toBeVisible();
  await expect(report.getByTestId("report-by-product")).toContainText("Concha");
  // Top products: bars with quick facts, or the table; the choice is remembered.
  const top = report.getByTestId("report-by-product");
  await top.getByRole("radio", { name: "Gráfica" }).click();
  await expect(top.getByTestId("report-bar").first()).toBeVisible();
  await expect(top.getByTestId("kpi-units")).not.toHaveText("0");
  await top.getByRole("radio", { name: "Tabla" }).click();
  await expect(top.getByTestId("report-by-product-table")).toContainText("Concha");
  await page.reload();
  await expect(top.getByRole("radio", { name: "Tabla" })).toHaveAttribute("aria-checked", "true");
  await top.getByRole("radio", { name: "Gráfica" }).click();
  await expect(report.getByTestId("report-by-method")).toContainText("Efectivo");
  await report.getByRole("radio", { name: "Hoy" }).click();
  await expect(report.getByTestId("report-by-day")).toHaveCount(0);
  // Earlier years: last year (no sales in this fresh database) or any dates.
  await report.getByRole("radio", { name: "Año pasado" }).click();
  await expect(report.getByTestId("report-orders")).toHaveText("0");
  await report.getByRole("radio", { name: "Elegir fechas" }).click();
  await expect(report.getByTestId("custom-dates")).toBeVisible();
  await expect(report.getByTestId("report-orders")).not.toHaveText("0");
  const customers = page.getByTestId("customers-report");
  await customers.getByRole("radio", { name: "Año pasado" }).click();
  await expect(customers.getByTestId("customers-buyers")).toHaveText("0");
});

test("the owner sees who buys most and can export it", async ({ browser }) => {
  // A Club customer buys a Concha at the POS.
  const cashier = await (await browser.newContext()).newPage();
  await signIn(cashier, "cajero", "Cajero-Demo-2026");
  await cashier.getByTestId("pos-member-search").fill("lopez ana");
  await cashier.getByRole("button", { name: /Ana López/ }).click();
  await cashier.getByTestId("pos-product").filter({ hasText: "Concha" }).click();
  await cashier.getByTestId("pos-charge").click();
  await expect(cashier.getByTestId("pos-done-title")).toBeVisible();

  const page = await (await browser.newContext()).newPage();
  await signIn(page, "admin", "CasaCafe-Demo-2026");
  await expect(page).toHaveURL(/\/admin$/);
  await page.goto("/t/casacafe/reports");
  const report = page.getByTestId("customers-report");
  const ana = report.getByTestId("customers-row").filter({ hasText: "Ana López" });
  await expect(ana).toContainText("ANA7-K3QM");
  await expect(report.getByTestId("customers-buyers")).not.toHaveText("0");
  await report.getByRole("radio", { name: "Visitas" }).click();
  await expect(ana).toBeVisible();
  const download = page.waitForEvent("download");
  await report.getByTestId("customers-export").click();
  expect((await download).suggestedFilename()).toMatch(/^clientes-.*\.csv$/);
});

import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("a delivered order can be looked up later with its change", async ({ browser }) => {
  const label = `Pedido ${Date.now().toString(36)}`;

  // Cashier sells a Concha ($28), paid with $100.
  const cashier = await (await browser.newContext()).newPage();
  await signIn(cashier, "cajero", "Cajero-Demo-2026");
  await expect(cashier).toHaveURL(/\/pos$/);
  await cashier.getByTestId("branch-picker").selectOption({ label: "Centro" });
  await cashier.getByTestId("pos-product").filter({ hasText: "Concha" }).click();
  await cashier.getByLabel("Nombre del cliente (opcional)").fill(label);
  await cashier.getByLabel("Recibido").fill("100");
  await cashier.getByTestId("pos-charge").click();
  const title = await cashier.getByTestId("pos-done-title").textContent();
  const number = title?.match(/#(\d+)/)?.[1] ?? "";
  expect(number).not.toBe("");

  // The barista delivers it.
  const barista = await (await browser.newContext()).newPage();
  await signIn(barista, "barista", "Barista-Demo-2026");
  await expect(barista).toHaveURL(/\/kitchen$/);
  await barista.getByTestId("branch-picker").selectOption({ label: "Centro" });
  const card = (status: string) =>
    barista
      .getByTestId(`kitchen-${status}`)
      .getByTestId("kitchen-order")
      .filter({ hasText: label });
  await card("PENDING").getByRole("button", { name: "Empezar" }).click();
  await card("PREPARING").getByRole("button", { name: "Marcar listo" }).click();
  await card("READY").getByRole("button", { name: "Entregado" }).click();
  await expect(card("READY")).toHaveCount(0);
  // Baristas don't look up payments.
  await barista.goto("/t/casacafe/orders");
  await expect(barista.getByText("Tu rol no puede ver pedidos.")).toBeVisible();

  // Later, the cashier finds it in Pedidos by its number.
  await cashier.getByRole("navigation").getByRole("link", { name: "Pedidos" }).click();
  await expect(cashier.getByTestId("orders-today-only")).toBeVisible();
  await cashier.getByTestId("orders-search").fill(number);
  await cashier.getByRole("button", { name: "Buscar" }).click();
  const row = cashier.getByTestId("orders-row").filter({ hasText: label });
  await expect(row).toContainText(`#${number}`);
  await expect(row).toContainText("$72.00");
  await expect(row).toContainText("Entregado");
  await row.click();
  const detail = cashier.getByTestId("order-detail");
  await expect(detail).toContainText(`Pedido #${number}`);
  await expect(detail.getByTestId("order-lines")).toContainText("1×Concha");
  await expect(detail.getByTestId("order-payment")).toContainText("Efectivo");
  await expect(detail.getByTestId("order-payment")).toContainText("$100.00");
  await expect(detail.getByTestId("order-change")).toHaveText("$72.00");
  const timeline = detail.getByTestId("order-timeline");
  await expect(timeline).toContainText("Cobrado");
  await expect(timeline).toContainText("Entregado");
  await detail.getByTestId("order-detail-close").click();
  await expect(detail).toHaveCount(0);

  // The owner can filter by delivered and cash, and look back further.
  const owner = await (await browser.newContext()).newPage();
  await signIn(owner, "admin", "CasaCafe-Demo-2026");
  await expect(owner).toHaveURL(/\/admin$/);
  await owner.goto("/t/casacafe/orders");
  const filters = owner.getByTestId("orders-filters");
  await filters.getByTestId("orders-range").getByRole("button", { name: "7 días" }).click();
  await filters.getByTestId("orders-status").getByRole("button", { name: "Entregados" }).click();
  await filters.getByTestId("orders-method").getByRole("button", { name: "Efectivo" }).click();
  await expect(owner.getByTestId("orders-row").filter({ hasText: label })).toBeVisible();
  await filters.getByTestId("orders-method").getByRole("button", { name: "Tarjeta" }).click();
  await expect(owner.getByTestId("orders-row").filter({ hasText: label })).toHaveCount(0);
});

test("the POS links a sale to its detail in Pedidos", async ({ page }) => {
  await signIn(page, "cajero", "Cajero-Demo-2026");
  await expect(page).toHaveURL(/\/pos$/);
  await page.getByTestId("pos-product").filter({ hasText: "Concha" }).click();
  await page.getByTestId("pos-charge").click();
  const title = await page.getByTestId("pos-done-title").textContent();
  const number = title?.match(/#(\d+)/)?.[1] ?? "";
  await page.getByTestId("pos-done-view").click();
  await expect(page).toHaveURL(/\/orders\?id=/);
  await expect(page.getByTestId("order-detail")).toContainText(`Pedido #${number}`);
  await expect(page.getByTestId("order-change")).toHaveText("$0.00");
});

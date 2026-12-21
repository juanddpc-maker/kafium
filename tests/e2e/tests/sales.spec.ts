import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("sell at the POS, prepare in the kitchen, see it on the dashboard", async ({ browser }) => {
  const label = `E2E ${Date.now().toString(36)}`;

  // Cashier rings up 2 Americanos + 1 Concha and pays cash.
  const cashier = await (await browser.newContext()).newPage();
  await signIn(cashier, "cajero", "Cajero-Demo-2026");
  await expect(cashier).toHaveURL(/\/t\/casacafe\/pos$/);
  await cashier.getByTestId("branch-picker").selectOption({ label: "Centro" });
  const americano = cashier.getByTestId("pos-product").filter({ hasText: "Americano" });
  // Americano has sizes: the chooser opens with "12 oz" ($45) already picked.
  await americano.click();
  await cashier.getByTestId("pos-options-add").click();
  await americano.click();
  await cashier.getByTestId("pos-options-add").click();
  await cashier.getByTestId("pos-product").filter({ hasText: "Concha" }).click();
  await expect(cashier.getByTestId("pos-total")).toHaveText("$118.00");
  await cashier.getByLabel("Nombre del cliente (opcional)").fill(label);
  await cashier.getByLabel("Recibido").fill("200");
  await expect(cashier.getByTestId("pos-change")).toHaveText("$82.00");
  await cashier.getByTestId("pos-charge").click();
  await expect(cashier.getByTestId("pos-done-title")).toHaveText(/Pedido #\d+ cobrado/);
  await expect(cashier.getByTestId("pos-done-change")).toHaveText("Cambio: $82.00");
  await cashier.getByRole("button", { name: "Nueva venta" }).click();
  await expect(cashier.getByTestId("pos-total")).toHaveText("$0.00");

  // Barista moves it through the kitchen.
  const barista = await (await browser.newContext()).newPage();
  await signIn(barista, "barista", "Barista-Demo-2026");
  await expect(barista).toHaveURL(/\/t\/casacafe\/kitchen$/);
  await barista.getByTestId("branch-picker").selectOption({ label: "Centro" });
  const card = (status: string) =>
    barista
      .getByTestId(`kitchen-${status}`)
      .getByTestId("kitchen-order")
      .filter({ hasText: label });
  await expect(card("PENDING")).toContainText("2× Americano");
  await card("PENDING").getByRole("button", { name: "Empezar" }).click();
  await card("PREPARING").getByRole("button", { name: "Marcar listo" }).click();
  await card("READY").getByRole("button", { name: "Entregado" }).click();
  await expect(barista.getByTestId("kitchen-order").filter({ hasText: label })).toHaveCount(0);

  // The owner sees the sale on the dashboard.
  const owner = await (await browser.newContext()).newPage();
  await signIn(owner, "admin", "CasaCafe-Demo-2026");
  const row = owner.getByTestId("recent-orders").getByRole("row").filter({ hasText: label });
  await expect(row).toContainText("$118.00");
  await expect(row).toContainText("Entregado");
  await expect(owner.getByTestId("stat-orders")).not.toHaveText("—");
});

test("a card payment never takes a card number", async ({ page }) => {
  await signIn(page, "cajero", "Cajero-Demo-2026");
  await page.getByTestId("pos-product").filter({ hasText: "Latte" }).click();
  await page.getByTestId("pos-options-add").click();
  await page.getByRole("radio", { name: "Tarjeta" }).click();
  await page.getByLabel("Referencia del voucher (opcional)").fill("4111 1111 1111 1111");
  await page.getByTestId("pos-charge").click();
  await expect(page.getByTestId("pos-error")).toHaveText(/parece un número de tarjeta/);
  await page.getByLabel("Referencia del voucher (opcional)").fill("AUT 778812");
  await page.getByTestId("pos-charge").click();
  await expect(page.getByTestId("pos-done-title")).toBeVisible();
});

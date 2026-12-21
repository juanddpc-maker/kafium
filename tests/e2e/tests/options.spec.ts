import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("sizes and extras change the price at the POS and reach the kitchen", async ({ browser }) => {
  const label = `E2E op ${Date.now().toString(36)}`;
  const cashier = await (await browser.newContext()).newPage();
  await signIn(cashier, "cajero", "Cajero-Demo-2026");
  await cashier.getByTestId("branch-picker").selectOption({ label: "Centro" });

  // Latte $62 + Grande $10 + Avena $12 + Shot extra $15 = $99.
  await cashier.getByTestId("pos-product").filter({ hasText: "Latte" }).click();
  const chooser = cashier.getByTestId("pos-options");
  await expect(chooser.getByRole("button", { name: "Chico", pressed: true })).toBeVisible();
  await chooser.getByTestId("pos-option").filter({ hasText: "Grande" }).click();
  await chooser.getByTestId("pos-option").filter({ hasText: "Avena" }).click();
  await chooser.getByTestId("pos-option").filter({ hasText: "Shot extra" }).click();
  await chooser.getByTestId("pos-options-note").fill("sin canela");
  await expect(cashier.getByTestId("pos-options-add")).toHaveText("Agregar · $99.00");
  await cashier.getByTestId("pos-options-add").click();
  await expect(cashier.getByTestId("pos-line-options")).toHaveText("Grande, Avena, Shot extra");
  await expect(cashier.getByTestId("pos-total")).toHaveText("$99.00");
  await cashier.getByLabel("Nombre del cliente (opcional)").fill(label);
  await cashier.getByTestId("pos-charge").click();
  await expect(cashier.getByTestId("pos-done-title")).toBeVisible();

  const barista = await (await browser.newContext()).newPage();
  await signIn(barista, "barista", "Barista-Demo-2026");
  await barista.getByTestId("branch-picker").selectOption({ label: "Centro" });
  const card = barista.getByTestId("kitchen-order").filter({ hasText: label });
  await expect(card.getByTestId("kitchen-modifiers")).toHaveText("Grande, Avena, Shot extra");
  await expect(card.getByTestId("kitchen-note")).toHaveText("sin canela");
});

test("the customer menu lists sizes and extras with their price", async ({ page }) => {
  await page.goto("/t/casacafe/menu");
  const latte = page.getByTestId("menu-item").filter({ hasText: "Latte" });
  await expect(latte.getByTestId("menu-options")).toContainText("Grande +$10.00");
  await expect(latte.getByTestId("menu-options")).toContainText("Avena +$12.00");
});

test("the owner sees option groups on the products page", async ({ page }) => {
  await signIn(page, "admin", "CasaCafe-Demo-2026");
  await expect(page).toHaveURL(/\/t\/casacafe\/admin$/);
  await page.goto("/t/casacafe/products");
  const groups = page.getByTestId("modifiers-manager");
  await expect(groups.getByTestId("modifier-group").filter({ hasText: "Tamaño" })).toContainText(
    "+$10.00",
  );
  const latte = page.getByTestId("product-row").filter({ hasText: "Latte" });
  await expect(latte.getByTestId("product-groups")).toHaveText("Tamaño · Leche · Extras");
});

test("the POS suggests customers while typing, without accents", async ({ page }) => {
  await signIn(page, "cajero", "Cajero-Demo-2026");
  await page.getByTestId("pos-member-search").fill("lopez ana");
  await page.getByRole("button", { name: /Ana López/ }).click();
  await expect(page.getByTestId("pos-member")).toContainText("Ana López");
});

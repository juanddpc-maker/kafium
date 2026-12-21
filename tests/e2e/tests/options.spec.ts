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

  // Latte 16 oz $72 + Avena $12 + Shot extra $15 = $99.
  await cashier.getByTestId("pos-product").filter({ hasText: "Latte" }).click();
  const chooser = cashier.getByTestId("pos-options");
  await expect(chooser.getByRole("button", { name: /12 oz/, pressed: true })).toBeVisible();
  await chooser.getByTestId("pos-size").filter({ hasText: "16 oz" }).click();
  await chooser.getByTestId("pos-option").filter({ hasText: "Avena" }).click();
  await chooser.getByTestId("pos-option").filter({ hasText: "Shot extra" }).click();
  await chooser.getByTestId("pos-options-note").fill("sin canela");
  await expect(cashier.getByTestId("pos-options-add")).toHaveText("Agregar · $99.00");
  await cashier.getByTestId("pos-options-add").click();
  await expect(cashier.getByTestId("pos-line-options")).toHaveText("16 oz, Avena, Shot extra");
  await expect(cashier.getByTestId("pos-total")).toHaveText("$99.00");
  await cashier.getByLabel("Nombre del cliente (opcional)").fill(label);
  await cashier.getByTestId("pos-charge").click();
  await expect(cashier.getByTestId("pos-done-title")).toBeVisible();

  const barista = await (await browser.newContext()).newPage();
  await signIn(barista, "barista", "Barista-Demo-2026");
  await barista.getByTestId("branch-picker").selectOption({ label: "Centro" });
  const card = barista.getByTestId("kitchen-order").filter({ hasText: label });
  await expect(card.getByTestId("kitchen-size")).toHaveText("16 oz");
  await expect(card.getByTestId("kitchen-modifiers")).toHaveText("Avena, Shot extra");
  await expect(card.getByTestId("kitchen-note")).toHaveText("sin canela");
});

test("the customer menu lists each size's price and the extras", async ({ page }) => {
  await page.goto("/t/casacafe/menu");
  const latte = page.getByTestId("menu-item").filter({ hasText: "Latte" });
  await expect(latte.getByTestId("menu-sizes")).toHaveText(/12 oz\s*\$62\.00\s*16 oz\s*\$72\.00/);
  await expect(latte.getByTestId("menu-options")).toContainText("Avena +$12.00");
  const chocolate = page.getByTestId("menu-item").filter({ hasText: "Chocolate caliente" });
  await expect(chocolate.getByTestId("menu-sizes")).toHaveText(
    /12 oz\s*\$55\.00\s*16 oz\s*\$60\.00/,
  );
});

test("the owner sets a price per size, and a blank size isn't sold", async ({ browser }) => {
  const name = `Moka E2E ${Date.now().toString(36)}`;
  const owner = await (await browser.newContext()).newPage();
  await signIn(owner, "admin", "CasaCafe-Demo-2026");
  await expect(owner).toHaveURL(/\/t\/casacafe\/admin$/);
  await owner.goto("/t/casacafe/products");
  const hot = owner.getByRole("region", { name: "Bebidas calientes" });
  await hot.getByRole("button", { name: "Nuevo producto" }).click();
  const form = owner.getByTestId("product-form");
  await form.getByLabel("Nombre (español)").fill(name);
  // The cafeteria's sizes are offered; 12 oz $75, 16 oz $80, nothing else.
  await form.getByLabel("Precio de 12 oz").fill("75");
  await form.getByLabel("Precio de 16 oz").fill("80");
  await form.getByRole("button", { name: "Crear" }).click();
  const row = owner.getByTestId("product-row").filter({ hasText: name });
  await expect(row.getByTestId("product-price")).toHaveText("12 oz $75.00 · 16 oz $80.00");

  // Only 16 oz from now on.
  await row.getByRole("button", { name: "Editar" }).click();
  await owner.getByTestId("product-form").getByLabel("Precio de 12 oz").fill("");
  await owner.getByTestId("product-form").getByRole("button", { name: "Guardar" }).click();
  await expect(row.getByTestId("product-price")).toHaveText("16 oz $80.00");

  const cashier = await (await browser.newContext()).newPage();
  await signIn(cashier, "cajero", "Cajero-Demo-2026");
  await cashier.getByTestId("pos-product").filter({ hasText: name }).click();
  await expect(cashier.getByTestId("pos-line-options")).toHaveText("16 oz");
  await expect(cashier.getByTestId("pos-total")).toHaveText("$80.00");
});

test("the owner sees option groups on the products page", async ({ page }) => {
  await signIn(page, "admin", "CasaCafe-Demo-2026");
  await expect(page).toHaveURL(/\/t\/casacafe\/admin$/);
  await page.goto("/t/casacafe/products");
  const groups = page.getByTestId("modifiers-manager");
  await expect(groups.getByTestId("modifier-group").filter({ hasText: "Leche" })).toContainText(
    "+$12.00",
  );
  const latte = page.getByTestId("product-row").filter({ hasText: "Latte" });
  await expect(latte.getByTestId("product-groups")).toHaveText("Leche · Extras");
  await expect(latte.getByTestId("product-price")).toHaveText("12 oz $62.00 · 16 oz $72.00");
});

test("the POS suggests customers while typing, without accents", async ({ page }) => {
  await signIn(page, "cajero", "Cajero-Demo-2026");
  await page.getByTestId("pos-member-search").fill("lopez ana");
  await page.getByRole("button", { name: /Ana López/ }).click();
  await expect(page.getByTestId("pos-member")).toContainText("Ana López");
});

test("a new group is put on a whole category of drinks at once", async ({ browser }) => {
  const group = `Toppings ${Date.now().toString(36)}`;
  const owner = await (await browser.newContext()).newPage();
  await signIn(owner, "admin", "CasaCafe-Demo-2026");
  await expect(owner).toHaveURL(/\/t\/casacafe\/admin$/);
  await owner.goto("/t/casacafe/products");
  const manager = owner.getByTestId("modifiers-manager");
  await manager.getByRole("button", { name: "Nuevo grupo" }).click();
  await manager.getByLabel("Nombre del grupo").fill(group);
  await manager.getByRole("button", { name: "Crear" }).click();
  const card = manager.getByTestId("modifier-group").filter({ hasText: group });
  // Until it has drinks it never shows at the POS, and the page says so.
  await expect(card.getByTestId("group-reach")).toHaveText("No sale en caja: elige sus bebidas");
  await card.getByRole("button", { name: "Agregar opción" }).click();
  await card.getByLabel("Opción").fill("Cold foam vainilla");
  await card.getByLabel("Precio extra (MXN)").fill("15");
  await card.getByRole("button", { name: "Agregar", exact: true }).click();
  await expect(card.getByTestId("modifier-option")).toContainText("+$15.00");

  await card.getByTestId("group-products-edit").click();
  const picker = card.getByTestId("group-products");
  await picker.getByRole("checkbox", { name: "Bebidas calientes" }).check();
  await picker.getByTestId("group-products-save").click();
  await expect(card.getByTestId("group-reach")).toHaveText(/En \d+ bebidas/);

  const cashier = await (await browser.newContext()).newPage();
  await signIn(cashier, "cajero", "Cajero-Demo-2026");
  await cashier.getByTestId("pos-product").filter({ hasText: "Americano" }).click();
  await expect(cashier.getByTestId("pos-options")).toContainText(group);
  await expect(cashier.getByTestId("pos-options")).toContainText("Cold foam vainilla");
});

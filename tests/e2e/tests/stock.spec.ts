import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("the owner adds a supply, receives it, logs waste and counts it", async ({ page }) => {
  const name = `Canela E2E ${Date.now().toString(36)}`;
  await signIn(page, "admin", "CasaCafe-Demo-2026");
  await expect(page).toHaveURL(/\/admin$/);
  await page.goto("/t/casacafe/stock");
  await page.getByTestId("branch-picker").selectOption({ label: "Centro" });
  await expect(page.getByTestId("supply-row").filter({ hasText: "Café en grano" })).toBeVisible();

  await page.getByRole("button", { name: "Nuevo insumo" }).click();
  const form = page.getByTestId("supply-form");
  await form.getByLabel("Nombre").fill(name);
  await form.getByLabel("Unidad").selectOption("g");
  await form.getByLabel("Mínimo para avisar").fill("100");
  await form.getByRole("button", { name: "Crear" }).click();

  const row = page.getByTestId("supply-row").filter({ hasText: name });
  await expect(row.getByTestId("supply-stock")).toHaveText("0 g");
  await expect(row).toContainText("Por acabarse");

  await row.getByRole("button", { name: "Entrada" }).click();
  await row.getByTestId("movement-qty").fill("500");
  await row.getByTestId("movement-save").click();
  await expect(row.getByTestId("supply-stock")).toHaveText("500 g");
  await expect(row).not.toContainText("Por acabarse");

  await row.getByRole("button", { name: "Merma" }).click();
  await row.getByTestId("movement-qty").fill("20");
  await row.getByTestId("movement-reason").fill("Se humedeció");
  await row.getByTestId("movement-save").click();
  await expect(row.getByTestId("supply-stock")).toHaveText("480 g");

  await row.getByRole("button", { name: "Conteo" }).click();
  await row.getByTestId("movement-qty").fill("90");
  await row.getByTestId("movement-save").click();
  await expect(row.getByTestId("supply-stock")).toHaveText("90 g");
  await expect(row).toContainText("Por acabarse");
  await expect(page.getByTestId("stock-history")).toContainText("Se humedeció");
});

test("a barista can look at stock but not change it", async ({ page }) => {
  await signIn(page, "barista", "Barista-Demo-2026");
  await expect(page).toHaveURL(/\/kitchen$/);
  await page.goto("/t/casacafe/stock");
  await expect(page.getByTestId("supply-row").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Nuevo insumo" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Entrada" })).toHaveCount(0);
});

import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, slug: string, username: string, password: string) {
  await page.goto(`/t/${slug}/login`);
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByTestId("welcome")).toBeVisible();
}

test("each customer menu shows only its own products with prices in pesos", async ({ page }) => {
  await page.goto("/t/casacafe/menu");
  const casa = page.getByTestId("menu");
  await expect(casa.getByRole("heading", { name: "Bebidas calientes" })).toBeVisible();
  const americano = casa.getByTestId("menu-item").filter({ hasText: "Americano" });
  await expect(americano.getByTestId("menu-price")).toHaveText("$45.00");
  await expect(casa.getByText("Pour over Chiapas")).toHaveCount(0);

  await page.goto("/t/cafeorigen/menu");
  const origen = page.getByTestId("menu");
  await expect(origen.getByText("Pour over Chiapas")).toBeVisible();
  await expect(origen.getByText("Americano")).toHaveCount(0);
});

test("admin creates, edits and archives a product, and the menu follows", async ({ page }) => {
  const stamp = Date.now().toString(36);
  const category = `Prueba ${stamp}`;
  const product = `Té chai ${stamp}`;

  await signIn(page, "casacafe", "admin", "CasaCafe-Demo-2026");
  await page.getByRole("link", { name: "Productos" }).click();
  await expect(page).toHaveURL(/\/t\/casacafe\/products$/);

  await page.getByRole("button", { name: "Nueva categoría" }).click();
  await page.getByLabel("Nombre de la categoría").fill(category);
  await page.getByRole("button", { name: "Crear" }).click();
  const section = page.getByRole("region", { name: category });
  await expect(section).toBeVisible();

  await section.getByRole("button", { name: "Nuevo producto" }).click();
  const form = section.getByTestId("product-form");
  await form.getByLabel("Nombre (español)").fill(product);
  await form.getByLabel("Precio con IVA (MXN)").fill("abc");
  await form.getByRole("button", { name: "Crear" }).click();
  await expect(form.getByRole("alert")).toHaveText(/precio válido/);
  await form.getByLabel("Precio con IVA (MXN)").fill("58.50");
  await form.getByRole("button", { name: "Crear" }).click();
  const row = section.getByTestId("product-row").filter({ hasText: product });
  await expect(row.getByTestId("product-price")).toHaveText("$58.50");

  await page.goto("/t/casacafe/menu");
  const item = page.getByTestId("menu-item").filter({ hasText: product });
  await expect(item.getByTestId("menu-price")).toHaveText("$58.50");
  await page.goto("/t/cafeorigen/menu");
  await expect(page.getByText(product)).toHaveCount(0);

  await page.goto("/t/casacafe/products");
  await row.getByRole("button", { name: "Editar" }).click();
  await section.getByLabel("Precio con IVA (MXN)").fill("61");
  await section.getByRole("button", { name: "Guardar" }).click();
  await expect(row.getByTestId("product-price")).toHaveText("$61.00");

  // A category with products can't be archived.
  await section.getByRole("button", { name: "Archivar" }).first().click();
  await section.getByRole("button", { name: "Sí, archivar" }).click();
  await expect(page.getByTestId("catalog-notice")).toHaveText(/No puedes archivar/);

  await row.getByRole("button", { name: "Archivar" }).click();
  await row.getByRole("button", { name: "Sí, archivar" }).click();
  await expect(section.getByText("Sin productos en esta categoría.")).toBeVisible();
  await section.getByRole("button", { name: "Archivar" }).click();
  await section.getByRole("button", { name: "Sí, archivar" }).click();
  await expect(page.getByRole("region", { name: category })).toHaveCount(0);

  await page.goto("/t/casacafe/menu");
  await expect(page.getByText(product)).toHaveCount(0);
});

test("a cashier sees the catalog read only", async ({ page }) => {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill("cajero");
  await page.getByLabel("Contraseña").fill("Cajero-Demo-2026");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByTestId("admin-forbidden")).toBeVisible();
  await page.goto("/t/casacafe/products");
  await expect(page.getByTestId("read-only")).toBeVisible();
  await expect(page.getByText("Americano")).toBeVisible();
  await expect(page.getByRole("button", { name: "Nueva categoría" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Editar" })).toHaveCount(0);
});

test("unfinished sections stay visible and say when they arrive", async ({ page }) => {
  await signIn(page, "casacafe", "admin", "CasaCafe-Demo-2026");
  const nav = page.getByRole("navigation");
  await expect(nav.getByRole("link", { name: /Punto de venta.*Entrega 2/ })).toBeVisible();
  await expect(nav.getByRole("link", { name: /Clientes.*Entrega 3/ })).toBeVisible();
  await expect(nav.getByRole("link", { name: /Inventario.*Después/ })).toBeVisible();

  await page.goto("/t/casacafe/pos");
  await expect(page.getByTestId("pending-arrives")).toHaveText("Llega en la entrega 2.");
  await page.goto("/t/casacafe/stock");
  await expect(page.getByTestId("pending-arrives")).toHaveText(
    "Todavía sin fecha: va después de las 3 entregas.",
  );
  await page.goto("/t/casacafe/club");
  await expect(page.getByTestId("pending-arrives")).toHaveText("Llega en la entrega 3.");
});

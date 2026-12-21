import { expect, test } from "@playwright/test";

test("home renders in Spanish and reaches the API and database", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Kafium" })).toBeVisible();
  await expect(page.getByText("Plataforma de gestión para negocios de café")).toBeVisible();
  await expect(page.getByText("Beyond the Cup")).toBeVisible();
  await expect(page.getByTestId("api-status")).toHaveText("Funcionando");
  await expect(page.getByTestId("db-status")).toHaveText("Funcionando");
});

test("each demo cafeteria shows only its own brand and branches", async ({ page }) => {
  await page.goto("/t/casacafe/menu");
  await expect(page.getByTestId("tenant-name")).toHaveText("Casa Café");
  const casa = page.getByTestId("branches");
  await expect(casa.getByText("Centro")).toBeVisible();
  await expect(casa.getByText("Otay")).toBeVisible();
  await expect(casa.getByText("Principal")).toHaveCount(0);

  await page.goto("/t/cafeorigen/menu");
  await expect(page.getByTestId("tenant-name")).toHaveText("Café Origen");
  const origen = page.getByTestId("branches");
  await expect(origen.getByText("Principal")).toBeVisible();
  await expect(origen.getByText("Centro")).toHaveCount(0);
});

test("tenant branding comes from the API as CSS variables", async ({ page }) => {
  await page.goto("/t/cafeorigen/menu");
  const primary = await page
    .locator("[data-tenant=cafeorigen]")
    .evaluate((el) => getComputedStyle(el).getPropertyValue("--tenant-primary").trim());
  expect(primary.toUpperCase()).toBe("#52796F");
});

test("unknown cafeteria shows the Kafium 404 page", async ({ page }) => {
  const response = await page.goto("/t/no-existe/menu");
  expect(response?.status()).toBe(404);
  await expect(page.getByTestId("not-found-title")).toBeVisible();
});

test("tenant shells exist for every portal", async ({ page }) => {
  for (const section of ["admin", "pos", "kitchen", "club"]) {
    await page.goto(`/t/casacafe/${section}`);
    await expect(page.getByTestId("section-title")).toBeVisible();
  }
  await page.goto("/control");
  await expect(page.getByRole("heading", { level: 1, name: "Kafium Control" })).toBeVisible();
});

test("language can be switched to English", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Idioma").selectOption("en-US");
  await expect(page.getByText("Coffee Business Management Platform")).toBeVisible();
  await page.context().clearCookies();
});

test("the API is reachable through the web origin", async ({ request }) => {
  const res = await request.get("/api/v1/t/casacafe/public/profile");
  expect(res.status()).toBe(200);
  expect((await res.json()).commercial_name).toBe("Casa Café");
});

test("left sidebar navigates between portals, and opens as a drawer on mobile", async ({
  page,
}) => {
  await page.goto("/t/casacafe/menu");
  await page.getByRole("link", { name: "Punto de venta" }).click();
  await expect(page).toHaveURL(/\/t\/casacafe\/pos$/);
  await expect(page.getByRole("link", { name: "Punto de venta" })).toHaveAttribute(
    "aria-current",
    "page",
  );

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("link", { name: "Cocina" })).toBeHidden();
  await page.getByTestId("open-sidebar").click();
  await page.getByRole("link", { name: "Cocina" }).click();
  await expect(page).toHaveURL(/\/t\/casacafe\/kitchen$/);
});

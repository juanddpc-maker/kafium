import { expect, test, type Page } from "@playwright/test";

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

test("staff areas ask for a login, customer areas don't", async ({ page }) => {
  for (const section of ["admin", "pos", "kitchen"]) {
    await page.goto(`/t/casacafe/${section}`);
    await expect(page).toHaveURL(
      new RegExp(`/t/casacafe/login\\?next=%2Ft%2Fcasacafe%2F${section}$`),
    );
    await expect(page.getByTestId("login-title")).toHaveText("Acceso del personal");
  }
  await page.goto("/t/casacafe/club");
  await expect(page.getByTestId("section-title")).toBeVisible();
  await page.goto("/control");
  await expect(page).toHaveURL(/\/control\/login/);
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

async function signIn(page: Page, slug: string, username: string, password: string) {
  await page.goto(`/t/${slug}/login`);
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("wrong password shows a generic error", async ({ page }) => {
  await signIn(page, "casacafe", "admin", "not-the-password");
  await expect(page.getByTestId("login-error")).toHaveText("Usuario o contraseña incorrectos.");
});

test("admin signs in, sees only their cafeteria, and signs out", async ({ page }) => {
  await signIn(page, "casacafe", "admin", "CasaCafe-Demo-2026");
  await expect(page).toHaveURL(/\/t\/casacafe\/admin$/);
  await expect(page.getByTestId("welcome")).toHaveText("Hola, Admin Casa Café");
  const branches = page.getByTestId("admin-branches");
  await expect(branches.getByText("Centro")).toBeVisible();
  await expect(branches.getByText("Principal")).toHaveCount(0);

  // The Casa Café session does not open Café Origen.
  await page.goto("/t/cafeorigen/admin");
  await expect(page).toHaveURL(/\/t\/cafeorigen\/login/);

  await page.goto("/t/casacafe/admin");
  await page.getByTestId("logout").click();
  await expect(page).toHaveURL(/\/t\/casacafe\/login$/);
  await page.goto("/t/casacafe/admin");
  await expect(page).toHaveURL(/\/t\/casacafe\/login/);
});

test("same username, different cafeteria, different password", async ({ page }) => {
  await signIn(page, "cafeorigen", "admin", "CasaCafe-Demo-2026");
  await expect(page.getByTestId("login-error")).toBeVisible();
  await signIn(page, "cafeorigen", "admin", "CafeOrigen-Demo-2026");
  await expect(page.getByTestId("welcome")).toHaveText("Hola, Admin Café Origen");
});

test("a cashier lands on the POS and the API refuses the admin overview", async ({ page }) => {
  await signIn(page, "casacafe", "cajero", "Cajero-Demo-2026");
  await expect(page).toHaveURL(/\/t\/casacafe\/pos$/);
  await page.goto("/t/casacafe/admin");
  await expect(page.getByTestId("admin-forbidden")).toBeVisible();
});

test("Kafium Control has its own login and lists the cafeterias", async ({ page }) => {
  await page.goto("/control");
  await expect(page).toHaveURL(/\/control\/login/);
  await page.getByLabel("Usuario").fill("superadmin");
  await page.getByLabel("Contraseña").fill("Control-Demo-2026");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page).toHaveURL(/\/control$/);
  const table = page.getByTestId("tenants-table");
  await expect(table.getByText("Casa Café")).toBeVisible();
  await expect(table.getByText("Café Origen")).toBeVisible();
});

test("left sidebar navigates the staff area, and opens as a drawer on mobile", async ({ page }) => {
  await signIn(page, "casacafe", "admin", "CasaCafe-Demo-2026");
  await expect(page.getByTestId("welcome")).toBeVisible();
  await page.getByRole("link", { name: "Productos" }).click();
  await expect(page).toHaveURL(/\/t\/casacafe\/products$/);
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

test("the customer view has no staff menu", async ({ page }) => {
  await page.goto("/t/casacafe/menu");
  await expect(page.getByRole("link", { name: "Punto de venta" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Club" })).toBeVisible();
  await expect(page.getByTestId("staff-login-link")).toBeVisible();
});

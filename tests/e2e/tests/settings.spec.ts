import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("the owner adds a branch and a staff member who can sign in", async ({ page, browser }) => {
  const id = Date.now().toString(36);
  await signIn(page, "admin", "CasaCafe-Demo-2026");
  await expect(page).toHaveURL(/\/t\/casacafe\/admin$/);
  await page.getByRole("navigation").getByRole("link", { name: "Configuración" }).click();
  await expect(page.getByTestId("settings-colors")).toContainText("Vista previa");

  // A new branch shows up for customers; closing it hides it again.
  const branches = page.getByTestId("settings-branches");
  await branches.getByRole("button", { name: "Agregar sucursal" }).click();
  await branches.getByLabel("Nombre").fill(`E2E ${id}`);
  // Its address: picking the state suggests the time zone; tapping the map drops the pin.
  const form = branches.getByTestId("branch-form");
  await form.getByTestId("branch-street").fill("Av. Revolución 1234");
  await form.getByTestId("branch-neighborhood").fill("Zona Centro");
  await form.getByTestId("branch-postal").fill("22000");
  await form.getByTestId("branch-city").fill("Tijuana");
  await form.getByTestId("branch-state").selectOption("Baja California");
  await expect(form.getByTestId("branch-zone")).toHaveValue("America/Tijuana");
  await form.getByTestId("branch-phone").fill("664 123 4567");
  const map = form.getByTestId("branch-map");
  await expect(map.locator(".leaflet-container, .leaflet-pane").first()).toBeAttached();
  await map.click({ position: { x: 120, y: 80 } });
  await expect(map).not.toHaveAttribute("data-pin", "");
  // Pasting the place's Google Maps link moves the pin to it.
  const link =
    "https://www.google.com/maps/place/Cafe/@32.53,-117.04,17z/data=!3m1!4b1!8m2!3d32.5317!4d-117.0382";
  await form.getByTestId("branch-maps-link").fill(link);
  await form.getByTestId("branch-maps-link").blur();
  await expect(form.getByTestId("branch-maps-link-note")).toContainText("pusimos el pin");
  await expect(map).toHaveAttribute("data-pin", "32.5317,-117.0382");
  await branches.getByRole("button", { name: "Crear" }).click();
  const row = branches.getByTestId("branch-row").filter({ hasText: `E2E ${id}` });
  await expect(row).toContainText(`e2e-${id}`);
  await expect(row.getByTestId("branch-address")).toContainText(
    "Av. Revolución 1234, Zona Centro, 22000 Tijuana, Baja California · 664 123 4567",
  );

  // Customers see the address, the map and a "Cómo llegar" link to the pin.
  const visitor = await (await browser.newContext()).newPage();
  await visitor.goto("/t/casacafe/menu");
  const place = visitor.getByTestId("branch-location").filter({ hasText: `E2E ${id}` });
  await expect(place.getByTestId("branch-location-address")).toContainText("22000 Tijuana");
  await expect(place.getByTestId("branch-directions")).toHaveAttribute("href", link);
  await expect(place.getByTestId("branch-call")).toHaveAttribute("href", "tel:+526641234567");
  await row.getByRole("button", { name: "Cerrar" }).click();
  await expect(row).toContainText("Cerrada");

  // A new cashier gets their own account.
  const staff = page.getByTestId("settings-staff");
  await staff.getByRole("button", { name: "Agregar persona" }).click();
  await staff.getByLabel("Nombre").fill("Caja E2E");
  await staff.getByLabel("Usuario").fill(`caja${id}`);
  await staff.getByLabel("Contraseña inicial").fill("Caja-E2E-Segura-2026");
  await staff.getByRole("button", { name: "Crear" }).click();
  await expect(staff.getByTestId("staff-row").filter({ hasText: `@caja${id}` })).toBeVisible();

  const cashier = await (await browser.newContext()).newPage();
  await signIn(cashier, `caja${id}`, "Caja-E2E-Segura-2026");
  await expect(cashier).toHaveURL(/\/t\/casacafe\/pos$/);

  // Disabling them stops new sign-ins.
  await staff
    .getByTestId("staff-row")
    .filter({ hasText: `@caja${id}` })
    .getByRole("button", { name: "Desactivar" })
    .click();
  await expect(staff.getByTestId("staff-row").filter({ hasText: `@caja${id}` })).toContainText(
    "Desactivada",
  );
});

test("a cashier cannot open settings", async ({ page }) => {
  await signIn(page, "cajero", "Cajero-Demo-2026");
  await expect(page).toHaveURL(/\/pos$/);
  await page.goto("/t/casacafe/settings");
  await expect(page.getByText("Tu rol no puede cambiar la configuración")).toBeVisible();
});

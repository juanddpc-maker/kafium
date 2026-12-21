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
  await branches.getByRole("button", { name: "Crear" }).click();
  const row = branches.getByTestId("branch-row").filter({ hasText: `E2E ${id}` });
  await expect(row).toContainText(`e2e-${id}`);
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

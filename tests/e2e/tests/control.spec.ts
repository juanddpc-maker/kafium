import { expect, test } from "@playwright/test";

test("Kafium Control creates a cafeteria, its owner signs in, then it is suspended and archived", async ({
  browser,
}) => {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/control/login");
  await page.getByLabel("Usuario").fill("superadmin");
  await page.getByLabel("Contraseña").fill("Control-Demo-2026");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page).toHaveURL(/\/control$/);

  const suffix = Date.now().toString(36);
  await page.getByTestId("tenant-new").click();
  const form = page.getByTestId("tenant-form");
  await form.getByTestId("tenant-name").fill(`Café Brisa ${suffix}`);
  await expect(form.getByTestId("tenant-slug")).toHaveValue(`cafe-brisa-${suffix}`);
  await form.getByTestId("tenant-branch").fill("Playas");
  await form.getByTestId("tenant-owner").fill("Marisol Díaz");
  await form.getByTestId("tenant-username").fill("marisol");
  await form.getByTestId("tenant-create").click();
  const created = page.getByTestId("tenant-created");
  await expect(created).toContainText(`/t/cafe-brisa-${suffix}`);
  const password = (await created.getByTestId("secret-value").textContent())!;
  expect(password.length).toBeGreaterThanOrEqual(12);
  const slug = `cafe-brisa-${suffix}`;

  // The new owner signs in with the temporary password and lands in their own admin.
  const owner = await (await browser.newContext()).newPage();
  await owner.goto(`/t/${slug}/login`);
  await owner.getByLabel("Usuario").fill("marisol");
  await owner.getByLabel("Contraseña").fill(password);
  await owner.getByRole("button", { name: "Entrar" }).click();
  await expect(owner).toHaveURL(new RegExp(`/t/${slug}/admin$`));

  // Suspend it: the menu says it isn't available. Then archive it (typing the address) and restore.
  await page
    .getByTestId("tenant-row")
    .filter({ hasText: slug })
    .getByTestId("tenant-manage")
    .click();
  const detail = page.getByTestId("tenant-detail");
  await expect(detail.getByTestId("tenant-person")).toContainText("marisol");
  await detail.getByTestId("tenant-suspend").click();
  await detail.getByTestId("tenant-reason").fill("Prueba de suspensión");
  await detail.getByTestId("tenant-suspend-confirm").click();
  await expect(detail.getByTestId("tenant-status")).toHaveText("Suspendida");
  const visitor = await (await browser.newContext()).newPage();
  await visitor.goto(`/t/${slug}/menu`);
  await expect(visitor.getByText("Café Brisa")).toHaveCount(0);

  await detail.getByTestId("tenant-archive").click();
  await expect(detail.getByTestId("tenant-archive-confirm")).toBeDisabled();
  await detail.getByTestId("tenant-confirm").fill(slug);
  await detail.getByTestId("tenant-archive-confirm").click();
  await expect(detail.getByTestId("tenant-status")).toHaveText("Archivada");
  await detail.getByTestId("tenant-restore").click();
  await expect(detail.getByTestId("tenant-status")).toHaveText("Activa");
  await expect(detail.getByTestId("tenant-audit")).toContainText("Restaurada");
  await expect(detail.getByTestId("tenant-audit")).toContainText("Suspendida");

  // Change its address: the old menu link lands on the same page under the new one.
  const moved = `brisa-${suffix}`;
  await detail.getByTestId("tenant-address-change").click();
  await detail.getByTestId("tenant-address-new").fill(moved);
  await expect(detail.getByTestId("tenant-address-save")).toBeDisabled();
  await detail.getByTestId("tenant-address-confirm").fill(slug);
  await detail.getByTestId("tenant-address-save").click();
  await expect(page).toHaveURL(new RegExp(`/control/tenants/${moved}$`));
  await expect(detail.getByTestId("tenant-address-current")).toHaveText(`/t/${moved}`);
  await expect(detail.getByTestId("tenant-address-old")).toContainText(`/t/${slug}`);
  await expect(detail.getByTestId("tenant-audit")).toContainText("Dirección cambiada");
  await visitor.goto(`/t/${slug}/menu`);
  await expect(visitor).toHaveURL(new RegExp(`/t/${moved}/menu$`));
  await expect(visitor.getByText(`Café Brisa ${suffix}`).first()).toBeVisible();

  // Add an administrator (temporary password shown once), rename and deactivate her.
  await detail.getByTestId("person-add").click();
  const personForm = detail.getByTestId("person-form");
  await personForm.getByTestId("person-new-name").fill("Rocío Admin");
  await personForm.getByTestId("person-new-username").fill("rocio");
  await personForm.getByTestId("person-create").click();
  await expect(detail.getByText("Contraseña temporal de rocio:")).toBeVisible();
  const rocio = detail.getByTestId("tenant-person").filter({ hasText: "rocio" });
  await expect(rocio.getByTestId("person-role")).toHaveValue("administrator");
  await rocio.getByTestId("person-edit").click();
  await rocio.getByTestId("person-name-input").fill("Rocío Ramos");
  await rocio.getByRole("button", { name: "Guardar" }).click();
  await expect(rocio).toContainText("Rocío Ramos");
  await rocio.getByTestId("person-toggle").click();
  await expect(rocio.getByTestId("person-disabled")).toHaveText("Desactivado");

  // The only owner can't be switched off.
  const marisol = detail.getByTestId("tenant-person").filter({ hasText: "marisol" });
  await marisol.getByTestId("person-toggle").click();
  await expect(detail.getByRole("alert")).toHaveText(
    "La cafetería necesita al menos un dueño activo.",
  );
});

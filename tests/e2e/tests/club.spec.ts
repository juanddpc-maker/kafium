import { expect, test, type Browser, type Page } from "@playwright/test";

async function signIn(browser: Browser, username: string, password: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page).not.toHaveURL(/login/);
  return page;
}

test("register a customer, open their card, earn stamps and redeem a free drink", async ({
  browser,
}) => {
  const name = `Clienta E2E ${Date.now().toString(36)}`;

  // The owner registers the customer and gets the card link with a QR.
  const owner = await signIn(browser, "admin", "CasaCafe-Demo-2026");
  await owner.goto("/t/casacafe/customers");
  await owner.getByRole("button", { name: "Nuevo cliente" }).click();
  await owner.getByTestId("customer-form").getByLabel("Nombre").fill(name);
  await owner.getByRole("button", { name: "Registrar" }).click();
  const detail = owner.getByTestId("customer-detail");
  await expect(detail.getByRole("heading", { name })).toBeVisible();
  await expect(detail.getByTestId("qr-code")).toBeVisible();
  const url = await detail.getByTestId("card-url").inputValue();
  const code = (await detail.locator(".font-mono").first().textContent())?.trim() ?? "";
  expect(url).toMatch(/\/t\/casacafe\/club\/tarjeta#.{20,}/);

  // Nine stamps by hand (e.g. a paper card brought over).
  await detail.getByLabel("Sellos (+ o −)").fill("9");
  await detail.getByLabel("Motivo").fill("Tarjeta de papel");
  await detail.getByRole("button", { name: "Aplicar" }).click();
  await expect(detail.getByTestId("detail-stamps")).toContainText("9 de 10");
  await detail.getByTestId("habits-open").click();
  const dialog = owner.getByTestId("habits-dialog");
  await expect(dialog.getByTestId("habits-summary")).toHaveText(
    "Todavía no ha comprado con su tarjeta.",
  );
  await owner.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();

  // The customer opens the link on their phone.
  const phone = await (
    await browser.newContext({ viewport: { width: 390, height: 844 } })
  ).newPage();
  await phone.goto(url);
  await expect(phone.getByTestId("card-progress")).toHaveText("9 de 10 sellos");
  await expect(phone.getByTestId("card-code")).toHaveText(code);

  // The cashier finds them by code: a Latte gives the 10th stamp.
  const cashier = await signIn(browser, "cajero", "Cajero-Demo-2026");
  await cashier.getByTestId("pos-product").filter({ hasText: "Latte" }).click();
  await cashier.getByTestId("pos-options-add").click();
  await cashier.getByTestId("pos-member-search").fill(code);
  await cashier.getByRole("button", { name: "Buscar" }).click();
  await expect(cashier.getByTestId("pos-member")).toContainText("9 de 10 sellos");
  await cashier.getByTestId("pos-charge").click();
  await expect(cashier.getByTestId("pos-done-stamps")).toContainText("ganó 1 sello · lleva 10");

  // Next visit: Latte + Concha with the reward, the Latte is free.
  await cashier.getByRole("button", { name: "Nueva venta" }).click();
  await cashier.getByTestId("pos-product").filter({ hasText: "Latte" }).click();
  await cashier.getByTestId("pos-options-add").click();
  await cashier.getByTestId("pos-product").filter({ hasText: "Concha" }).click();
  await cashier.getByTestId("pos-member-search").fill(code);
  await cashier.getByRole("button", { name: "Buscar" }).click();
  await cashier.getByTestId("pos-redeem").check();
  await expect(cashier.getByTestId("pos-discount")).toContainText("$62.00");
  await expect(cashier.getByTestId("pos-total")).toHaveText("$28.00");
  await cashier.getByTestId("pos-charge").click();
  await expect(cashier.getByTestId("pos-done-stamps")).toContainText("Recompensa canjeada");

  await phone.reload();
  await expect(phone.getByTestId("card-progress")).toHaveText("0 de 10 sellos");
  await expect(phone.getByTestId("card-rewards")).toHaveText("Has canjeado 1 tarjeta");

  // Next time the cashier picks them, the panel counts the redeemed card.
  await cashier.getByRole("button", { name: "Nueva venta" }).click();
  await cashier.getByTestId("pos-member-search").fill(code);
  await cashier.getByRole("button", { name: "Buscar" }).click();
  await expect(cashier.getByTestId("pos-member-stats")).toContainText("Canjes1");

  // The owner sees when they come: two orders today, by weekday and time of day.
  await owner.reload();
  await owner.getByRole("search").getByRole("textbox").fill(name);
  await owner.getByRole("search").getByRole("textbox").press("Enter");
  await owner.getByTestId("customer-row").filter({ hasText: name }).dblclick();
  const habits = owner.getByTestId("habits-dialog");
  await expect(habits).toContainText(`Cuándo viene ${name}`);
  await expect(habits.getByTestId("habits-summary")).toContainText("2 pedidos");
  await expect(habits.getByTestId("habits-weekday")).toContainText("2");
  await expect(habits.getByTestId("habits-daypart")).toContainText("100 %");
  await expect(habits.getByTestId("habits-kpi-rewards")).toHaveText("1");
  await expect(habits.getByTestId("habits-kpi-orders")).toHaveText("2");
  await habits.getByTestId("habits-close").click();
  await expect(habits).not.toBeVisible();
});

test("the Club page explains the rules and a bad card link says so", async ({ page }) => {
  await page.goto("/t/casacafe/club");
  await expect(page.getByTestId("club-how")).toHaveText(
    "Junta 10 sellos y recibe: Una bebida gratis.",
  );
  await page.goto("/t/casacafe/club/tarjeta#no-es-un-enlace-valido-de-verdad");
  await expect(page.getByTestId("card-error")).toBeVisible();
  await page.goto("/t/casacafe/club/tarjeta#demo-casacafe-ana-tarjeta-2026");
  await expect(page.getByRole("heading", { name: "Hola, Ana" })).toBeVisible();
});

test("picking a customer at the POS shows their last orders, and one tap repeats one", async ({
  browser,
}) => {
  const name = `Repite E2E ${Date.now().toString(36)}`;
  const owner = await signIn(browser, "admin", "CasaCafe-Demo-2026");
  await owner.goto("/t/casacafe/customers");
  await owner.getByRole("button", { name: "Nuevo cliente" }).click();
  await owner.getByTestId("customer-form").getByLabel("Nombre").fill(name);
  await owner.getByRole("button", { name: "Registrar" }).click();
  const detail = owner.getByTestId("customer-detail");
  await expect(detail.getByRole("heading", { name })).toBeVisible();
  const code = (await detail.locator(".font-mono").first().textContent())?.trim() ?? "";

  // First visit: Latte with oat milk, no cinnamon.
  const cashier = await signIn(browser, "cajero", "Cajero-Demo-2026");
  await cashier.getByTestId("pos-member-search").fill(code);
  await cashier.getByRole("button", { name: "Buscar" }).click();
  const panel = cashier.getByTestId("pos-member");
  await expect(panel).toContainText(name);
  await expect(panel).toContainText("Todavía no tiene pedidos.");
  await cashier.getByTestId("pos-product").filter({ hasText: "Latte" }).click();
  const chooser = cashier.getByTestId("pos-options");
  await chooser.getByTestId("pos-option").filter({ hasText: "Avena" }).click();
  await chooser.getByTestId("pos-options-note").fill("sin canela");
  await cashier.getByTestId("pos-options-add").click();
  const firstTotal = await cashier.getByTestId("pos-total").textContent();
  await cashier.getByTestId("pos-charge").click();
  await expect(cashier.getByTestId("pos-done-title")).toBeVisible();

  // Next visit: the panel shows the order; "Repetir" fills the cart the same way.
  await cashier.getByRole("button", { name: "Nueva venta" }).click();
  await cashier.getByTestId("pos-member-search").fill(code);
  await cashier.getByRole("button", { name: "Buscar" }).click();
  const recent = panel.getByTestId("pos-recent-order");
  await expect(recent).toHaveCount(1);
  await expect(recent).toContainText("1× Latte 12 oz (Avena) · sin canela");
  await expect(panel.getByTestId("pos-member-stats")).toContainText("Visitas1");
  await recent.getByTestId("pos-repeat").click();
  await expect(cashier.getByTestId("pos-line")).toHaveCount(1);
  await expect(cashier.getByTestId("pos-total")).toHaveText(firstTotal ?? "");
  await cashier.getByTestId("pos-favourite").filter({ hasText: "Latte" }).click();
  await expect(cashier.getByTestId("pos-options")).toBeVisible();
});

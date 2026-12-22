import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, username: string, password: string) {
  await page.goto("/t/casacafe/login");
  await page.getByLabel("Usuario").fill(username);
  await page.getByLabel("Contraseña").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test("a customer orders from the menu link, follows it and pays at pickup", async ({ browser }) => {
  // Four people (owner, customer, barista, cashier) and two waits for the
  // customer's page, which refreshes every 10 s: more than the default 30 s.
  test.setTimeout(90_000);
  // The owner makes sure the cafeteria takes orders from its link.
  const owner = await (await browser.newContext()).newPage();
  await signIn(owner, "admin", "CasaCafe-Demo-2026");
  await expect(owner).toHaveURL(/\/admin$/);
  await owner.goto("/t/casacafe/settings");
  const online = owner.getByTestId("settings-online");
  await expect(online.getByTestId("online-state")).toBeVisible();
  if ((await online.getByTestId("online-state").textContent())?.includes("Apagado")) {
    await online.getByTestId("online-toggle").click();
  }
  await expect(online.getByTestId("online-state")).toHaveText("Recibiendo pedidos");

  // The customer, on their phone, adds two Conchas and sends the order.
  const phone = await (
    await browser.newContext({ viewport: { width: 390, height: 844 } })
  ).newPage();
  await phone.goto("/t/casacafe/menu");
  await expect(phone.getByTestId("menu-ordering")).toBeVisible();
  const concha = phone.getByTestId("menu-item").filter({ hasText: "Concha" });
  await concha.getByTestId("menu-add").click();
  await concha.getByTestId("menu-add").click();
  await phone.getByTestId("cart-open").click();
  const checkout = phone.getByTestId("checkout");
  await expect(checkout.getByTestId("checkout-total")).toHaveText("$56.00");
  await checkout.getByTestId("checkout-send").click();
  await expect(checkout.getByRole("alert")).toHaveText("Escribe tu nombre.");
  const name = `Lupita ${Date.now().toString(36)}`;
  await checkout.getByTestId("checkout-name").fill(name);
  await checkout.getByTestId("checkout-send").click();

  await expect(phone).toHaveURL(/\/t\/casacafe\/pedido\//);
  const tracker = phone.getByTestId("order-tracker");
  await expect(tracker.getByTestId("track-status")).toHaveText("Recibimos tu pedido.");
  await expect(tracker.getByTestId("track-total")).toHaveText("$56.00");
  await expect(tracker.getByTestId("track-payment")).toHaveText("Pagas al recoger.");
  const number = (await tracker.getByTestId("track-number").textContent())!.replace("#", "");

  // The barista sees it as an online order still to be charged.
  const barista = await (await browser.newContext()).newPage();
  await signIn(barista, "barista", "Barista-Demo-2026");
  await expect(barista).toHaveURL(/\/kitchen$/);
  await barista.getByTestId("branch-picker").selectOption({ label: "Centro" });
  const ticket = barista
    .getByTestId("kitchen-order")
    .filter({ hasText: `#${number}` })
    .filter({ hasText: name });
  await expect(ticket.getByTestId("kitchen-online")).toContainText("Por cobrar");
  await ticket.getByRole("button").click(); // Preparar
  await expect(tracker.getByTestId("track-status")).toHaveText("Estamos preparando tu pedido.", {
    timeout: 25_000,
  });

  // The cashier charges it in cash when the customer arrives.
  const cashier = await (await browser.newContext()).newPage();
  await signIn(cashier, "cajero", "Cajero-Demo-2026");
  await expect(cashier).toHaveURL(/\/pos$/);
  await cashier.getByTestId("branch-picker").selectOption({ label: "Centro" });
  const waiting = cashier.getByTestId("pos-online-order").filter({ hasText: name });
  await waiting.getByTestId("pos-online-charge").click();
  await waiting.getByTestId("pos-online-received").fill("100");
  await waiting.getByTestId("pos-online-confirm").click();
  await expect(waiting.getByTestId("pos-online-paid")).toHaveText("Cobrado. Cambio: $44.00");
  await expect(tracker.getByTestId("track-payment")).toHaveText("Pagado.", { timeout: 25_000 });
});

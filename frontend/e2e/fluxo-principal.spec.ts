import { expect, test, type Page } from "@playwright/test";

const email = process.env.TIAJUDA_E2E_EMAIL;
const password = process.env.TIAJUDA_E2E_PASSWORD;

test.skip(!email || !password, "Defina TIAJUDA_E2E_EMAIL e TIAJUDA_E2E_PASSWORD (README).");

/** "R$ 13.489,65" -> 1348965 (centavos, sem ponto flutuante). */
function cents(text: string): number {
  const negative = /[-−]/.test(text);
  const digits = Number(text.replace(/\D/g, ""));
  return negative ? -digits : digits;
}

async function login(page: Page) {
  await page.goto("/");
  await page.getByLabel("E-mail").fill(email!);
  await page.getByLabel("Senha").fill(password!);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: "Saldo projetado" })).toBeVisible();
}

function balance(page: Page) {
  return page.getByText("Saldo em caixa hoje").locator("xpath=following-sibling::span[1]");
}

async function goTo(page: Page, name: string) {
  await page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name }).click();
}

// E-mail inexistente, não senha errada no usuário real: cinco erros bloqueariam a conta
// por 15 minutos (proteção do login) e derrubariam as próximas execuções.
test("credenciais inválidas mostram o erro e não entram", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("E-mail").fill(`ninguem-${Date.now()}@exemplo.com`);
  await page.getByLabel("Senha").fill("qualquer-senha-123");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("alert")).toContainText("E-mail ou senha inválidos");
  await expect(page).toHaveURL(/\/entrar/);
});

test("registrar uma entrada muda o saldo do painel; excluir desfaz", async ({ page }) => {
  await login(page);
  await expect(page.getByRole("heading", { name: "O que fazer agora" })).toBeVisible();
  const before = cents(await balance(page).innerText());

  // Registrar.
  const description = `Teste E2E ${Date.now()}`;
  await goTo(page, "Lançamentos");
  await page.getByRole("button", { name: "Novo lançamento" }).click();
  const dialog = page.getByRole("dialog", { name: "Novo lançamento" });
  await dialog.getByRole("button", { name: "Entrada", exact: true }).click();
  await dialog.getByLabel("Valor").fill("123,45");
  await dialog.getByLabel("Descrição").fill(description);
  // Sem categoria escolhida, o navegador não deixa salvar.
  await dialog.getByRole("button", { name: "Salvar lançamento" }).click();
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Categoria").selectOption({ index: 1 });
  await dialog.getByRole("button", { name: "Salvar lançamento" }).click();
  await expect(dialog).toBeHidden();
  const row = page.getByRole("row").filter({ hasText: description });
  await expect(row).toContainText("+ R$ 123,45");

  // O painel reflete o lançamento.
  await goTo(page, "Painel");
  await expect.poll(async () => cents(await balance(page).innerText())).toBe(before + 12345);

  // Excluir (limpa o que o teste criou).
  await goTo(page, "Lançamentos");
  await page.getByRole("button", { name: new RegExp(`^Excluir: ${description}`) }).click();
  const confirm = page.getByRole("dialog", { name: "Excluir lançamento" });
  await confirm.getByRole("button", { name: "Excluir" }).click();
  await expect(confirm).toBeHidden();
  await expect(page.getByRole("row").filter({ hasText: description })).toHaveCount(0);

  await goTo(page, "Painel");
  await expect.poll(async () => cents(await balance(page).innerText())).toBe(before);
});

import { expect, test } from "@playwright/test";

/**
 * O primeiro dia de um negócio do piloto: usuário recém-criado (`cli create-user`), sem
 * empresa. Muda a senha no fim, então só roda uma vez por usuário: na CI, que cria o
 * usuário a cada execução, e só no projeto "desktop".
 */
const email = process.env.TIAJUDA_E2E_NEW_EMAIL;
const password = process.env.TIAJUDA_E2E_PASSWORD;

test.skip(!email || !password, "Defina TIAJUDA_E2E_NEW_EMAIL (usuário novo, sem empresa) e TIAJUDA_E2E_PASSWORD.");

test("primeiro acesso: empresa, conta, lançamento, metas e troca de senha", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "desktop", "Usa o usuário novo uma vez só.");
  const steps = page.getByRole("region", { name: "Primeiros passos" }).or(page.locator("[aria-labelledby=onboarding-title]"));

  await page.goto("/");
  await page.getByLabel("E-mail").fill(email!);
  await page.getByLabel("Senha").fill(password!);
  await page.getByRole("button", { name: "Entrar" }).click();

  // 1. Cadastro da empresa (já vem com as categorias do segmento).
  await page.getByLabel("Nome do negócio").fill("Salão de Teste E2E");
  await page.getByLabel("Segmento").selectOption("beauty_and_wellness");
  await page.getByLabel("Porte").selectOption("mei");
  await page.getByRole("button", { name: "Cadastrar e continuar" }).click();
  await expect(steps).toContainText("0 de 3 concluídos");

  // 2. Conta com o saldo de hoje.
  await steps.getByRole("link", { name: "Cadastrar contas" }).click();
  await page.getByRole("button", { name: "Nova conta" }).click();
  const account = page.getByRole("dialog", { name: "Nova conta" });
  await account.getByLabel("Nome").fill("Banco");
  await account.getByLabel("Tipo").selectOption("bank");
  await account.getByLabel("Saldo de hoje").fill("1.000,00");
  await account.getByRole("button", { name: "Cadastrar conta" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Banco" })).toContainText("R$ 1.000,00");

  const nav = page.getByRole("navigation", { name: "Principal" });
  await nav.getByRole("link", { name: "Painel" }).click();
  await expect(steps).toContainText("1 de 3 concluídos");
  await expect(page.getByText("Nenhuma sugestão por enquanto")).toBeVisible();

  // 3. Primeiro lançamento: o saldo do painel acompanha.
  await steps.getByRole("link", { name: "Lançar" }).click();
  await page.getByRole("button", { name: "Novo lançamento" }).click();
  const entry = page.getByRole("dialog", { name: "Novo lançamento" });
  await entry.getByRole("button", { name: "Entrada", exact: true }).click();
  await entry.getByLabel("Valor").fill("200");
  await entry.getByLabel("Descrição").fill("Primeiro atendimento");
  await entry.getByLabel("Categoria").selectOption({ index: 1 });
  await entry.getByRole("button", { name: "Salvar lançamento" }).click();
  await expect(entry).toBeHidden();
  await nav.getByRole("link", { name: "Painel" }).click();
  await expect(page.getByText("Saldo em caixa hoje").locator("xpath=following-sibling::span[1]")).toHaveText("R$ 1.200,00");

  // 4. Metas.
  await steps.getByRole("link", { name: "Definir metas" }).click();
  await page.getByLabel("Reserva mínima de caixa (dias)").fill("30");
  await page.getByLabel("Margem desejada (%)").fill("15");
  await page.getByLabel("Limite para parcelas de dívida (% das vendas)").fill("10");
  await page.getByRole("button", { name: /Salvar/ }).click();
  await expect(page.getByText("Parâmetros salvos.")).toBeVisible();
  await nav.getByRole("link", { name: "Painel" }).click();
  // Com um dia de histórico, o movimento ainda está pendente; contas e metas, não.
  await expect(steps).toContainText("2 de 3 concluídos");

  // 5. Troca da senha recebida: encerra a sessão e exige a nova.
  const newPassword = `${password!}-nova`;
  await page.getByRole("link", { name: /Minha conta/ }).click();
  await page.getByLabel("Senha atual").fill(password!);
  await page.getByLabel("Nova senha", { exact: true }).fill(newPassword);
  await page.getByLabel("Confirme a nova senha").fill(newPassword);
  await page.getByRole("button", { name: "Trocar senha" }).click();
  await expect(page.getByText("Senha alterada. Entre com a nova senha.")).toBeVisible();
  await page.getByLabel("E-mail").fill(email!);
  await page.getByLabel("Senha").fill(newPassword);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: "Salão de Teste E2E" })).toBeVisible();
});

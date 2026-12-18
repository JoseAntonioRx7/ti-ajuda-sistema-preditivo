import { defineConfig, devices } from "@playwright/test";

/**
 * Testes de ponta a ponta no navegador, contra o backend de verdade.
 *
 * Pré-requisitos (README): API em http://localhost:8000 com uma empresa de demonstração
 * (`python -m app.cli seed-demo`) e as credenciais em TIAJUDA_E2E_EMAIL / TIAJUDA_E2E_PASSWORD.
 * O Vite é iniciado aqui se não estiver rodando.
 */
const baseURL = process.env.TIAJUDA_E2E_BASE_URL ?? "http://localhost:5173";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: "list",
  use: {
    baseURL,
    locale: "pt-BR",
    timezoneId: "America/Sao_Paulo",
    trace: "off",
    // Para testar a pilha de produção local (deploy/, domínio localhost com certificado
    // do próprio Caddy). Nunca ligue contra um servidor de verdade.
    ignoreHTTPSErrors: process.env.TIAJUDA_E2E_IGNORE_HTTPS === "1",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "celular", use: { ...devices["Pixel 7"] } },
  ],
  webServer: process.env.TIAJUDA_E2E_BASE_URL
    ? undefined
    : { command: "npm run dev -- --port 5173 --strictPort", url: baseURL, reuseExistingServer: true },
});

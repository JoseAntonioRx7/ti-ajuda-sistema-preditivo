/**
 * Token de acesso SÓ em memória (nunca localStorage: um script injetado o leria).
 * A sessão sobrevive a recarregar a página pelo cookie HttpOnly de renovação, que o
 * JavaScript não enxerga: ao abrir, o app chama /auth/refresh.
 */

type Listener = () => void;

let accessToken: string | null = null;
const expiredListeners = new Set<Listener>();

export const session = {
  get token(): string | null {
    return accessToken;
  },
  set(token: string): void {
    accessToken = token;
  },
  clear(): void {
    accessToken = null;
  },
  /** A renovação falhou: quem escuta (o AuthProvider) manda o usuário ao login. */
  expire(): void {
    accessToken = null;
    expiredListeners.forEach((listener) => listener());
  },
  onExpired(listener: Listener): () => void {
    expiredListeners.add(listener);
    return () => expiredListeners.delete(listener);
  },
};

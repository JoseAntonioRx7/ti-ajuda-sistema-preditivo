/**
 * Cliente da API, tipado pelo contrato (src/api/schema.d.ts, gerado do OpenAPI).
 *
 * Fluxo de sessão (README do backend): Bearer em toda requisição; num 401, uma única
 * renovação (compartilhada entre as requisições que falharam juntas) e nova tentativa.
 */

import createClient from "openapi-fetch";

import type { components, paths } from "./schema";
import { session } from "./session";

export type Schemas = components["schemas"];

const AUTH_PATHS = ["/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/logout"];

function withToken(request: Request): Request {
  const token = session.token;
  if (!token) return request;
  const headers = new Headers(request.headers);
  headers.set("Authorization", `Bearer ${token}`);
  return new Request(request, { headers });
}

let refreshing: Promise<Schemas["AccessTokenResponse"] | null> | null = null;

/** Renova a sessão pelo cookie. Várias chamadas simultâneas esperam a mesma renovação. */
export function refreshSession(): Promise<Schemas["AccessTokenResponse"] | null> {
  refreshing ??= fetch("/api/v1/auth/refresh", { method: "POST", credentials: "same-origin" })
    .then(async (response) => {
      if (!response.ok) return null;
      const body = (await response.json()) as Schemas["AccessTokenResponse"];
      session.set(body.access_token);
      return body;
    })
    .catch(() => null)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

export async function authFetch(request: Request): Promise<Response> {
  const isAuthCall = AUTH_PATHS.some((path) => new URL(request.url).pathname === path);
  const retry = request.clone();
  const response = await fetch(withToken(request));
  if (response.status !== 401 || isAuthCall) return response;
  if ((await refreshSession()) === null) {
    session.expire();
    return response;
  }
  return fetch(withToken(retry));
}

export const api = createClient<paths>({
  baseUrl: typeof window === "undefined" ? "http://localhost" : window.location.origin,
  fetch: authFetch,
  credentials: "same-origin",
});

// --- Erros ------------------------------------------------------------------------------

type ValidationItem = { loc: (string | number)[]; msg: string; type: string };
type ErrorBody = { detail?: string | ValidationItem[]; code?: string; error_id?: string };

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  /** Mensagens por campo do formulário (erros de validação 422). */
  readonly fields: Record<string, string>;

  constructor(status: number, message: string, code?: string, fields: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

const VALIDATION_MESSAGES: Record<string, string> = {
  missing: "Preencha este campo.",
  string_too_short: "Preencha este campo.",
  string_too_long: "Texto longo demais.",
  decimal_parsing: "Informe um valor válido.",
  decimal_max_places: "Use no máximo 2 casas decimais.",
  greater_than: "Informe um valor maior que zero.",
  greater_than_equal: "Valor abaixo do mínimo permitido.",
  less_than_equal: "Valor acima do máximo permitido.",
  date_from_datetime_parsing: "Informe uma data válida.",
  date_parsing: "Informe uma data válida.",
  uuid_parsing: "Escolha uma opção.",
  enum: "Escolha uma opção válida.",
  literal_error: "Escolha uma opção válida.",
};

function toApiError(response: Response, body: ErrorBody | undefined): ApiError {
  const detail = body?.detail;
  if (Array.isArray(detail)) {
    const fields: Record<string, string> = {};
    for (const item of detail) {
      const field = item.loc.filter((part) => part !== "body" && part !== "query").join(".");
      fields[field || "_"] ??= VALIDATION_MESSAGES[item.type] ?? "Valor inválido.";
    }
    return new ApiError(response.status, "Confira os campos destacados.", body?.code, fields);
  }
  if (typeof detail === "string") return new ApiError(response.status, detail, body?.code);
  if (response.status >= 500) {
    const suffix = body?.error_id ? ` (código ${body.error_id})` : "";
    return new ApiError(response.status, `Erro no servidor${suffix}. Tente de novo.`, body?.code);
  }
  return new ApiError(response.status, "Não foi possível concluir a operação.", body?.code);
}

/** Resultado de uma chamada do openapi-fetch -> o dado, ou ApiError. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result: { data?: T; error?: unknown; response: Response };
  try {
    result = await call;
  } catch {
    throw new ApiError(0, "Sem conexão com o servidor. Verifique a internet e tente de novo.");
  }
  if (result.response.ok) return result.data as T;
  throw toApiError(result.response, result.error as ErrorBody | undefined);
}

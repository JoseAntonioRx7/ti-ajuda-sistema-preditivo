import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, authFetch, unwrap } from "./client";
import { session } from "./session";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function stubFetch(handler: (url: string, auth: string | null) => Response | Promise<Response>) {
  const calls: { url: string; auth: string | null }[] = [];
  const fake = vi.fn(async (input: RequestInfo | URL) => {
    const request = input instanceof Request ? input : new Request(new URL(String(input), "http://localhost"));
    const call = { url: new URL(request.url).pathname, auth: request.headers.get("Authorization") };
    calls.push(call);
    return handler(call.url, call.auth);
  });
  vi.stubGlobal("fetch", fake);
  return calls;
}

describe("authFetch", () => {
  beforeEach(() => session.set("velho"));
  afterEach(() => {
    vi.unstubAllGlobals();
    session.clear();
  });

  it("renova a sessão num 401 e repete a chamada com o token novo", async () => {
    const calls = stubFetch((url, auth) => {
      if (url === "/api/v1/auth/refresh") return json(200, { access_token: "novo", token_type: "bearer", expires_in: 900 });
      return auth === "Bearer novo" ? json(200, { ok: true }) : json(401, { detail: "expirado" });
    });

    const response = await authFetch(new Request("http://localhost/api/v1/users/me"));

    expect(response.status).toBe(200);
    expect(calls.map((c) => c.url)).toEqual(["/api/v1/users/me", "/api/v1/auth/refresh", "/api/v1/users/me"]);
    expect(session.token).toBe("novo");
  });

  it("chamadas que falham juntas esperam UMA renovação", async () => {
    const calls = stubFetch((url, auth) => {
      if (url === "/api/v1/auth/refresh") return json(200, { access_token: "novo", token_type: "bearer", expires_in: 900 });
      return auth === "Bearer novo" ? json(200, {}) : json(401, {});
    });

    await Promise.all([
      authFetch(new Request("http://localhost/api/v1/a")),
      authFetch(new Request("http://localhost/api/v1/b")),
      authFetch(new Request("http://localhost/api/v1/c")),
    ]);

    expect(calls.filter((c) => c.url === "/api/v1/auth/refresh")).toHaveLength(1);
  });

  it("se a renovação falha, encerra a sessão e devolve o 401 original", async () => {
    stubFetch(() => json(401, { detail: "não autenticado" }));
    const expired = vi.fn();
    const off = session.onExpired(expired);

    const response = await authFetch(new Request("http://localhost/api/v1/users/me"));

    off();
    expect(response.status).toBe(401);
    expect(expired).toHaveBeenCalledOnce();
    expect(session.token).toBeNull();
  });

  it("não tenta renovar quando o próprio login responde 401", async () => {
    const calls = stubFetch(() => json(401, { detail: "E-mail ou senha incorretos." }));

    const response = await authFetch(new Request("http://localhost/api/v1/auth/login", { method: "POST" }));

    expect(response.status).toBe(401);
    expect(calls).toHaveLength(1);
  });
});

describe("unwrap", () => {
  const result = (status: number, error?: unknown) => ({
    data: undefined,
    error,
    response: new Response(null, { status }),
  });

  it("traduz erros de validação por campo", async () => {
    const call = Promise.resolve(
      result(422, {
        detail: [
          { loc: ["body", "amount"], msg: "x", type: "greater_than" },
          { loc: ["body", "category_id"], msg: "x", type: "uuid_parsing" },
        ],
      }),
    );

    const error = await unwrap(call).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).fields).toEqual({
      amount: "Informe um valor maior que zero.",
      category_id: "Escolha uma opção.",
    });
  });

  const failure = (call: Promise<ReturnType<typeof result>>) =>
    unwrap(call).then(
      () => {
        throw new Error("deveria falhar");
      },
      (e: unknown) => e as ApiError,
    );

  it("usa a mensagem de regra de negócio do servidor", async () => {
    const error = await failure(Promise.resolve(result(422, { detail: "A conta está inativa.", code: "business_rule" })));
    expect(error.message).toBe("A conta está inativa.");
    expect(error.code).toBe("business_rule");
  });

  it("mostra o código do erro 500 para o suporte", async () => {
    const error = await failure(Promise.resolve(result(500, { error_id: "abc123" })));
    expect(error.message).toBe("Erro no servidor (código abc123). Tente de novo.");
  });

  it("falha de rede vira mensagem de conexão", async () => {
    const error = await failure(Promise.reject(new TypeError("Failed to fetch")));
    expect(error.status).toBe(0);
    expect(error.message).toMatch(/Sem conexão/);
  });
});

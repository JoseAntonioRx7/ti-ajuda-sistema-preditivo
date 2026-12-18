# TIajuda

Plataforma de inteligência empresarial para microempreendedores e pequenos negócios.
Uma iniciativa da **TIentrega**.

> **Estado atual: Etapa 6 concluída**: fundação, autenticação, empresas, módulo
> financeiro, indicadores (com qualidade dos dados, parâmetros e alertas), projeção de
> caixa de até 90 dias e sugestões calculadas com registro das decisões. Ainda não há
> interface (Etapa 7). Plano e decisões em [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).
>
> **Fase atual: uso interno da TIentrega.** O cadastro aberto está desligado; contas são
> criadas por administradores da plataforma.

## Requisitos

- Python 3.12+
- PostgreSQL 16 (local ou via Docker)

## Primeiros passos

```bash
# 1. Banco de dados (cria também o banco tiajuda_test na primeira execução)
docker compose up -d db

# 2. Ambiente Python
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env

# 3. Gere a chave JWT e coloque em TIAJUDA_JWT_SECRET_KEY no .env
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 4. Schema
alembic upgrade head

# 5. Primeiro administrador da plataforma (a senha é pedida no terminal)
python -m app.cli create-admin --email voce@tientrega.com.br --name "Seu Nome"

# 6. API
uvicorn app.main:app --reload
```

### Fluxo de autenticação (para o frontend)

1. `POST /api/v1/auth/login` → `access_token` no corpo (guarde **só em memória**) e
   cookie `HttpOnly` de renovação.
2. Envie `Authorization: Bearer <access_token>` nas requisições.
3. Ao receber `401`, chame `POST /api/v1/auth/refresh` (com `credentials: "include"`) e
   repita a requisição. Se o refresh também der `401`, envie o usuário ao login.
4. `POST /api/v1/auth/logout` encerra a sessão do dispositivo.

- Liveness: <http://localhost:8000/api/v1/health>
- Readiness (verifica o banco): <http://localhost:8000/api/v1/health/ready>
- Documentação interativa (fora de produção): <http://localhost:8000/docs>

## Qualidade

```bash
cd backend
pytest            # roda contra o PostgreSQL real, banco tiajuda_test
ruff check .      # lint
ruff format .     # formatação
mypy app tests    # tipagem estrita
```

Os testes **apagam e recriam** o schema do banco de teste. Por segurança, o nome do banco
precisa terminar com `_test`. Para usar outro endereço, exporte no shell:

```bash
export TIAJUDA_TEST_DATABASE_URL=postgresql+psycopg://usuario:senha@host:5432/meubanco_test
```

## Migrações

```bash
alembic revision --autogenerate -m "descricao"   # gera rascunho: SEMPRE revise o arquivo
alembic upgrade head
alembic downgrade -1
```

O teste `test_models_and_migrations_are_in_sync` falha se um model for alterado sem a
migração correspondente.

## Etapa 6 — o que foi entregue

`GET /api/v1/companies/{company_id}/diagnoses/current` transforma cada alerta em uma
sugestão com opções e valores calculados, por exemplo: "faltam R$ 1.300,00 até 23/12;
renegociar o prazo de Fornecedor de farinha (R$ 500,00) cobre 38,5% da falta". Cada
sugestão traz os números usados em `figures`.

`POST /diagnoses` grava o diagnóstico com a evidência daquele momento, e
`PATCH /diagnoses/{id}/recommendations/{id}` registra a decisão da empresa (aceita,
descartada, feita). O texto é gerado por regras; o LLM ficou para depois do piloto.
Detalhes em `docs/ARQUITETURA.md` §14.

## Etapa 5 — o que foi entregue

`GET /api/v1/companies/{company_id}/analytics/projection?horizon_days=30|60|90` projeta o
saldo dia a dia. A conta parte do saldo de hoje, soma as contas a receber (deslocadas pelo
atraso médio de recebimento da empresa), subtrai as contas a pagar e aplica a média do dia
a dia dos últimos 90 dias.

A margem de erro é medida no histórico da própria empresa (backtesting). Os alertas ganharam
"saldo projetado negativo" e "reserva vai ficar abaixo da meta". Detalhes em
`docs/ARQUITETURA.md` §13.

## Etapa 4 — o que foi entregue

Indicadores sob `/api/v1/companies/{company_id}/analytics`:
- `summary`: indicadores do período e posição de hoje, com fórmula, limitações e qualidade dos dados;
- `monthly`: série mês a mês;
- `categories`: participação por categoria;
- `alerts`: comparação com os parâmetros que a própria empresa define em `parameters`.

As categorias ganharam a natureza do fluxo (operacional, investimento, dívidas, sócios). Empréstimo recebido e retirada do sócio deixam de contar como receita ou despesa. Detalhes em `docs/ARQUITETURA.md` §12.

Empresas criadas antes desta etapa: chame de novo `POST /categories/defaults`. Ele é idempotente e acrescenta só as categorias novas ("Empréstimos recebidos", "Pagamento de empréstimos", "Aportes dos sócios", "Retiradas dos sócios", "Compra/Venda de equipamentos").

## Etapa 3 — o que foi entregue

Módulo financeiro sob `/api/v1/companies/{company_id}`: contas de caixa com saldo,
categorias (sugeridas por segmento, com custo fixo/variável), lançamentos realizados,
transferências entre contas, contas a pagar e a receber com liquidação parcial, estorno e
cancelamento, e dívidas com geração de parcelas. Detalhes em `docs/ARQUITETURA.md` §11.

Primeiro uso de uma empresa, na ordem:

1. `POST /companies/{id}/categories/defaults` cria as categorias sugeridas para o segmento.
2. `POST /companies/{id}/cash-accounts` cadastra cada lugar onde há dinheiro, com o saldo
   inicial e a data dele.
3. A partir daí: lançamentos, contas a pagar/receber e dívidas.

## Etapa 2 — o que foi entregue

Autenticação (argon2id, JWT de 15 min, token de renovação rotativo com detecção de reuso,
bloqueio por tentativas), administração de contas pela equipe TIentrega, empresas com
papéis (owner/admin/member/viewer), gestão de membros, validação de CPF/CNPJ (inclusive
CNPJ alfanumérico), auditoria com `X-Request-ID`, CLI e CI. Detalhes em
`docs/ARQUITETURA.md` §10.

## Etapa 1 — o que foi entregue

| Item | Onde |
|---|---|
| Configuração por variáveis de ambiente, com bloqueio de configurações inseguras em produção | `app/core/config.py` |
| Conexão PostgreSQL (SQLAlchemy 2 + psycopg 3) e sessão por requisição | `app/core/database.py` |
| Tratamento seguro de erros (sem vazamento de detalhes internos) | `app/core/errors.py` |
| Health checks de liveness e readiness | `app/modules/health/` |
| Modelagem: usuários, empresas, vínculos, contas de caixa, categorias, lançamentos, contas a pagar/receber, dívidas, auditoria | `app/modules/*/models.py` |
| Migração inicial revisada | `alembic/versions/0001_initial_schema.py` |
| Testes: constraints financeiras, isolamento entre empresas no banco, migrações, health, configuração | `tests/` |

## Dados de teste

Todos os dados usados nos testes são **fictícios** (`tests/factories.py`) e não servem
como evidência de desempenho do sistema em empresas reais.

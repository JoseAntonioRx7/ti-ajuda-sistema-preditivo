# TIajuda

Plataforma de inteligência empresarial para microempreendedores e pequenos negócios.
Uma iniciativa da **TIentrega**.

> **Estado atual: Etapa 2 — Autenticação e empresas concluída.** Ainda não há endpoints
> financeiros nem interface. Veja o plano completo em [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).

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
cp .env.example .env               # Windows: copy .env.example .env

# 3. Schema
alembic upgrade head

# 4. API
uvicorn app.main:app --reload
```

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

## Endpoints disponíveis

| Método | Rota (prefixo `/api/v1`) | Acesso |
|---|---|---|
| GET | `/health`, `/health/ready` | público |
| POST | `/auth/register` | público |
| POST | `/auth/login` | público; devolve token de acesso e grava cookie de refresh |
| POST | `/auth/refresh` | cookie de refresh; rotaciona o token |
| POST | `/auth/logout` | cookie de refresh; encerra a sessão do dispositivo |
| GET | `/users/me` | autenticado |
| POST / GET | `/companies` | autenticado; quem cria vira `owner` |
| GET | `/companies/{company_id}` | qualquer participante da empresa |
| PATCH | `/companies/{company_id}` | `admin` ou `owner` |

Na documentação interativa (`/docs`), faça login, copie o `access_token` e use o botão
**Authorize**.

## Etapa 2 — o que foi entregue

| Item | Onde |
|---|---|
| Hash de senha argon2id, com rehash automático quando os parâmetros mudam | `app/core/security.py` |
| JWT de acesso (15 min, HS256 fixo, emissor e tipo validados) | `app/core/security.py` |
| Refresh token opaco em cookie httpOnly/Secure/SameSite=Strict, com rotação e revogação da sessão inteira ao detectar reuso | `app/modules/authentication/` |
| Login com resposta e tempo iguais para e-mail inexistente e senha errada | `authentication/service.py` |
| Contexto de empresa + papéis (`owner > admin > member > viewer`); empresa alheia responde 404 | `companies/dependencies.py` |
| CRUD de empresas com validação de CPF/CNPJ, **incluindo CNPJ alfanumérico** (jul/2026) | `companies/`, `app/core/br_documents.py` |
| Auditoria de cadastro, login, criação e alteração (só campos alterados), com `X-Request-ID` | `audit/service.py`, `core/request_context.py` |
| Erros de validação sem eco dos valores enviados (senhas não voltam na resposta) | `app/core/errors.py` |
| Migração 0002 revisada manualmente | `alembic/versions/0002_authentication.py` |
| 107 testes, incluindo suíte de isolamento entre empresas via API | `tests/` |

## Etapa 1 — o que foi entregue

| Item | Onde |
|---|---|
| Configuração por variáveis de ambiente, com bloqueio de configurações inseguras em produção | `app/core/config.py` |
| Conexão PostgreSQL (SQLAlchemy 2 + psycopg 3) e sessão por requisição | `app/core/database.py` |
| Tratamento seguro de erros (sem vazamento de detalhes internos) | `app/core/errors.py` |
| Health checks de liveness e readiness | `app/modules/health/` |
| Modelagem: usuários, empresas, vínculos, contas de caixa, categorias, lançamentos, contas a pagar/receber, dívidas, auditoria | `app/modules/*/models.py` |
| Migração inicial revisada | `alembic/versions/0001_initial_schema.py` |
| 29 testes: constraints financeiras, isolamento entre empresas no banco, migrações, health, configuração | `tests/` |

## Dados de teste

Todos os dados usados nos testes são **fictícios** (`tests/factories.py`) e não servem
como evidência de desempenho do sistema em empresas reais.

# TIajuda — Arquitetura, modelo de dados e plano de implementação

> Documento vivo. Versão 0.1 — Etapa 1 (Fundação).
> Projeto: TIajuda — uma iniciativa da TIentrega.

---

## 1. Diagnóstico do repositório

Nenhum repositório existente estava acessível no momento do início (GitHub não conectado e nenhuma pasta local compartilhada). **Premissa adotada: projeto greenfield.** Se existir código anterior, este documento deve ser revisado contra ele antes da Etapa 2 — principalmente modelagem e autenticação.

---

## 2. Arquitetura recomendada

**Monólito modular em Python/FastAPI, PostgreSQL como única fonte de verdade, frontend React separado (SPA) consumindo a API REST.**

### Por que monólito modular
- Um único deploy, um único banco, transações ACID simples entre módulos (ex.: liquidar uma conta a pagar e gerar a movimentação de caixa na mesma transação).
- Fronteiras entre módulos são mantidas por **código** (pacotes, imports unidirecionais, serviços), não por rede. Se um módulo precisar escalar separadamente no futuro (ex.: `predictive_engine` rodando em worker), a fronteira já existe.

### Decisões técnicas e justificativas

| Decisão | Escolha | Justificativa |
|---|---|---|
| Acesso a dados | SQLAlchemy 2.x **síncrono** + psycopg 3 | O FastAPI executa rotas síncronas em threadpool; a carga esperada (pequenos negócios) não exige async. Síncrono simplifica testes, Alembic e a integração com Pandas no motor analítico. Migrar para async depois é localizado na camada `core/database.py` e repositórios. |
| Enums no banco | `VARCHAR` + `CHECK` (não `ENUM` nativo do Postgres) | Alterar `ENUM` nativo exige migrações manuais e locks. `VARCHAR + CHECK` é validado no banco e evolui com uma migração simples. |
| Valores monetários | `NUMERIC(14,2)` ↔ `Decimal` | Nunca `float`. 14 dígitos cobrem até R$ 999 bilhões. Moeda única (BRL) no MVP. |
| Identificadores | UUID v4 | Não expõe volume de registros nem permite enumeração de IDs entre empresas. |
| Isolamento multiempresa | `company_id` em toda tabela de negócio + **chaves estrangeiras compostas** `(company_id, id)` | O banco **impede** que um lançamento da empresa A referencie categoria, conta ou título da empresa B, mesmo se houver bug no serviço. Ver §4.3. |
| Datas financeiras | `DATE` para fatos financeiros, `TIMESTAMPTZ` para eventos do sistema | Um pagamento acontece "no dia 05", não "às 05 03:00 UTC". Evita erros de fuso na agregação mensal. |
| Migrações | Alembic, revisadas manualmente | Autogenerate é usado como rascunho; um teste garante que models e migrações estão sincronizados. |
| Testes | Pytest contra **PostgreSQL real** | SQLite não reproduz `NUMERIC`, `CHECK`, FKs compostas nem `gen_random_uuid()`. Testar em outro banco esconderia exatamente os erros que importam. |
| Empacotamento | `pyproject.toml` + pip | Suficiente. Ferramentas como uv/poetry podem entrar depois se o lock de dependências virar problema real. |

### Regime financeiro do MVP: **caixa**
O MVP trabalha em regime de caixa: uma receita "existe" quando o dinheiro entra. Contas a receber são **expectativas**, não saldo. Isso é coerente com a realidade do microempreendedor e com o requisito de não confundir previsto com realizado. Consequência explícita: o "resultado financeiro simplificado" **não é lucro contábil** (não considera competência, depreciação, estoque etc.) e a interface deve dizer isso.

---

## 3. Diagrama de componentes

```mermaid
flowchart LR
    subgraph Frontend["Frontend (React + TypeScript)"]
        UI[Dashboard / Telas]
    end

    subgraph API["Backend — FastAPI (monólito modular)"]
        direction TB
        R[Routers HTTP<br/>validação Pydantic] --> CTX[Contexto de empresa<br/>autenticação + autorização]
        CTX --> SVC

        subgraph SVC[Serviços de domínio]
            direction LR
            AUTH[authentication / users]
            COMP[companies]
            FIN[financial]
        end

        subgraph INTEL[Inteligência — camadas em sequência]
            direction LR
            IND[indicators<br/>funções puras] --> RISK[analytics<br/>regras + estatística]
            IND --> PRED[predictive_engine<br/>modelos plugáveis]
            RISK --> REC[recommendations]
            PRED --> REC
            REC --> AI[ai<br/>interpretação via LLM]
        end

        FIN --> IND
        AUD[audit]
    end

    DB[(PostgreSQL)]
    LLM[[Provedor de LLM<br/>via adaptador]]

    UI -->|HTTPS / JSON| R
    SVC --> DB
    INTEL --> DB
    AUD --> DB
    AI -.->|dados minimizados<br/>e consentidos| LLM
```

**Regras de dependência entre módulos** (imports permitidos apenas nesta direção):

```
core ← users ← companies ← financial ← indicators ← analytics / predictive_engine ← recommendations ← ai
                                                                                  audit (usado por todos)
```

- `indicators` é **funções puras** (entram séries/DataFrames, saem resultados com metadados). Não acessa banco nem HTTP — por isso é trivialmente testável.
- `ai` nunca calcula nada; recebe um objeto estruturado já calculado e devolve texto validado por schema.
- Nenhum módulo de inteligência é chamado de dentro de endpoints de CRUD.

### Estrutura interna de cada módulo

```
modules/<modulo>/
  models.py      # ORM (SQLAlchemy)
  schemas.py     # contratos de entrada/saída (Pydantic)
  repository.py  # consultas; SEMPRE recebe company_id
  service.py     # regras de negócio; não conhece HTTP
  router.py      # endpoints; só traduz HTTP ↔ serviço
```

Arquivos só são criados quando houver conteúdo. Na Etapa 1 existem apenas `models.py`.

---

## 4. Modelagem do banco de dados

### 4.1 Diagrama de entidades

Tabelas **implementadas na Etapa 1** estão marcadas com ✅. As demais estão desenhadas para validar a coerência do modelo, mas serão migradas nas etapas correspondentes (justificativa em §4.4).

```mermaid
erDiagram
    USER ||--o{ COMPANY_MEMBERSHIP : "participa"
    COMPANY ||--o{ COMPANY_MEMBERSHIP : "possui membros"
    COMPANY ||--o{ CASH_ACCOUNT : "possui"
    COMPANY ||--o{ FINANCIAL_CATEGORY : "define"
    COMPANY ||--o{ FINANCIAL_TRANSACTION : "registra"
    COMPANY ||--o{ ACCOUNT_PAYABLE : "deve"
    COMPANY ||--o{ ACCOUNT_RECEIVABLE : "tem a receber"
    COMPANY ||--o{ DEBT : "contrai"
    COMPANY ||--o{ AUDIT_LOG : "auditada em"

    CASH_ACCOUNT ||--o{ FINANCIAL_TRANSACTION : "movimenta"
    FINANCIAL_CATEGORY ||--o{ FINANCIAL_TRANSACTION : "classifica"
    FINANCIAL_CATEGORY ||--o{ ACCOUNT_PAYABLE : "classifica"
    FINANCIAL_CATEGORY ||--o{ ACCOUNT_RECEIVABLE : "classifica"
    FINANCIAL_CATEGORY ||--o{ FINANCIAL_CATEGORY : "subcategoria"
    ACCOUNT_PAYABLE ||--o{ FINANCIAL_TRANSACTION : "liquidada por"
    ACCOUNT_RECEIVABLE ||--o{ FINANCIAL_TRANSACTION : "liquidada por"
    DEBT ||--o{ ACCOUNT_PAYABLE : "parcelas"

    COMPANY ||--o{ FINANCIAL_INDICATOR : "Etapa 4"
    COMPANY ||--o{ RISK_ALERT : "Etapa 4"
    COMPANY ||--o{ FORECAST : "Etapa 5"
    COMPANY ||--o{ FINANCIAL_DIAGNOSIS : "Etapa 6"
    FINANCIAL_DIAGNOSIS ||--o{ RECOMMENDATION : "gera"
    RECOMMENDATION ||--o{ ACTION_PLAN : "acompanhada por"
    RISK_ALERT }o--o{ RECOMMENDATION : "fundamenta"

    USER {
        uuid id PK
        string email UK "normalizado em minúsculas"
        string password_hash "Etapa 2: argon2"
        string full_name
        bool is_active
        timestamptz created_at
        timestamptz updated_at
    }
    COMPANY {
        uuid id PK
        string name
        string legal_document "CPF/CNPJ, opcional"
        string segment "lista controlada"
        string business_size "MEI, ME, EPP, OUTRO"
        string timezone
        timestamptz created_at
        timestamptz updated_at
    }
    COMPANY_MEMBERSHIP {
        uuid id PK
        uuid user_id FK
        uuid company_id FK
        string role "owner, admin, member, viewer"
    }
    CASH_ACCOUNT {
        uuid id PK
        uuid company_id FK
        string name
        string kind "cash, bank, digital_wallet"
        numeric opening_balance
        date opening_balance_on
        bool is_active
    }
    FINANCIAL_CATEGORY {
        uuid id PK
        uuid company_id FK
        uuid parent_id FK "mesma empresa"
        string name
        string kind "income, expense"
    }
    FINANCIAL_TRANSACTION {
        uuid id PK
        uuid company_id FK
        uuid cash_account_id FK "mesma empresa"
        uuid category_id FK "mesma empresa"
        uuid payable_id FK "opcional"
        uuid receivable_id FK "opcional"
        string kind "income, expense"
        numeric amount "> 0"
        date occurred_on "data do caixa"
        string description
        uuid created_by_user_id FK
    }
    ACCOUNT_PAYABLE {
        uuid id PK
        uuid company_id FK
        uuid category_id FK
        uuid debt_id FK "parcela de dívida"
        string counterparty "fornecedor/credor"
        numeric amount "> 0"
        date issued_on
        date due_on
        string status "open, partially_settled, settled, cancelled"
    }
    ACCOUNT_RECEIVABLE {
        uuid id PK
        uuid company_id FK
        uuid category_id FK
        string counterparty "cliente"
        numeric amount "> 0"
        date issued_on
        date due_on
        string status "open, partially_settled, settled, cancelled"
    }
    DEBT {
        uuid id PK
        uuid company_id FK
        string creditor
        string kind "loan, financing, overdraft, credit_card, supplier, tax, other"
        numeric principal_amount
        numeric monthly_interest_rate "opcional"
        date contracted_on
        int installments_count "opcional"
        numeric reported_balance "saldo informado"
        date reported_balance_on
        string status "active, settled, renegotiated, cancelled"
    }
    AUDIT_LOG {
        uuid id PK
        uuid company_id FK "nulo p/ eventos de conta"
        uuid actor_user_id FK
        string action
        string entity_type
        uuid entity_id
        jsonb changes "antes/depois"
        string request_id
        timestamptz created_at
    }
```

### 4.2 Decisões de modelagem que respondem aos requisitos

1. **Entidade nova: `CashAccount` (conta de caixa/banco).** O briefing pede "saldo disponível", mas sem saldo inicial esse indicador é impossível de calcular corretamente — somar receitas menos despesas dá apenas a *variação* do período. `opening_balance` + `opening_balance_on` resolvem isso e permitem separar dinheiro em caixa físico, banco e carteiras digitais (Pix, maquininha).
2. **Previsto × realizado.** `FinancialTransaction` representa **somente dinheiro que efetivamente entrou ou saiu**. Contas a pagar/receber são obrigações futuras. Quando um título é liquidado, o serviço cria uma `FinancialTransaction` vinculada (`payable_id`/`receivable_id`). Isso:
   - impede a dupla contagem (despesa lançada manualmente + conta paga);
   - permite pagamentos parciais (vários lançamentos para um título);
   - gera o histórico de pontualidade necessário para detectar atrasos.
3. **"Vencido" não é status armazenado.** É derivado de `due_on < hoje AND status IN (open, partially_settled)`. Armazenar "overdue" exigiria um job diário e ficaria desatualizado.
4. **Valor pago não é coluna.** É a soma dos lançamentos vinculados — uma única fonte de verdade. O `status` é mantido pelo serviço na mesma transação da liquidação.
5. **Dívidas.** Dívidas com parcelas geram `AccountPayable` com `debt_id`; o saldo devedor é a soma das parcelas em aberto. Para dívidas sem cronograma (cartão rotativo, cheque especial), `reported_balance` + `reported_balance_on` registram o saldo informado pelo usuário, com data — o sistema não inventa saldo.
6. **`payable_id` e `receivable_id` são mutuamente exclusivos**, e o `kind` do lançamento deve ser coerente com o título (validado no serviço; o `CHECK` garante a exclusividade).
7. **`AuditLog` é append-only** e guarda o diff em `JSONB`. Atende ao "histórico de alterações relevantes" e à LGPD (rastreabilidade) sem versionar todas as tabelas.

### 4.3 Isolamento entre empresas no nível do banco

Toda tabela de negócio tem `company_id NOT NULL` e uma restrição `UNIQUE (company_id, id)`. As referências internas usam **FK composta**:

```sql
FOREIGN KEY (company_id, category_id)
  REFERENCES financial_categories (company_id, id)
```

Resultado: é fisicamente impossível gravar um lançamento da empresa A apontando para uma categoria da empresa B. Essa é a primeira camada. As outras, nas próximas etapas:

| Camada | Etapa | Mecanismo |
|---|---|---|
| Banco | 1 ✅ | FKs compostas + `company_id NOT NULL` |
| Aplicação | 2 | Dependência `get_company_context` valida a participação (`CompanyMembership`) e o papel em **toda** rota `/companies/{company_id}/...`; repositórios exigem `company_id` como parâmetro obrigatório |
| Testes | 2–3 | Suíte de isolamento: usuário de A tenta ler/alterar/excluir recursos de B em todos os endpoints |
| Defesa adicional | avaliar | Row-Level Security do PostgreSQL, se a superfície de API crescer |

### 4.4 Por que as tabelas analíticas não entram agora

`FinancialIndicator`, `RiskAlert`, `Forecast`, `FinancialDiagnosis`, `Recommendation` e `ActionPlan` dependem de decisões que só serão tomadas nas Etapas 4–6 (granularidade dos indicadores, formato das evidências, como versionar modelos preditivos). Migrá-las agora geraria migrações de correção logo em seguida. O diagrama acima garante que elas se encaixam no modelo; a criação acontece quando seus serviços existirem.

Antecipando a Etapa 5: `Forecast` terá cabeçalho (modelo, versão, período histórico usado, premissas, métricas de backtesting) e uma tabela filha `ForecastPoint` (data, valor estimado, limite inferior, limite superior) — o que permite comparar previsão × realizado depois.

---

## 5. Estrutura de diretórios

```
tiajuda/
├── README.md
├── docker-compose.yml          # PostgreSQL para desenvolvimento
├── infra/postgres/init/        # cria o banco de testes no primeiro boot
├── docs/
│   └── ARQUITETURA.md
└── backend/
    ├── pyproject.toml
    ├── .env.example
    ├── alembic.ini
    ├── alembic/
    │   ├── env.py
    │   └── versions/
    │       └── 0001_initial_schema.py
    ├── app/
    │   ├── main.py             # create_app()
    │   ├── core/
    │   │   ├── config.py       # Settings (variáveis de ambiente)
    │   │   ├── database.py     # engine, sessões, dependência get_db
    │   │   ├── errors.py       # tratamento seguro de erros
    │   │   └── logging.py
    │   ├── db/
    │   │   ├── base.py         # Base, convenção de nomes, mixins, tipo Money
    │   │   └── registry.py     # importa todos os models (Alembic)
    │   └── modules/
    │       ├── health/         # /health e /health/ready
    │       ├── users/
    │       ├── companies/
    │       ├── financial/
    │       └── audit/
    └── tests/
        ├── conftest.py
        ├── test_health.py
        ├── test_migrations.py
        ├── factories.py        # dados fictícios
        ├── test_financial_constraints.py
        ├── test_tenant_isolation_db.py
        └── test_config.py
```

Módulos futuros (`authentication`, `indicators`, `analytics`, `predictive_engine`, `recommendations`, `ai`, `reports`) entram na etapa em que tiverem código. Pastas vazias não comunicam arquitetura; código comunica.

---

## 6. Dependências

**Etapa 1 (instaladas agora)**

| Pacote | Uso |
|---|---|
| fastapi, uvicorn | API HTTP |
| pydantic-settings | configuração tipada via variáveis de ambiente |
| sqlalchemy 2.x, psycopg 3 | ORM e driver PostgreSQL |
| alembic | migrações |
| pytest, httpx2 | testes (httpx2 é o cliente exigido pelo `TestClient` do Starlette atual) |
| ruff, mypy | lint e checagem de tipos |

**Planejadas (entram quando forem usadas)**

| Etapa | Pacote | Motivo |
|---|---|---|
| 2 | pwdlib[argon2] | hash de senhas (argon2id); preferido ao passlib, que está sem manutenção ativa |
| 2 | PyJWT | tokens de acesso |
| 4 | pandas, numpy | séries e agregações dos indicadores |
| 5 | statsmodels | suavização exponencial, intervalos de previsão |
| 5+ | scikit-learn | só se um modelo de ML superar os baselines no backtesting |
| 6 | SDK do provedor de LLM | atrás de um adaptador `LLMProvider` |
| 7 | React, TypeScript, Vite, Recharts, TanStack Query | frontend |

---

## 7. Riscos técnicos e de produto

| # | Risco | Impacto | Mitigação |
|---|---|---|---|
| 1 | **Dados escassos e irregulares.** Microempreendedores lançam de forma intermitente; meses "vazios" podem significar "sem movimento" ou "não lançou". | Indicadores e previsões enganosos | Portão de qualidade de dados antes de qualquer previsão; o sistema pergunta em vez de assumir zero; indicadores exibem cobertura do período |
| 2 | **Seis pontos mensais geram intervalos de previsão muito largos.** | Previsões estatísticas pouco úteis no início | Ver §8: a projeção de curto prazo mais valiosa no MVP é **determinística** (títulos agendados), complementada por baseline estatístico |
| 3 | Dupla contagem entre lançamentos manuais e liquidação de títulos | Saldo errado, perda de confiança | Liquidação sempre gera o lançamento vinculado; UX deixa claro o caminho único |
| 4 | Vazamento de dados entre empresas | Crítico (confiança, LGPD) | §4.3 — quatro camadas, com testes automatizados |
| 5 | Envio de dados empresariais a provedor de LLM | LGPD, confidencialidade | Consentimento por empresa, envio só de agregados (sem nomes de clientes/fornecedores), registro da finalidade, adaptador permite provedor alternativo |
| 6 | Usuário interpretar "resultado simplificado" como lucro | Decisões erradas | Nome, descrição e limitação explícitos em cada indicador (exigência da Etapa 4) |
| 7 | Escopo amplo para um time pequeno | Atraso, dispersão | Entregas por etapa com testes; módulos criados sob demanda |

---

## 8. Recomendações sobre o briefing

Pontos em que o plano original pode ser melhorado:

1. **Projeção de caixa de curto prazo não precisa de modelo estatístico para começar.** Para os próximos 30–90 dias, as contas a pagar/receber já cadastradas são a melhor informação disponível. Proposta para a Etapa 5: `saldo projetado = saldo atual + recebíveis agendados (ajustados pelo histórico de atraso) − pagáveis agendados − baseline de gastos não agendados`. Os modelos de séries temporais entram para os fluxos *não agendados* e para horizontes maiores. Isso entrega valor real com pouco histórico — exatamente a situação do público-alvo.
2. **`analytics` e `anomaly_detection` se sobrepõem no MVP.** Ambos serão regras + estatística simples (z-score, variação contra a média móvel). Sugiro começar com um único módulo `analytics` e extrair `anomaly_detection` quando houver métodos estatísticos que justifiquem a separação.
3. **`reports` não está no MVP** (§2 do briefing). Fica fora até haver demanda.
4. **Categorias padrão por segmento.** Oferecer um conjunto inicial de categorias conforme o segmento da empresa reduz o atrito do cadastro e melhora a qualidade dos dados — o que alimenta diretamente os indicadores. Entra na Etapa 3.

---

## 9. Plano da Etapa 1 — Fundação

| # | Entrega | Critério de aceite |
|---|---|---|
| 1 | Estrutura do projeto e configuração por ambiente | App sobe com `uvicorn app.main:app`; configurações só via variáveis de ambiente |
| 2 | Conexão PostgreSQL | `/api/v1/health/ready` responde 200 com banco disponível e 503 sem ele |
| 3 | Modelagem inicial | Models de `users`, `companies`, `financial`, `audit` com tipos decimais, `CHECK`s e FKs compostas |
| 4 | Migração inicial | `alembic upgrade head` cria o schema; `downgrade base` remove tudo |
| 5 | Configuração de testes | Pytest contra PostgreSQL real, banco de teste isolado, rollback por teste |
| 6 | Testes de fundação | Migração sincronizada com os models; constraints financeiras; isolamento entre empresas no nível do banco |

**Status:** ✅ concluída — 29 testes passando contra PostgreSQL 16, `ruff` e `mypy --strict` sem erros.

**Próxima etapa (2):** cadastro e autenticação (argon2 + JWT com refresh token rotativo), CRUD de empresas, dependência de contexto de empresa com verificação de papel e a primeira suíte de testes de isolamento via API.

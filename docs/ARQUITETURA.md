# TIajuda — Arquitetura, modelo de dados e plano de implementação

> Documento vivo. Versão 0.8 — Etapas 1 (Fundação), 2 (Autenticação, empresas e permissões), 3 (Módulo financeiro), 4 (Indicadores, qualidade dos dados e alertas), 5 (Projeção de caixa), 6 (Diagnóstico e sugestões), 7 (Interface web) e 8 (Preparação do piloto).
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

Arquivos só são criados quando houver conteúdo. O módulo `financial` é grande demais para um `service.py` e um `router.py` únicos: tem `services/` e `routers/` com um arquivo por assunto (contas, categorias, lançamentos, títulos, dívidas), mantendo um único `repository.py` e um único `schemas.py`.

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

    COMPANY ||--o| FINANCIAL_PARAMETERS : "parâmetros (Etapa 4)"
    COMPANY ||--o{ FORECAST : "Etapa 5"
    COMPANY ||--o{ FINANCIAL_DIAGNOSIS : "Etapa 6"
    FINANCIAL_DIAGNOSIS ||--o{ RECOMMENDATION : "gera"
    RECOMMENDATION ||--o{ ACTION_PLAN : "acompanhada por"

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
        string cost_behavior "fixed, variable (só despesa operacional)"
        string activity "operating, investing, financing, owner"
    }
    FINANCIAL_PARAMETERS {
        uuid company_id PK
        int min_cash_reserve_days "opcional"
        numeric target_operating_margin "opcional"
        numeric max_debt_service_ratio "opcional"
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
| Aplicação | 2 ✅ | Dependência `get_company_context` valida a participação (`CompanyMembership`) e o papel em **toda** rota `/companies/{company_id}/...`; repositórios exigem `company_id` como parâmetro obrigatório |
| Testes | 2 ✅ | Suíte de isolamento que **descobre automaticamente** toda rota com `{company_id}` (via OpenAPI) e exige 404 para quem não participa da empresa e 401 para anônimos |
| Defesa adicional | avaliar | Row-Level Security do PostgreSQL, se a superfície de API crescer |

### 4.4 Por que as tabelas analíticas não entram agora

**Atualização da Etapa 4:** indicadores e alertas **não são gravados**; são calculados a cada consulta (ver §12.6). `FinancialIndicator` e `RiskAlert` saíram do diagrama.

`Forecast`, `FinancialDiagnosis`, `Recommendation` e `ActionPlan` dependem de decisões que só serão tomadas nas Etapas 4–6 (granularidade dos indicadores, formato das evidências, como versionar modelos preditivos). Migrá-las agora geraria migrações de correção logo em seguida. O diagrama acima garante que elas se encaixam no modelo; a criação acontece quando seus serviços existirem.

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
    │       ├── 0001_initial_schema.py
    │       ├── 0002_authentication_and_platform_roles.py
    │       ├── 0003_financial_core.py
    │       └── 0004_analytics.py
    ├── app/
    │   ├── main.py             # create_app()
    │   ├── cli.py              # create-admin
    │   ├── core/
    │   │   ├── config.py       # Settings (variáveis de ambiente)
    │   │   ├── database.py     # engine, sessões, dependência get_db
    │   │   ├── errors.py       # exceções → respostas HTTP
    │   │   ├── exceptions.py   # exceções de domínio
    │   │   ├── security.py     # senhas, JWT, tokens de renovação
    │   │   ├── br_documents.py # CPF/CNPJ (inclusive alfanumérico)
    │   │   ├── request_context.py  # X-Request-ID
    │   │   └── logging.py
    │   ├── db/
    │   │   ├── base.py         # Base, convenção de nomes, mixins, tipo Money
    │   │   └── registry.py     # importa todos os models (Alembic)
    │   └── modules/
    │       ├── health/         # /health e /health/ready
    │       ├── authentication/ # login, sessões, cookies, dependências de auth
    │       ├── users/
    │       ├── companies/      # + permissions.py e dependencies.py (contexto de empresa)
    │       ├── financial/
    │       │   ├── models.py · schemas.py · repository.py
    │       │   ├── default_categories.py  # categorias sugeridas por segmento
    │       │   ├── common.py              # "hoje" no fuso da empresa, auditoria
    │       │   ├── services/              # accounts, categories, transactions, titles, debts
    │       │   └── routers/               # idem + presenters.py
    │       ├── analytics/                 # Etapa 4 (lê financial; financial não lê daqui)
    │       │   ├── models.py              # parâmetros da empresa
    │       │   ├── periods.py · facts.py  # período e fatos agregados (puros)
    │       │   ├── data.py                # consultas agregadas (único acesso ao banco)
    │       │   ├── catalog.py             # nome, fórmula e limitação de cada indicador
    │       │   ├── indicators.py · quality.py · alerts.py  # cálculos puros
    │       │   ├── projection.py          # projeção de caixa e backtesting (Etapa 5, puro)
    │       │   ├── text.py                # R$, datas e % nas mensagens
    │       │   └── service.py · schemas.py · router.py
    │       ├── advisor/                   # Etapa 6 (lê analytics; analytics não lê daqui)
    │       │   ├── rules.py               # sugestões calculadas a partir dos alertas (puro)
    │       │   ├── models.py              # diagnóstico gravado e decisão sobre cada sugestão
    │       │   └── service.py · schemas.py · router.py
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

Módulos futuros (`predictive_engine`, `recommendations`, `ai`, `reports`) entram na etapa em que tiverem código. Pastas vazias não comunicam arquitetura; código comunica.

---

## 6. Dependências

**Em uso**

| Pacote | Uso |
|---|---|
| fastapi, uvicorn | API HTTP |
| pydantic-settings | configuração tipada via variáveis de ambiente |
| sqlalchemy 2.x, psycopg 3 | ORM e driver PostgreSQL |
| alembic | migrações |
| pwdlib[argon2] | hash de senhas (argon2id); preferido ao passlib, sem manutenção ativa — *Etapa 2* |
| PyJWT | tokens de acesso — *Etapa 2* |
| email-validator | validação de e-mail nos schemas — *Etapa 2* |
| pytest, httpx2 | testes (httpx2 é o cliente exigido pelo `TestClient` do Starlette atual) |
| ruff, mypy | lint e checagem de tipos |

**Planejadas (entram quando forem usadas)**

| Etapa | Pacote | Motivo |
|---|---|---|
| 6+ | pandas, numpy | séries temporais. **Não entraram nas Etapas 4 e 5:** as agregações são `GROUP BY` no PostgreSQL e a aritmética é `Decimal`; pandas converteria dinheiro para float sem ganho para somas por grupo |
| 6+ | statsmodels | suavização exponencial com sazonalidade. **Não entrou na Etapa 5:** exige pelo menos dois anos de histórico mensal, e o piloto interno começa com meses. Ver §13.1 |
| 5+ | scikit-learn | só se um modelo de ML superar os baselines no backtesting |
| depois do piloto | SDK do provedor de LLM | atrás de um adaptador `LLMProvider`. **Adiado na Etapa 6:** ver §14.1 |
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
| 8 | Autogenerate do Alembic ignora CHECK constraints | Regra de negócio criada no model mas ausente no banco | `test_check_constraints_match_models` compara as CHECKs dos models com as do banco. Aconteceu de fato nas migrações 0002 e 0003 |
| 9 | Parcelas de dívida misturam amortização e juros | Indicadores tratarem pagamento de principal como despesa operacional | ✅ Etapa 4: parcelas (`payable.debt_id`) entram sempre como dívida, nunca como despesa operacional. Os juros embutidos ficam junto (limitação declarada no indicador) |
| 10 | Limites do portão de qualidade são escolhas de produto (30 dias, 15 dias, 20%) | Bloquear indicador útil ou liberar indicador ruim | Constantes nomeadas em `analytics/quality.py`, a revisar com o uso interno; cada bloqueio diz o motivo |
| 12 | Projeção sem sazonalidade (dezembro forte, janeiro fraco) | Saldo projetado errado em meses atípicos | Horizonte máximo de 90 dias; margem de erro medida no histórico (o viés aparece em `mean_error`); modelo sazonal quando houver 2 anos de dados |
| 13 | Conta lançada direto e também agendada (aluguel) | Valor contado duas vezes na projeção | Aviso `possible_double_counting` com o nome das categorias. Desde a Etapa 7 é **informativo** (não rebaixa a projeção): a mesma categoria com vendas do dia e títulos a receber é normal e gerava alarme falso (§15.4) |
| 11 | Natureza da categoria (operacional, dívida, sócios, investimento) depende do usuário | Empréstimo lançado em "Vendas" volta a inflar o faturamento | Categorias sugeridas já vêm classificadas; o formulário de lançamento mostra a natureza ao lado de cada categoria e não vem com nenhuma pré-escolhida |
| 15 | Tela e API fora de sincronia (campo renomeado, rota nova) | Tela quebrada em produção | Tipos do frontend gerados do OpenAPI; teste `test_frontend_api_contract_is_up_to_date` no backend; `typecheck` e ponta a ponta na CI |
| 14 | Sugestão lida como ordem, ou regra simples demais para o caso | Decisão ruim atribuída ao sistema | Sugestões são **opções com o tamanho de cada uma**, com premissas em texto e números em `figures`. O motivo do descarte (`status_note`) mostra quais regras precisam melhorar |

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

---

## 10. Etapa 2 — Autenticação, empresas e permissões

**Status:** ✅ concluída — 115 testes passando contra PostgreSQL 16, `ruff` e `mypy --strict` sem erros.

### 10.1 Contexto: fase interna antes da comercial

A TIajuda será usada primeiro **internamente pela TIentrega**, e só depois aberta ao mercado. O código já nasce multiempresa (a mesma base serve às duas fases), mas o comportamento muda por configuração, sem reescrita:

| Aspecto | Fase interna (agora) | Abertura comercial |
|---|---|---|
| Criação de contas | Apenas administradores da plataforma (`POST /users` ou CLI) | `TIAJUDA_ALLOW_PUBLIC_SIGNUP=true` libera `POST /auth/register` |
| Vínculo a empresas | Por e-mail de conta já existente | Convites por e-mail (etapa futura) |
| Acesso da equipe TIentrega aos dados | Só com vínculo explícito à empresa | Idem — nunca implícito |

**Decisão importante:** ser administrador da plataforma **não** dá acesso aos dados financeiros das empresas. Na fase comercial, os clientes vão confiar dados sensíveis à TIentrega; o acesso de suporte precisa ser explícito, auditável e consentido (LGPD, menor privilégio). Isso foi decidido agora porque mudar depois exigiria rever todas as rotas.

### 10.2 Autenticação

| Item | Decisão | Por quê |
|---|---|---|
| Senhas | argon2id (pwdlib), 10–128 caracteres, sem regras de composição; recusa senha igual ao e-mail ou repetitiva | Recomendação NIST SP 800-63B: comprimento protege mais que regras que geram senhas previsíveis. Limite superior evita abuso de CPU |
| Token de acesso | JWT HS256, 15 min, com `iss`, `aud`, `type` e `ver` (versão de credenciais) | Curto para limitar dano em caso de vazamento. `ver` invalida na hora todos os tokens após troca de senha ou desativação |
| Token de renovação | Valor opaco aleatório, armazenado só como SHA-256, **rotacionado a cada uso** | Precisa ser revogável. Reuso de token já rotacionado = cópia roubada → a família inteira é revogada e o evento é auditado |
| Entrega ao frontend | Acesso no corpo (guardar em memória); renovação em cookie `HttpOnly`, `SameSite=Strict`, `Path=/api/v1/auth`, `Secure` em produção | Inacessível a JavaScript (XSS) e não enviado por outros sites (CSRF) |
| Força bruta | Bloqueio temporário após 5 falhas (configurável); mensagem de erro única | Não revela se o e-mail existe nem se a conta está bloqueada. Tempo de resposta igualado para e-mail inexistente |
| Usuário a cada requisição | Recarregado do banco | Desativação vale imediatamente |

Limitação conhecida: o bloqueio por conta não substitui limitação de taxa por IP. Esta fica no proxy reverso (Nginx/Cloudflare) no deploy, onde é mais eficiente.

### 10.3 Papéis por empresa

| Ação | viewer | member | admin | owner |
|---|:-:|:-:|:-:|:-:|
| Ver empresa e membros | ✓ | ✓ | ✓ | ✓ |
| Registrar movimentações (Etapa 3) | | ✓ | ✓ | ✓ |
| Editar dados da empresa | | | ✓ | ✓ |
| Adicionar/alterar/remover member e viewer | | | ✓ | ✓ |
| Gerenciar admins e owners | | | | ✓ |

A empresa nunca fica sem owner (verificado com bloqueio de linhas, seguro contra operações simultâneas). Qualquer membro pode sair, exceto o último owner.

### 10.4 Outras entregas

- **CNPJ alfanumérico.** Desde julho de 2026 a Receita Federal emite CNPJs com letras nas 12 primeiras posições. A restrição da Etapa 1 (só dígitos) recusaria esses clientes; a migração `0002` corrige o banco, e `app/core/br_documents.py` valida os dígitos verificadores de CPF, CNPJ numérico e alfanumérico (módulo 11 com valor ASCII − 48).
- **Exceções de domínio** (`app/core/exceptions.py`): serviços não conhecem HTTP; respostas de erro têm `detail` e `code` estáveis para o frontend.
- **`X-Request-ID`** em toda resposta, gravado na auditoria e usado como código de erro 500.
- **Auditoria** de login (sucesso e falha, com motivo), logout, troca de senha, reuso de token, criação/edição de empresa e mudanças de membros — na mesma transação da operação.
- **CLI** `python -m app.cli create-admin` para criar o primeiro administrador.
- **CI** no GitHub Actions: lint, tipos e testes com PostgreSQL 16 a cada push e pull request.
- Bug encontrado no teste manual e corrigido com teste de regressão: um ponto de entrada que não importasse todos os models (o CLI) falhava ao resolver chaves estrangeiras. Agora `core/database.py` registra todos os models.

### 10.5 Endpoints

| Método | Rota | Acesso |
|---|---|---|
| POST | `/api/v1/auth/register` | Público, se habilitado |
| POST | `/api/v1/auth/login` · `/refresh` · `/logout` | Público (refresh/logout usam o cookie) |
| GET/PATCH | `/api/v1/users/me` | Autenticado |
| POST | `/api/v1/users/me/password` | Autenticado (encerra todas as sessões) |
| POST | `/api/v1/users` | Administrador da plataforma |
| PATCH | `/api/v1/users/{user_id}/status` | Administrador da plataforma |
| POST/GET | `/api/v1/companies` | Autenticado (lista só as próprias) |
| GET/PATCH | `/api/v1/companies/{company_id}` | Membro / admin+ |
| GET/POST | `/api/v1/companies/{company_id}/members` | Membro / admin+ |
| PATCH/DELETE | `/api/v1/companies/{company_id}/members/{membership_id}` | Conforme §10.3 |

**Próxima etapa (3):** módulo financeiro — contas de caixa, categorias (com conjunto inicial por segmento), receitas e despesas, contas a pagar/receber com liquidação que gera o lançamento vinculado, e dívidas.

**Correção posterior (Etapa 3):** o 422 padrão do FastAPI devolvia o valor enviado (campo `input`), inclusive senhas. `core/errors.py` passou a responder só `loc`, `msg` e `type`, e há teste de regressão.

---

## 11. Etapa 3 — Módulo financeiro

**Status:** ✅ concluída — 268 testes passando contra PostgreSQL 16, `ruff` e `mypy --strict` sem erros. Teste manual de ponta a ponta com a API rodando (empresa → categorias sugeridas → contas → venda → depósito no banco → aluguel pago → empréstimo parcelado), com saldos conferidos à mão.

### 11.1 Por que esta etapa importa para as sugestões

A TIajuda vai sugerir decisões a partir dos dados **e dos parâmetros** de cada empresa. Sugestão boa exige dado confiável. Por isso esta etapa prioriza **a qualidade do dado na entrada**, mais do que a quantidade de telas:

| Decisão | O que evita | Para que serve depois |
|---|---|---|
| Categoria obrigatória em lançamento manual | Dados "sem categoria" que não entram em nenhuma análise | Indicadores por categoria (Etapa 4) |
| Banco exige categoria do mesmo tipo do lançamento (FK inclui `kind`) | Receita classificada como despesa corrompendo todos os indicadores, em silêncio | Confiabilidade de margens e resultados |
| `cost_behavior` (fixo/variável) nas categorias de despesa | — | Ponto de equilíbrio e "quanto preciso vender" (Etapa 4) |
| Transferência entre contas como operação própria (`transfer_id`) | Depósito do caixa no banco virar "despesa + receita" e inflar o faturamento | Faturamento real para previsões |
| Datas no futuro recusadas em lançamentos | Mistura de previsto com realizado | Regime de caixa coerente (§2) |
| Data anterior ao saldo inicial da conta recusada | Saldo histórico impossível de reconstruir | Séries temporais de saldo (Etapa 5) |
| "Hoje" calculado no fuso da empresa | Lançamento das 22h cair no dia seguinte (UTC) | Agregações diárias e mensais corretas |
| Categorias sugeridas por segmento | Cada empresa classificar de um jeito | Comparações e modelos que reaproveitam padrões entre empresas |

### 11.2 Regras de negócio

**Contas de caixa.** Saldo = saldo inicial + entradas − saídas, calculado na consulta (nunca armazenado). Pode ser negativo (cheque especial). Contas não são excluídas, são desativadas; uma conta desativada não recebe novos lançamentos.

**Categorias.** Dois níveis no máximo (categoria → subcategoria, do mesmo tipo). Categoria em uso não é excluída: é arquivada e deixa de aceitar novos lançamentos, mas o histórico mantém o significado. `POST /categories/defaults` é idempotente.

**Lançamentos.** Têm quatro origens (`manual`, `payable`, `receivable`, `transfer`). Só os manuais são editados diretamente. Os demais são desfeitos com `DELETE`, que estorna a liquidação (o título é reaberto) ou desfaz as duas pernas da transferência. Isso garante que o status dos títulos e o par da transferência nunca fiquem incoerentes.

**Contas a pagar/receber.** Um único código atende às duas (`TitleSpec`).

| Operação | Regra |
|---|---|
| Liquidar | Total ou parcial; gera o lançamento vinculado; não pode ultrapassar o que falta; bloqueio de linha (`FOR UPDATE`) contra liquidações simultâneas |
| Estornar | `DELETE` no lançamento de liquidação; status recalculado |
| Cancelar | Sem pagamentos: `cancelled`. Com pagamento parcial: o valor passa a ser o já pago e o título fica quitado (o restante foi perdoado ou renegociado) |
| Alterar valor | Nunca abaixo do já liquidado; status recalculado |
| Excluir | Só sem liquidações |
| Vencido | Derivado: em aberto e vencimento < hoje (fuso da empresa). Filtro `status=overdue` |

**Dívidas.** Com `schedule`, as parcelas viram contas a pagar mensais (dia ajustado ao fim do mês: 31/01 → 28/02). Saldo devedor = soma do que falta pagar nas parcelas, ou o saldo informado pelo usuário (com data), ou "desconhecido". O sistema não inventa saldo. O status alterna sozinho entre `active` e `settled` conforme as parcelas são pagas ou estornadas. `renegotiated` e `cancelled` são decisões do usuário.

### 11.3 Permissões

| Ação | viewer | member | admin | owner |
|---|:-:|:-:|:-:|:-:|
| Consultar tudo | ✓ | ✓ | ✓ | ✓ |
| Lançamentos, transferências, títulos, liquidações, dívidas, categorias | | ✓ | ✓ | ✓ |
| Contas de caixa (estrutura e saldo inicial) | | | ✓ | ✓ |

Contas de caixa ficam com admin+ porque alterar o saldo inicial muda todo o histórico de saldos.

### 11.4 Isolamento

- **Caminho:** `tests/test_company_isolation_api.py` descobre automaticamente as rotas `{company_id}` (agora 41). Toda rota financeira responde 404 a quem não participa da empresa.
- **Id alheio no caminho da própria empresa** (`/companies/B/transactions/<id de A>`): 404 em todos os recursos (`tests/test_financial_isolation_api.py`).
- **Id alheio no corpo** (conta, categoria ou categoria-mãe de A num lançamento, transferência ou título de B): 422 com a mesma mensagem de "não encontrado".
- **Banco:** as FKs compostas continuam como última barreira.
- **Verificado por mutação:** removendo o filtro `company_id` de `get_transaction`, a suíte falha.

### 11.5 Endpoints (prefixo `/api/v1/companies/{company_id}`)

| Recurso | Rotas |
|---|---|
| Contas de caixa | `GET/POST /cash-accounts` · `GET/PATCH /cash-accounts/{cash_account_id}` |
| Categorias | `GET/POST /categories` · `POST /categories/defaults` · `GET/PATCH/DELETE /categories/{category_id}` |
| Lançamentos | `GET/POST /transactions` (filtros: período, tipo, conta, categoria, `include_transfers`; paginado) · `GET/PATCH/DELETE /transactions/{transaction_id}` |
| Transferências | `POST /transfers` |
| A pagar / a receber | `GET/POST /payables` · `GET/PATCH/DELETE /payables/{title_id}` · `POST /payables/{title_id}/settle` · `POST /payables/{title_id}/cancel` — idem em `/receivables` |
| Dívidas | `GET/POST /debts` · `GET/PATCH/DELETE /debts/{debt_id}` |

Dinheiro trafega como texto com duas casas (`"1500.00"`), nunca como número de ponto flutuante.

### 11.6 Fora da Etapa 3, de propósito

- **Importação de extrato (OFX/CSV):** é o maior redutor de atrito para o uso real, mas depende de conciliação (evitar duplicar o que já foi lançado). Candidata forte logo após a Etapa 4, conforme o uso interno mostrar a necessidade.
- **Recorrências** (aluguel todo mês): resolvível hoje cadastrando os títulos. Automatizar exige um job agendado, que ainda não existe.
- **Anexos** (comprovantes): exige armazenamento de arquivos.

### 11.7 Proposta original da Etapa 4

Implementada na §12, com os ajustes descritos em §12.1. Texto original:

1. **Parâmetros da empresa** (tabela `company_financial_settings`): reserva mínima de caixa desejada (em dias de despesa ou valor), meta de margem, limite aceitável de comprometimento com dívidas, dia de fechamento do mês. São esses parâmetros que tornam a sugestão **pessoal**: o mesmo número é alerta para uma empresa e normal para outra.
2. **Indicadores** como funções puras sobre os dados desta etapa: saldo total, entradas/saídas por período e categoria, resultado de caixa (com a ressalva de que não é lucro contábil), margem de contribuição e ponto de equilíbrio (via `cost_behavior`), prazo médio de recebimento e pagamento, inadimplência, comprometimento com dívidas, dias de caixa. Cada indicador sai com fórmula, período, cobertura dos dados e limitações.
3. **Portão de qualidade de dados:** meses sem lançamentos, categorias "Outras" com peso excessivo, contas sem saldo inicial confiável. O sistema aponta o problema em vez de calcular sobre dado ruim.

---

## 12. Etapa 4 — Indicadores, qualidade dos dados e alertas

**Status:** ✅ concluída. Resultado das verificações:
- 338 testes passando contra PostgreSQL 16; `ruff` e `mypy --strict` sem erros.
- Os números dos testes foram conferidos à mão; a conta está escrita no próprio teste.
- Teste de mutação: foram quebradas de propósito 5 regras (filtro por empresa, exclusão de transferências, parcela como dívida, limite de 20% e portão de qualidade). A suíte falhou em todas.
- Teste de ponta a ponta com a API no ar: padaria fictícia com as categorias sugeridas, três meses de lançamentos, parâmetros e alertas. Números conferidos à mão.

### 12.1 O que mudou em relação à proposta (§11.7)

| Proposta | Decisão | Motivo |
|---|---|---|
| — | **Natureza do fluxo na categoria** (`activity`: `operating`, `investing`, `financing`, `owner`) | Lacuna da Etapa 3: não havia como lançar empréstimo recebido, aporte, retirada ou compra de equipamento sem cair em receita ou despesa operacional. Um empréstimo de R$ 10 mil em "Outras receitas" inflaria faturamento e margem e esconderia a dívida. A divisão segue a DFC (demonstração dos fluxos de caixa), com **sócios** à parte (ver abaixo) |
| Financiamento único (DFC) | `financing` (dívidas) separado de `owner` (aportes e retiradas) | Retirada do sócio não é dívida e não pode entrar no "comprometimento com dívidas". E "retirar mais do que o negócio gera" é um dos problemas mais comuns do microempreendedor, por isso virou um alerta próprio |
| Reserva mínima "em dias ou valor" | Só em **dias** de saídas | Dias acompanham o tamanho do negócio. A API devolve o equivalente em reais no alerta ("faltam R$ X") |
| Dia de fechamento do mês | **Removido** | Não há indicador que dependa dele hoje. Mudaria todas as agregações mensais sem ganho demonstrado |
| pandas/numpy | **Não usados** | Ver §6. Reavaliar na Etapa 5 |
| Tabelas `FinancialIndicator` e `RiskAlert` | **Calculados sob demanda** | Ver §12.6 |

### 12.2 Classificação dos lançamentos

| Lançamento | Entra como |
|---|---|
| Transferência entre contas (`transfer_id`) | Nada. Só move dinheiro de lugar |
| Liquidação de parcela de dívida (`payable.debt_id`) | `financing` (saída), **qualquer que seja a categoria** |
| Categoria `operating` | Receita ou despesa operacional. Despesa: fixa, variável ou "não classificada" |
| Categoria `investing` / `financing` / `owner` | Fora do resultado operacional |
| Liquidação de título sem categoria | Operacional, "não classificada" |

Fixo/variável só vale para despesa operacional (o banco garante com `ck_financial_categories_cost_behavior_operating_only`). Pró-labore é custo operacional fixo; retirada de lucro é `owner`.

### 12.3 Indicadores

Cada indicador sai com rótulo, unidade (`brl`, `ratio` ou `days`), fórmula, limitação, status (`ok`, `warning` ou `unavailable`), motivo quando não é calculado e os problemas de qualidade que o afetam. Os textos ficam em `analytics/catalog.py`.

- **Período:**
  - entradas e saídas operacionais (fixas, variáveis, não classificadas);
  - resultado e margem operacional de caixa, com a ressalva "não é lucro contábil";
  - margem de contribuição;
  - ponto de equilíbrio mensal, sem e com dívidas;
  - saldo de investimentos, dívidas e sócios;
  - variação do caixa;
  - comprometimento com dívidas;
  - atraso médio de recebimento e de pagamento (ponderado pelo valor);
  - inadimplência;
  - saldo no fim do período.
- **Hoje:**
  - saldo;
  - dias de caixa;
  - a receber e a pagar, em aberto e vencido;
  - saldo devedor conhecido.

**Período padrão:** os últimos 90 dias até hoje, no fuso da empresa. O período começa no máximo no primeiro saldo inicial cadastrado, porque antes dele não há registro (`analyzed_period`).

**Normalização mensal:** se o período cobre meses-calendário inteiros, o número de meses é exato. Caso contrário, usa a duração média do mês (30,4375 dias).

**Atraso em vez de "prazo médio de recebimento":** o prazo médio clássico parte da data da venda, mas `issued_on` é opcional. O vencimento é sempre preenchido. O atraso ponderado também é a informação que a Etapa 5 precisa para ajustar recebíveis agendados (§8.1).

### 12.4 Portão de qualidade dos dados

| Problema | Bloqueia (não calcula) | Ressalva (calcula com aviso) |
|---|---|---|
| Nenhuma conta de caixa | Todos os do período, saldo e dias de caixa | — |
| Período antes do início dos registros | Todos os do período | — |
| Menos de 30 dias de registros | Pontos de equilíbrio, dias de caixa | Margens, comprometimento |
| Mês (≥ 15 dias no período) sem lançamentos | — | Todos os de fluxo e dias de caixa |
| Mais de 20% das saídas sem fixo/variável | Margem de contribuição, pontos de equilíbrio | (até 20%: ressalva nos mesmos) |
| Conta de dinheiro físico ficou negativa em algum dia | — | Saldo, saldo final, dias de caixa |
| Último lançamento há mais de 15 dias | — | Saldo, dias de caixa |
| Dívida ativa sem parcelas nem saldo informado | — | Saldo devedor |

**Por que bloquear em vez de avisar.** Com 10 dias de registro, um aluguel pago nesse intervalo viraria três aluguéis por mês. Um ponto de equilíbrio calculado assim é errado, não apenas impreciso, e um número errado é pior que nenhum.

**Meses vazios só geram aviso.** Não há como saber se o mês não teve movimento ou se nada foi lançado. Bloquear travaria a empresa para sempre. A ressalva diz isso claramente.

### 12.5 Alertas

Os alertas são avaliados hoje, sobre os últimos 90 dias.

| Alerta | Severidade | Condição |
|---|---|---|
| `negative_cash_balance` | crítico | Saldo total < 0 |
| `cash_reserve_below_target` | aviso | Dias de caixa < `min_cash_reserve_days`. Mostra quanto falta em reais |
| `operating_loss` | aviso | Resultado operacional < 0 |
| `margin_below_target` | aviso | Margem < `target_operating_margin`. Não se repete se já há prejuízo |
| `debt_service_above_limit` | aviso | Comprometimento > `max_debt_service_ratio` |
| `withdrawals_exceed_result` | aviso | Retiradas dos sócios > resultado operacional |
| `overdue_payables` / `overdue_receivables` | aviso | Títulos vencidos em aberto |

Sem o parâmetro, a regra correspondente não roda. Ela aparece em `not_evaluated` e o parâmetro em `missing_parameters`, para a interface perguntar. O sistema não presume a meta de ninguém. Se o indicador necessário foi bloqueado pela qualidade dos dados, a regra também aparece em `not_evaluated`, com o motivo.

Cada alerta traz `evidence`: os números e o parâmetro usados. É o material que a Etapa 6 vai usar para explicar e sugerir, sem precisar recalcular.

### 12.6 Por que indicadores e alertas não são gravados

Lançamentos antigos podem ser corrigidos (editar, estornar). Indicadores gravados ficariam desatualizados e exigiriam um job para recalcular. Calcular na hora custa poucas consultas agregadas sobre índices `(company_id, occurred_on)`, e o volume de um pequeno negócio é baixo.

Quando a Etapa 6 gerar um diagnóstico, ela grava **a evidência daquele momento** junto com o diagnóstico. É isso que precisa de histórico.

### 12.7 Parâmetros e permissões

- `GET /analytics/parameters`: viewer+. Todos os campos começam nulos.
- `PUT /analytics/parameters`: admin+, porque muda os alertas de todos os participantes.
  - Os três campos são obrigatórios no corpo. `null` desliga o parâmetro.
  - Esquecer um campo nunca apaga um parâmetro sem querer.
  - Cada mudança gera um registro de auditoria. Um PUT que não muda nada não gera registro.
- Razões são frações com até 4 casas: `0.15` = 15%.

### 12.8 Endpoints (prefixo `/api/v1/companies/{company_id}/analytics`)

| Rota | Conteúdo |
|---|---|
| `GET /summary?start=&end=` | Indicadores do período, posição de hoje e qualidade dos dados |
| `GET /alerts` | Alertas de hoje, regras não avaliadas, parâmetros faltando |
| `GET /monthly?start=&end=` | Fluxo mês a mês com saldo no fim de cada mês (padrão: 12 meses). Base dos gráficos (Etapa 7) e das previsões (Etapa 5) |
| `GET /categories?start=&end=` | Total e participação de cada categoria, dentro do mesmo tipo e natureza |
| `GET/PUT /parameters` | Parâmetros da empresa |

**Isolamento:**
- A suíte automática agora cobre 47 rotas `{company_id}`.
- Um teste dedicado confirma que nenhuma agregação soma dados de outra empresa.
- A mutação que remove o filtro por empresa das consultas foi detectada pelos testes.

### 12.9 Proposta original da Etapa 5

Implementada na §13, com os ajustes descritos em §13.1. Texto original:

1. **Projeção determinística de 30 a 90 dias** (§8.1):
   - saldo de hoje;
   - mais as contas a receber agendadas, ajustadas pelo atraso médio de recebimento (§12.3);
   - menos as contas a pagar agendadas;
   - menos a média de gastos não agendados.
   Resposta à pergunta mais urgente do microempreendedor: "vai faltar dinheiro?". Com poucos dados históricos, é mais confiável que qualquer modelo estatístico.
2. **Baseline estatístico** para os fluxos não agendados, a partir de `/analytics/monthly`, com intervalo de confiança, e **backtesting** antes de exibir qualquer previsão. É aqui que `statsmodels` (e pandas) entram, se o backtesting justificar.
3. **Novo alerta:** "saldo projetado abaixo da reserva mínima em N dias", usando o parâmetro que já existe.

---

## 13. Etapa 5 — Projeção de caixa

**Status:** ✅ concluída. Resultado das verificações:
- 364 testes passando contra PostgreSQL 16; `ruff` e `mypy --strict` sem erros.
- Números dos testes conferidos à mão.
- Teste de mutação: 6 regras quebradas de propósito, todas detectadas. Duas delas, no início, passaram despercebidas e revelaram testes fracos, que foram reforçados:
  - liquidação de título contada como "dia a dia": o título do teste não tinha categoria, e lançamento sem categoria já ficava de fora por outro motivo;
  - margem de erro constante: o teste só olhava o último dia, onde as duas fórmulas coincidem.
- Teste de ponta a ponta com a API no ar: salão fictício com 6 meses de histórico, aluguel, parcela e recebível agendados. Números conferidos à mão.

### 13.1 Decisões

| Pergunta | Decisão | Motivo |
|---|---|---|
| Modelo estatístico? | **Não, ainda.** Projeção determinística + média do dia a dia | Para 30 a 90 dias, as contas já cadastradas são a melhor informação. Modelos com sazonalidade (Holt-Winters) precisam de pelo menos 2 anos de dados mensais |
| Como dar a incerteza? | **Erro medido no histórico da empresa (backtesting)** | Não supõe distribuição nenhuma. Para várias datas passadas, a média projeta os H dias seguintes e o resultado é comparado com o que aconteceu. Sem 3 comparações, sai sem margem e diz isso |
| Como a margem cresce no horizonte? | Linear: `erro médio × dia / H` | Simples de explicar ("no último dia, ± o erro médio"). Não é intervalo de confiança estatístico, e a documentação da API diz isso |
| O que é "dia a dia"? | Lançamentos **operacionais diretos**: sem título, sem transferência | O futuro das liquidações já está nas contas a pagar/receber. Contar os dois seria dupla contagem |
| O que fica de fora? | Retiradas e aportes, investimentos, empréstimos novos, dívidas sem parcelas | São decisões ou eventos, não ritmo. Quem decide retirar R$ 3 mil sabe disso; a média não sabe |
| Contas a receber vencidas | **Não entram** (aviso com valor e quantidade) | Conservador: o sistema não conta com dinheiro atrasado |
| Contas a pagar vencidas | Saem **amanhã** | Conservador: a obrigação continua |
| Atraso de recebimento | Média ponderada dos últimos 90 dias, arredondada; adiantamento vira 0 | Usa o comportamento real dos clientes da empresa (indicador da Etapa 4) |
| Horizontes | 30, 60 ou 90 dias | A média perde valor com a distância; acima de 90 dias seria só aparência de precisão |
| Gravar projeções? | **Não** | O backtesting já mede a precisão com o histórico. Gravar exigiria um job e só passa a valer a pena quando houver modelo a comparar |

### 13.2 Portão de qualidade da projeção

| Problema | Efeito |
|---|---|
| Sem conta de caixa | Projeção indisponível |
| Menos de 30 dias de registros | **Indisponível**: sem a média do dia a dia, o saldo projetado pareceria melhor do que é |
| Lançamentos atrasados (mais de 15 dias) | Ressalva |
| Categoria com lançamento direto recente e conta agendada no horizonte | Ressalva `possible_double_counting` |
| Contas a receber vencidas | Informação: ficaram de fora (valor e quantidade) |
| Sem histórico de recebimentos | Informação: recebíveis projetados no vencimento |
| Menos de 3 comparações no backtesting | Informação: sem margem de erro |

### 13.3 Alertas novos (em `GET /analytics/alerts`)

| Alerta | Severidade | Condição |
|---|---|---|
| `projected_negative_balance` | crítico em até 30 dias, aviso depois | O saldo projetado (90 dias) fica negativo. Não é emitido se o saldo de hoje já está negativo |
| `projected_below_reserve` | aviso | O saldo projetado cai abaixo da reserva mínima (parâmetro em dias × ritmo de saídas). Não é emitido se a reserva já está abaixo hoje nem se há alerta de saldo negativo |

### 13.4 Endpoint

`GET /api/v1/companies/{company_id}/analytics/projection?horizon_days=30|60|90` (viewer+). Devolve:
- o saldo de partida e a média diária de entradas e saídas;
- o atraso usado para os recebíveis e os totais agendados;
- o menor saldo e a data dele, o primeiro dia negativo e o primeiro dia abaixo da reserva;
- a precisão medida (`backtests`, `mean_absolute_error` e `mean_error`, o viés);
- os pontos diários (`balance`, `low`, `high`);
- as premissas em texto (`assumptions`) e a qualidade dos dados.

**Isolamento:** a suíte automática cobre 48 rotas `{company_id}`. O teste de agregação entre empresas também confere a projeção, e a mutação que remove o filtro por empresa dos títulos foi detectada.

### 13.5 Proposta original da Etapa 6

O que foi proposto ao fim da Etapa 5 (o que mudou está em §14.1):

1. **Diagnóstico por regras sobre a evidência que já existe:** indicadores, alertas e projeção, sempre com o `evidence` de cada alerta. Cada sugestão é **calculada**, não inventada. Exemplos:
   - "para recompor a reserva de 30 dias faltam R$ X: a meta de vendas sobe para R$ Y/mês, ou adie a conta Z de DD/MM";
   - "as retiradas superaram o resultado em R$ X; mantendo o ritmo, o saldo fica negativo em DD/MM".
2. **Gravação do diagnóstico** (`FinancialDiagnosis`, `Recommendation`): a evidência daquele momento fica gravada junto, para rastrear o que foi sugerido e com base em quê (§12.6).
3. **LLM só para redação**, atrás de um adaptador `LLMProvider` e com consentimento por empresa (risco 5). O modelo recebe apenas os agregados e a sugestão já calculada, nunca nomes de clientes ou fornecedores, e reescreve em linguagem simples. Se o LLM falhar, a sugestão em texto padrão continua disponível.

---

## 14. Etapa 6 — Diagnóstico e sugestões

**Status:** ✅ concluída. Resultado das verificações:
- 391 testes passando contra PostgreSQL 16; `ruff` e `mypy --strict` sem erros.
- Números dos testes conferidos à mão (cálculo de cada sugestão no próprio teste).
- Teste de mutação: 8 regras quebradas de propósito (prazo da reserva, ordem e filtro das contas a renegociar, fórmula da margem, prioridade, limite de retiradas, data-limite da falta de caixa, auditoria repetida), todas detectadas.
- Testes de API com `TestClient` e banco real. Desta vez a API não foi testada no ar (uvicorn): as rotas novas só combinam serviços já testados assim nas Etapas 4 e 5.

### 14.1 O que mudou em relação à proposta (§13.5)

| Proposta | Decisão | Motivo |
|---|---|---|
| Sugestões calculadas a partir da evidência | ✅ Feito | Cada alerta tem uma regra em `advisor/rules.py`; um teste garante que nenhum alerta fica sem regra |
| Gravar diagnóstico e sugestões com a evidência | ✅ Feito | `financial_diagnoses.snapshot` guarda indicadores, parâmetros, alertas, qualidade e projeção daquele momento |
| LLM para reescrever o texto | **Adiado** | Exige chave de API, custo por chamada e consentimento por empresa, e não muda o conteúdo: os números e as opções já vêm calculados. Os textos-padrão foram escritos em linguagem simples. Volta a ser avaliado com o retorno do piloto: se as pessoas não entenderem as sugestões, o LLM entra atrás do adaptador `LLMProvider` (risco 5) |

### 14.2 Como uma sugestão é montada

Cada sugestão tem: `message` (o que acontece e o tamanho do problema), `actions` (**opções**, cada uma com o valor calculado) e `figures` (os números usados, para conferência). O sistema mostra o tamanho de cada caminho; quem conhece o negócio escolhe.

| Alerta | Sugestão | Conta |
|---|---|---|
| `negative_cash_balance`, `projected_negative_balance` | Cobrir a falta de caixa | Falta = saldo negativo (hoje) ou pior saldo projetado. Opções: cobrar os vencidos; renegociar o prazo das maiores contas a pagar que vencem até o pior dia (fornecedores antes de parcelas de dívida, no máximo 3, até cobrir a falta); entradas extras até o primeiro dia negativo |
| `cash_reserve_below_target`, `projected_below_reserve` | Recompor a reserva | Falta ÷ 3 meses; ou vender (falta ÷ 3) ÷ margem de contribuição a mais por mês; ou reduzir as retiradas |
| `operating_loss` | Voltar a empatar | Déficit mensal ÷ margem de contribuição = vendas a mais por mês; ou cortar o déficit em despesas. Sem vendas ou com margem de contribuição negativa, não sugere "vender mais" |
| `margin_below_target` | Alcançar a margem desejada | Corte = (meta − margem) × entradas do mês. Volume = custos que não variam com a venda ÷ (margem de contribuição − meta), só se a margem de contribuição for maior que a meta |
| `debt_service_above_limit` | Aliviar as parcelas | Excesso = (peso das parcelas − limite) × entradas do mês; ou entradas necessárias = parcelas ÷ limite |
| `withdrawals_exceed_result` | Ajustar as retiradas | Limite = resultado médio mensal (zero se negativo) |
| `overdue_receivables`, `overdue_payables` | Cobrar / regularizar | Quantidade e valor; lembra de registrar o que já foi pago |

Prioridade: **alta** para alertas críticos (falta de dinheiro hoje ou em até 30 dias), **baixa** para contas a pagar vencidas (organização dos registros), **média** para o resto.

### 14.3 Gravação e decisão

- `GET /diagnoses/current` calcula as sugestões **sem gravar**: é o que a tela inicial vai mostrar.
- `POST /diagnoses` grava o diagnóstico (member+). Indicadores e alertas continuam sendo recalculados a cada consulta (§12.6); o diagnóstico é o registro do que foi sugerido e com base em quê.
- Cada sugestão gravada tem `status`: `open`, `accepted`, `dismissed`, `done`, e uma nota. O motivo de um descarte é o retorno mais útil do piloto: mostra qual regra não serve para qual tipo de negócio.
- A mudança de decisão é auditada; repetir a mesma decisão não gera registro.

### 14.4 Endpoints (prefixo `/api/v1/companies/{company_id}/diagnoses`)

| Método e rota | Papel | O que faz |
|---|---|---|
| `GET /current` | viewer+ | Sugestões de agora, sem gravar, com premissas e qualidade dos dados |
| `POST ""` | member+ | Grava o diagnóstico de agora |
| `GET ""?limit=` | viewer+ | Diagnósticos gravados (mais recentes primeiro), com totais por prioridade e em aberto |
| `GET /{diagnosis_id}` | viewer+ | Diagnóstico completo com a evidência |
| `PATCH /{diagnosis_id}/recommendations/{id}` | member+ | Registra a decisão sobre a sugestão |

**Isolamento:** as tabelas novas usam FK composta `(company_id, diagnosis_id)`; a suíte automática passou a cobrir 53 rotas `{company_id}`, e há teste específico de acesso cruzado entre empresas.

### 14.5 Próxima etapa (7): interface

O backend já responde às perguntas do MVP. Falta a tela, que é o que o piloto interno precisa para ser usado de verdade. Proposta:

- **Stack:** React + TypeScript + Vite, TanStack Query (cache e estados de carregamento das chamadas à API) e Recharts (gráficos). Sem biblioteca de componentes pesada: o painel tem poucas telas, e um design system próprio e pequeno mantém a identidade.
- **Telas, em ordem de valor:**
  1. Entrar e escolher a empresa;
  2. **Painel:** saldo de hoje, dias de caixa, gráfico da projeção de 90 dias com a margem de erro, alertas e sugestões (com aceitar, descartar e feito);
  3. Lançamentos: lista e novo lançamento (a categoria mostra a natureza: operacional, dívida, sócios, investimento — risco 11);
  4. Contas a pagar e a receber: lista, nova conta e "marcar como paga/recebida";
  5. Parâmetros da empresa (reserva, margem, limite de dívidas).
- **Fora da Etapa 7:** cadastro de dívidas com parcelas, importação de extrato, gestão de usuários pela tela (seguem pela API ou pela linha de comando).
- **Verificação:** testes de componente nas regras de tela e um teste de ponta a ponta (Playwright) do fluxo "entrar → lançar → ver o painel mudar".

---

## 15. Etapa 7 — Interface web

Entregue em `frontend/`. Segue a proposta de §14.5, com os ajustes abaixo.

### 15.1 Stack e por quê

| Escolha | Motivo |
|---|---|
| React 19 + TypeScript (estrito) + Vite | Proposta de §14.5. TypeScript fica na série 5 porque o gerador de tipos (openapi-typescript 7) exige `typescript ^5` |
| TanStack Query | Cache por empresa, estados de carregamento e erro, e invalidação depois de cada gravação (o painel se atualiza sozinho após um lançamento) |
| openapi-fetch + tipos gerados do OpenAPI | Rotas, parâmetros e respostas checados pelo compilador. Nenhum tipo da API é escrito à mão |
| Recharts | Um gráfico só (projeção), mas é metade do código da interface. Carrega só quando o painel abre (`lazy`): a primeira tela baixa ≈ 125 KB gzip e o gráfico mais ≈ 121 KB |
| CSS Modules + variáveis de tema | Design system pequeno e próprio (botões, campos, cartões, avisos, diálogo nativo `<dialog>`), sem biblioteca de componentes |
| react-router 7 | A 7.13 tinha vulnerabilidades apontadas pelo `npm audit`; a 7.18 corrige. A 8 existe, mas a migração não traz nada que o MVP use |

### 15.2 Sessão e segurança

- **Token de acesso só em memória**, nunca em `localStorage` (um script injetado o leria). Ao abrir a página, o app chama `/auth/refresh`; o cookie de renovação é `HttpOnly` + `SameSite=Strict`.
- **Mesma origem:** em desenvolvimento o Vite repassa `/api` para a API; em produção, interface e API devem ficar no mesmo domínio. Assim não há CORS nem cookie de terceiros.
- **Renovação única:** quando várias chamadas recebem 401 juntas, todas esperam **uma** renovação e repetem. Se a renovação falha, a sessão termina e a tela de login avisa "sua sessão terminou".
- As permissões são da API; a tela só esconde o que o papel não pode fazer (lançar, decidir sugestões, alterar parâmetros).

### 15.3 Decisões de tela

- **Painel em três blocos, nesta ordem:** onde estou (saldo e dias de caixa), para onde vou (projeção) e o que fazer (sugestões). É a pergunta que o dono do negócio faz.
- **Gráfico da projeção:** uma série (linha de 2 px), margem de erro como faixa clara, reserva mínima como linha tracejada rotulada, cursor com dica e alternativa em tabela para leitor de tela. A frase acima do gráfico já dá a resposta ("o menor saldo previsto é R$ X em DD/MM"); o gráfico é a evidência.
- **Situação nunca só por cor:** prioridade e estado usam ícone + texto ("Urgente", "Atenção", "Vencida").
- **Decisão sobre sugestão:** "Vou seguir", "Já fiz" e "Não se aplica" (este pede o motivo, que mostra quais regras precisam melhorar — risco 14). Na primeira decisão do dia, a tela grava o diagnóstico (`POST /diagnoses`) e depois a decisão. A sugestão é casada com a gravada por código **e números**; se os números mudaram desde a gravação, grava-se um diagnóstico novo, para que a decisão fique sempre ligada aos números que a pessoa viu.
- **Excluir lançamento** com confirmação que diz o efeito: excluir (manual), estornar e reabrir a conta (pagamento de conta agendada) ou desfazer as duas pernas (transferência), conforme a regra do backend (§11.2).
- **Celular:** a barra lateral vira barra superior rolável; nas tabelas, colunas secundárias passam para baixo da descrição e a data fica curta.
- **Acessibilidade:** rótulos visíveis em todos os campos, erros por campo ligados ao campo (`aria-describedby`), foco visível, diálogo nativo (prende o foco e fecha com Esc) e `prefers-reduced-motion` respeitado.

### 15.4 Ajustes no backend feitos nesta etapa

Com dados realistas na tela, alguns textos e um aviso se mostraram errados:

- `possible_double_counting` passou a **informativo**: a padaria de demonstração (vendas do dia + coffee breaks faturados na mesma categoria) recebia "projeção com ressalvas" sem nada de errado. O aviso continua no detalhe da projeção.
- Textos com singular e plural corretos ("1 conta vencida", "3 contas vencidas") e valores em R$ no aviso de contas a receber vencidas.
- Sugestão de retiradas: quando suspender as retiradas por 3 meses não cobre a reserva, o texto diz quanto cobre (%), em vez de sugerir um corte maior que as próprias retiradas.
- `python -m app.cli export-openapi` (contrato para a interface) e `seed-demo` (empresa fictícia para demonstração e para o teste de ponta a ponta; recusado em produção).

### 15.5 Verificação

- **Unidade (Vitest):** formatação e leitura de valores em reais; renovação de sessão (uma renovação para várias chamadas, fim de sessão, login sem nova tentativa); tradução dos erros da API; casamento de sugestão com a gravada. Cada teste foi conferido quebrando o código de propósito.
- **Ponta a ponta (Playwright), em desktop e celular, contra a API e o banco reais:** credenciais inválidas; entrar → registrar uma entrada → saldo do painel sobe exatamente o valor → excluir → saldo volta. Esse teste encontrou um defeito real: no celular, uma tabela larga alargava a página e escondia o botão "Novo lançamento".
- **CI:** três jobs — backend; frontend (tipos, testes, build); ponta a ponta (banco migrado, empresa de demonstração, senha e chave geradas a cada execução).

### 15.6 Fora da Etapa 7

Cadastro de dívidas com parcelas, importação de extrato, edição de lançamentos, gestão de usuários e de empresas pela tela, histórico de diagnósticos e modo escuro. Seguem pela API ou pela linha de comando até o piloto mostrar o que falta mais.

### 15.7 Próximo passo: piloto interno

A proposta é usar o sistema com 2 ou 3 negócios reais próximos à TIentrega por 4 a 6 semanas, antes de qualquer nova funcionalidade, e medir:

1. **Uso:** com que frequência o painel é aberto e os lançamentos são feitos (sem lançamento em dia, não há projeção).
2. **Acerto da projeção:** erro real × margem prevista (o backtesting já mede isso no histórico de cada empresa).
3. **Utilidade das sugestões:** proporção de "Vou seguir"/"Já fiz" × "Não se aplica", e os motivos de descarte.

Esses números decidem o que vem depois (importação de extrato, texto por LLM, novas regras) e se o produto tem caminho comercial.

---

## 16. Etapa 8 — Preparação do piloto

Objetivo: um dono de negócio real começa a usar o sistema sozinho, num endereço com HTTPS,
e a TIentrega consegue medir as três perguntas de §15.7. Nenhuma funcionalidade nova de
análise entrou: o piloto decide quais vêm depois. Roteiros: `docs/IMPLANTACAO.md` e
`docs/PILOTO.md`.

### 16.1 Primeiro acesso

Até a Etapa 7, empresa e contas só podiam ser criadas pela API ou pela demonstração. Um
usuário novo via uma tela vazia.

- **Sem empresa:** a tela inicial vira o cadastro da empresa (nome, segmento, porte; o fuso
  vem do navegador). As categorias padrão são criadas em seguida.
- **Contas e saldos** (nova tela): a API rejeita lançamentos anteriores à data do saldo
  inicial (§11), então a data do saldo decide o que a pessoa consegue lançar. A tela torna
  isso uma escolha explícita: **"Começar hoje"** (saldo de hoje) ou **"Lançar o passado"**
  (saldo de uma data anterior, por padrão o 1º dia do mês passado). Saldo negativo é aceito
  (conta no limite). Edição, desativação e reativação ficam para administradores.
- **Primeiros passos** no painel: contas → movimento → metas, cada passo com o motivo e o
  link. Um passo só conta como feito pelo dado real (há conta ativa; há lançamento e a
  qualidade dos dados não acusa falta de histórico; nenhuma meta faltando). Some quando os
  três estão feitos. O painel esconde a projeção enquanto não há lançamento, em vez de
  mostrar um gráfico vazio.
- **Sem metas, sem falso "tudo bem":** antes, uma empresa sem parâmetros via "nenhum alerta
  disparado". Agora as sugestões dizem que nada foi sugerido **e** o que ainda não foi
  avaliado ("Meta não definida: reserva mínima de caixa"), com o nome da tela, não o do
  campo.
- **Minha conta:** troca de senha. A API encerra todas as sessões; a tela leva ao login com
  o aviso "Senha alterada" e, depois de entrar, ao início (não de volta a Minha conta).

### 16.2 Linha de comando

| Comando | Para quê |
|---|---|
| `create-user` | Conta de um dono de negócio (não administrador). Ele mesmo cadastra a empresa e vira o dono |
| `reset-password` | Senha esquecida ou conta bloqueada: nova senha, desbloqueio, todas as sessões encerradas, registro na auditoria. Sem e-mail no piloto, é o caminho de recuperação |
| `pilot-report` | Por empresa e numa janela (padrão 28 dias): dias com acesso, dias com registros, último lançamento, erro médio da projeção em 30 dias (backtesting) e saldo, decisões sobre sugestões e os motivos de "não se aplica" com o título da sugestão. Texto ou `--csv` |

`pilot-report` só lê o banco e reaproveita o cálculo da projeção (§13). "Dias com acesso"
vem das renovações de sessão (`refresh_tokens`), que já existiam: medir uso não exigiu
tabela nova nem rastreamento no navegador.

### 16.3 Implantação

| Decisão | Motivo |
|---|---|
| Uma VPS com Docker Compose | 2 ou 3 negócios não justificam orquestrador nem serviço gerenciado. Tudo descrito em um arquivo, reproduzível em qualquer servidor com Docker |
| Caddy na frente | HTTPS automático (Let's Encrypt) e renovação sem cron; serve a interface e repassa `/api`, mantendo a mesma origem (§15.2) |
| Migração como serviço de uma execução | A API só sobe depois de `alembic upgrade head` terminar com sucesso; ninguém precisa lembrar de migrar |
| `requirements.lock` | Versões exatas na imagem; o `pyproject.toml` continua com faixas para desenvolvimento. Atualizar o lock é um passo deliberado |
| Backup com `pg_dump` diário, 14 dias | Simples e restaurável com um comando. Cópia fora do servidor fica a cargo da operação (documentada) |
| Cabeçalhos de segurança no Caddy | CSP sem scripts externos nem inline, HSTS, `frame-ancestors 'none'`, `nosniff`. A interface não carrega nada de terceiros, então a CSP restrita não quebrou nada (conferido no navegador) |

A API em produção roda como usuário sem privilégios, sem porta exposta, com 2 processos.
As travas da Etapa 2 continuam valendo: a API não sobe com a senha padrão do banco, chave
JWT de exemplo ou cookie sem `Secure`; `seed-demo` é recusado; `/docs` fica desligado.

### 16.4 Verificação

- **Backend:** testes da CLI (`create-user`, `reset-password` com sessões revogadas e
  desbloqueio, e-mail inexistente, senha fraca) e do relatório (janela, empresa sem dono,
  decisões, motivos, texto, CSV, argumentos inválidos). Os do relatório e do
  `reset-password` foram conferidos quebrando o código de propósito.
- **Interface:** regras dos Primeiros passos (inclusive a regressão "sem lançamento não
  conta como movimento registrado"), leitura de valor negativo e data padrão do saldo.
- **Ponta a ponta (`primeiro-acesso`):** usuário novo → empresa → conta com saldo → painel
  "1 de 3" → lançamento (saldo sobe exatamente o valor) → metas ("2 de 3") → troca de senha
  → aviso → entra com a senha nova. Roda na CI.
- **Pilha de produção montada localmente** (mesmas imagens e `compose.yml`, certificado
  local do Caddy no lugar do Let's Encrypt): HTTP redireciona para HTTPS; cabeçalhos
  presentes; cookie `Secure`, `HttpOnly`, `SameSite=Strict`; o teste `primeiro-acesso`
  passou contra ela; painel com projeção sem violações de CSP; `seed-demo` recusado;
  backup gerado, dados apagados e **restaurados** pelo comando documentado (318 de 318
  lançamentos de volta). O certificado real do Let's Encrypt só pode ser conferido no
  servidor, com o domínio apontado.

### 16.5 Riscos e limites conhecidos

- **Um servidor só.** Se ele cair, o sistema cai; o backup diário limita a perda a um dia,
  e só se houver cópia fora dele. Aceitável para o piloto, não para venda.
- **Sem e-mail:** recuperação de senha depende de um administrador com acesso ao servidor.
- **"Lançar o passado" pesa no primeiro dia.** Sem importação de extrato, digitar 2 meses
  pode desanimar. O piloto vai dizer se a importação é a próxima prioridade.
- **Métricas de uso são indiretas** (abertura do app, data de criação dos registros); o
  roteiro do piloto complementa com conversas.
- **Critérios de sucesso do piloto são hipóteses** (`docs/PILOTO.md` §4), a fixar antes de
  começar.

### 16.6 Próximo passo

Rodar o piloto (`docs/PILOTO.md`). O que vem depois sai dos números e dos motivos de
descarte, não deste documento.

# TIajuda — Implantação (piloto interno)

Roteiro para colocar o TIajuda no ar num servidor próprio, com HTTPS e backup diário.
Tudo está em `deploy/`: um `compose.yml` com cinco serviços e um `Caddyfile`.

| Serviço | O que faz |
|---|---|
| `web` | Caddy: HTTPS automático (Let's Encrypt), entrega a interface e repassa `/api` para a API |
| `api` | FastAPI com 2 processos (uvicorn), usuário sem privilégios, sem porta exposta |
| `migrate` | Aplica as migrações (`alembic upgrade head`) e termina; a API só sobe depois dele |
| `db` | PostgreSQL 16, sem porta exposta, dados no volume `pgdata` |
| `backup` | `pg_dump` diário em formato custom, guarda 14 dias (configurável) |

Interface e API ficam **no mesmo domínio**: o cookie de renovação (`HttpOnly`,
`Secure`, `SameSite=Strict`) funciona sem CORS. A documentação interativa da API
(`/docs`) fica desligada em produção.

## 1. Servidor

- Uma VPS Linux com Docker Engine e o plugin Compose (`docker compose version`).
- **2 GB de RAM** é uma folga confortável para o piloto (Postgres + 2 processos da API +
  Caddy); 1 GB tende a funcionar, mas sem margem para o build das imagens no próprio
  servidor. 20 GB de disco cobrem sistema, imagens e backups de um piloto.
- De preferência numa região no Brasil (latência e dados no país). A escolha do provedor
  e do plano é sua; compare preço, região e se há snapshot de disco.
- Um domínio ou subdomínio (ex.: `tiajuda.tientrega.com.br`).

### Firewall

Deixe abertas só as portas **22** (SSH), **80** e **443** (TCP) e **443/UDP** (HTTP/3).
O banco e a API não publicam portas; ficam só na rede interna do Compose.

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443
sudo ufw enable
```

> O Docker publica portas por fora do `ufw`. Por isso o `compose.yml` só publica as do
> `web`; não acrescente `ports:` ao `db` ou à `api`.

## 2. DNS

Crie um registro **A** do domínio apontando para o IP do servidor (e **AAAA**, se ele tiver
IPv6). Espere propagar (`dig +short tiajuda.seudominio.com.br`) **antes** da primeira
subida: o Caddy pede o certificado na hora e o Let's Encrypt limita tentativas falhas.

## 3. Primeira subida

```bash
git clone https://github.com/JoseAntonioRx7/ti-ajuda-sistema-preditivo.git
cd ti-ajuda-sistema-preditivo/deploy
cp .env.example .env
chmod 600 .env
```

Preencha o `.env`:

- `TIAJUDA_DOMAIN`: o domínio do passo 2.
- `POSTGRES_PASSWORD` e `TIAJUDA_JWT_SECRET_KEY`: um valor diferente para cada, gerado com
  `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.

O Compose se recusa a subir se algum desses três faltar. A API também se recusa a subir
em produção com a senha padrão do banco ou com a chave JWT de exemplo.

```bash
docker compose up -d --build
docker compose ps          # migrate: Exited (0); api: healthy; web, db, backup: running
```

Confira:

```bash
curl -fsS https://tiajuda.seudominio.com.br/api/v1/health/ready
```

### Primeiro administrador

```bash
docker compose exec api python -m app.cli create-admin --email voce@tientrega.com.br --name "Seu Nome"
```

A senha é pedida no terminal (mínimo de 10 caracteres).

## 4. Usuários do piloto

O cadastro aberto fica desligado (`TIAJUDA_ALLOW_PUBLIC_SIGNUP=false`). Para cada dono de
negócio:

```bash
docker compose exec api python -m app.cli create-user --email dono@negocio.com.br --name "Nome do Dono"
```

Use uma senha provisória e entregue-a por um canal diferente do e-mail com o endereço do
sistema. No primeiro acesso a pessoa cadastra a empresa (vira a dona dela) e deve trocar
a senha em **Minha conta**; a troca encerra as outras sessões.

**Senha esquecida ou conta bloqueada** (5 tentativas erradas bloqueiam por 15 minutos):

```bash
docker compose exec api python -m app.cli reset-password --email dono@negocio.com.br
```

Define uma senha provisória, desbloqueia a conta e encerra todas as sessões dela. Fica na
auditoria como troca de senha feita pela linha de comando.

## 5. Atualizar

```bash
cd ti-ajuda-sistema-preditivo
git pull
cd deploy
docker compose up -d --build
```

As migrações rodam sozinhas (serviço `migrate`) antes de a nova API subir; se uma falhar,
a nova API não sobe e o motivo está em `docker compose logs migrate`. Antes de uma
atualização com migração, faça um backup na hora (seção 6): é ele que permite voltar.

## 6. Backup e restauração

O serviço `backup` grava `tiajuda-AAAAMMDDTHHMMSSZ.dump` em `deploy/backups/` (ou em
`BACKUP_DIR`) uma vez por dia e apaga os com mais de `BACKUP_KEEP_DAYS` dias. O primeiro
sai assim que o serviço sobe.

**Backup na hora:**

```bash
docker compose restart backup && ls -lh backups/
```

**Cópia fora do servidor:** um backup que só existe no mesmo disco não protege contra
perda do servidor. Copie a pasta para outro lugar com regularidade, por exemplo do seu
computador:

```bash
rsync -av usuario@servidor:ti-ajuda-sistema-preditivo/deploy/backups/ ./tiajuda-backups/
```

Os dumps contêm os dados financeiros dos negócios: guarde a cópia com o mesmo cuidado
(disco criptografado, acesso restrito).

**Restaurar** (testado: o banco volta exatamente ao estado do dump):

```bash
docker compose stop api web
docker compose exec -T db pg_restore --clean --if-exists --no-owner -U tiajuda -d tiajuda < backups/tiajuda-AAAAMMDDTHHMMSSZ.dump
docker compose start api web
```

Faça um ensaio de restauração no começo do piloto, para não descobrir um problema no dia
em que precisar.

## 7. Operação

```bash
docker compose logs -f api          # erros da API
docker compose logs -f web          # acessos e certificado
docker compose ps                   # saúde dos serviços
```

Os logs giram sozinhos (10 MB × 5 arquivos por serviço). Todos os serviços reiniciam
sozinhos depois de uma queda ou de um reboot do servidor.

**Relatório do piloto** (uso, projeção e decisões por empresa; ver `docs/PILOTO.md`):

```bash
docker compose exec api python -m app.cli pilot-report --days 7
docker compose exec -T api python -m app.cli pilot-report --days 7 --csv > piloto-$(date +%F).csv
```

## 8. Dependências

A imagem da API instala versões exatas de `backend/requirements.lock`, para que dois
builds iguais deem o mesmo resultado. Atualizar é uma decisão deliberada, não um efeito
colateral do build:

```bash
cd backend
python3.12 -m venv /tmp/lock && /tmp/lock/bin/pip install .
/tmp/lock/bin/pip freeze --exclude tiajuda-backend > requirements.lock
```

Rode os testes e o teste de ponta a ponta antes de levar o novo lock ao servidor. A imagem
da interface usa o `package-lock.json` (`npm ci`).

## O que este roteiro não cobre (de propósito, para o piloto)

- **Monitoramento externo** (avisar quando o site cai): um verificador gratuito de
  disponibilidade apontado para `/api/v1/health/ready` já resolve no piloto.
- **Alta disponibilidade e réplicas:** um servidor só é aceitável para 2 ou 3 negócios
  com backup diário; deixa de ser se o produto for vendido.
- **E-mail** (recuperar senha sozinho): com poucos usuários, `reset-password` resolve.

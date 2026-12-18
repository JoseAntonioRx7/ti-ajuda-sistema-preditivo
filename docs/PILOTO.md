# TIajuda — Roteiro do piloto interno

O piloto responde a uma pergunta antes de qualquer funcionalidade nova: **o TIajuda ajuda
um pequeno negócio real a decidir melhor?** Ele se divide em três perguntas menores, que o
comando `pilot-report` mede por empresa.

| Pergunta | O que o relatório mostra | Por que importa |
|---|---|---|
| 1. As pessoas usam? | dias com acesso, dias com registros, último lançamento | Sem lançamentos em dia não há projeção nem sugestão confiável |
| 2. A projeção acerta? | erro médio em 30 dias, medido no histórico da própria empresa | Uma projeção que erra mais do que a folga do negócio não serve para decidir |
| 3. As sugestões servem? | "vou seguir", "já fiz", "não se aplica" e os motivos | É o produto. Descartes com motivo mostram qual regra está errada |

Instalação, contas e backup: `docs/IMPLANTACAO.md`.

## 1. Escolha dos negócios

**2 ou 3 negócios**, por **6 semanas** (4 de uso + 2 de folga para quem começar atrasado).
Mais do que isso a TIentrega não acompanha de perto; menos que 2 não separa "o sistema"
de "aquele dono".

Critérios:

- O dono (ou quem cuida do dinheiro) usa celular ou computador todo dia e topa lançar
  entradas e saídas **pelo menos 3 vezes por semana**.
- Movimento de caixa frequente (venda quase todo dia). Negócio com 2 recebimentos por mês
  leva muito tempo para ter histórico.
- Tem como recuperar **os últimos 2 a 3 meses** (extrato, caderno, planilha). Sem isso a
  projeção só fica disponível depois de semanas de uso.
- De preferência segmentos diferentes (ex.: comércio e serviço), para ver se as regras
  valem fora de um caso só.
- Relação de confiança com a TIentrega: o piloto vai mostrar números do negócio.

Combine por escrito (uma mensagem basta): é um teste gratuito e sem compromisso, os dados
são usados só para o piloto e para ajudar o próprio negócio, ninguém da TIentrega muda
lançamentos, e ao final a pessoa pode pedir a exclusão dos dados.

## 2. Primeiro acesso (30–60 min, junto com a pessoa)

1. **Antes:** crie o usuário (`create-user`, ver `docs/IMPLANTACAO.md` §4) com uma senha
   provisória.
2. **Entrar e cadastrar a empresa:** nome, segmento e porte. As categorias padrão são
   criadas junto.
3. **Contas e saldos:** cadastre cada lugar onde o dinheiro fica (caixa da loja, conta do
   banco, conta de pagamento da maquininha). Para cada uma, a tela pergunta "A partir de
   quando você vai lançar?":
   - **Começar hoje:** informa o saldo de hoje. Simples, mas a projeção só aparece depois
     de algumas semanas de lançamentos.
   - **Lançar o passado:** informa o saldo de uma data anterior (por padrão, o dia 1º do
     mês passado) e lança tudo desde então. Dá trabalho no primeiro dia, mas a projeção e
     as sugestões aparecem já na primeira semana.

   Recomendação: **lançar o passado** se houver extrato à mão; senão, começar hoje e
   aceitar a espera.
4. **Registrar o movimento:** lance junto com a pessoa alguns dias reais, para ela pegar o
   jeito. Observe quanto tempo cada lançamento leva e onde ela hesita: é o primeiro
   dado sobre o esforço de usar o sistema. Contas a pagar e a receber
   conhecidas entram em **Contas a pagar** e **Contas a receber**.
5. **Metas:** em Parâmetros, a reserva mínima (em dias de despesa), a margem desejada e o
   limite para parcelas de dívida. São do dono, não da TIentrega: ajude a pensar, não
   escolha no lugar da pessoa. Sem metas, o painel avisa quais pontos ainda não puderam
   ser avaliados ("Ver o que falta").
6. **Trocar a senha** em Minha conta.

O painel mostra "Primeiros passos" com o que falta até os três passos estarem completos.

## 3. Rotina semanal da TIentrega

Toda semana, no mesmo dia:

```bash
docker compose exec -T api python -m app.cli pilot-report --days 7 --csv > piloto-$(date +%F).csv
docker compose exec api python -m app.cli pilot-report --days 7
```

O CSV (uma linha por empresa, mesma ordem de colunas toda semana) vai para uma planilha
do piloto; o texto é para ler na hora.

- **Último lançamento há mais de 3 dias:** fale com a pessoa nesse dia. A pergunta é "o
  que atrapalhou?", não "por que não lançou?". A resposta é o dado mais valioso do piloto.
- **"Não se aplica" com motivo:** o relatório em texto mostra cada motivo ao lado do
  título da sugestão. Leia todos, agrupe por sugestão e anote: a regra errou, o número
  estava errado, ou a sugestão era certa mas inviável?
- **Erro da projeção subindo:** confira se houve lançamentos atrasados ou um gasto grande
  fora do padrão antes de concluir que o método piorou.

A cada 2 semanas, 15 minutos de conversa com cada dono: o que olhou no painel, alguma
decisão que tomou (ou deixou de tomar) por causa dele, o que procurou e não achou.

## 4. Como decidir no fim

Os números abaixo são **hipóteses de partida, não verdades**: não há dado de mercado que os
sustente para este produto. Ajuste-os **antes** de começar e não depois de ver os
resultados, senão o critério vira justificativa.

| Pergunta | Proposta de critério para "funcionou" |
|---|---|
| Uso | Pelo menos 2 dos negócios com registros em **3 ou mais dias por semana** em 4 das 6 semanas |
| Projeção | Erro médio em 30 dias **menor que a reserva mínima** que o próprio dono definiu (uma projeção que erra mais do que a folga não serve para avisar de aperto) |
| Sugestões | Mais da metade das decisões como "vou seguir" ou "já fiz", e **pelo menos um caso concreto** em que o dono diz ter decidido algo diferente por causa do sistema |

Leitura dos resultados:

- **Uso baixo:** o problema é lançar, não analisar. O próximo passo é reduzir o trabalho
  de entrada (importação de extrato, lançamento rápido pelo celular), não regras novas.
- **Uso bom, projeção ruim:** revisar o método para aquele tipo de negócio (sazonalidade,
  recebimentos irregulares) antes de mostrar a projeção a mais gente.
- **Uso bom, sugestões descartadas:** os motivos de descarte dizem quais regras corrigir.
- **Tudo bom:** há base para conversar sobre um caminho comercial, começando por quanto
  um negócio desses pagaria e quanto custa acompanhar cada um.

## 5. Limites do relatório

- "Dias com acesso" conta os dias em que alguma pessoa da empresa abriu o sistema (cada
  abertura renova a sessão). Não mede quanto tempo ficou nem o que olhou.
- "Dias com registros" usa a data em que o lançamento foi **feito**, não a data do fato:
  mede o hábito. Quem lança o passado no primeiro dia soma muitos registros num dia só.
- O erro da projeção é medido no **histórico da empresa** (o sistema projeta a partir de
  datas passadas e compara com o que aconteceu). Com poucas semanas de dados, o número
  ainda não existe ("erro ainda não medido") ou varia muito.
- O relatório não sabe se a decisão foi boa para o negócio: isso só aparece na conversa.

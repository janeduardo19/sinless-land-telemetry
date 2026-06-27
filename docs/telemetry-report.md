# Modelagem e Análise de Telemetria em um Jogo Indie

## Estudo de caso: *Sinless Land*, um deckbuilder roguelite de folclore brasileiro

**Autor:** Jan Eduardo
**Disciplina:** Banco de Dados
**Data:** 2026-05 (última atualização: 2026-06-01)
**Versão do esquema descrita:** `schema_version 6` (formato de fio `SL6:`)
**Versão do jogo:** v0.4 (em desenvolvimento — v0.1 publicada em itch.io)

---

## Resumo

Este relatório descreve a modelagem e implementação de um pipeline de telemetria de jogos aplicado a *Sinless Land*, um deckbuilder roguelite autoral, ambientado no folclore brasileiro, publicado em formato de demo no itch.io. O sistema captura, anonimamente e mediante consentimento explícito, métricas de gameplay de cada *run* (sessão completa de jogo) — incluindo escolhas morais (karma), composição final de deck, salas visitadas e cartas escolhidas vs. rejeitadas — e as persiste num banco de dados relacional PostgreSQL projetado para responder perguntas concretas de balanceamento de design. O relatório apresenta o esquema relacional, justifica as decisões de modelagem (normalização, chaves estrangeiras, índices, formato de transporte), discute o pipeline de coleta opt-in compatível com a LGPD, e demonstra o poder analítico do esquema via uma bateria de onze consultas SQL voltadas para análise de jogabilidade. O projeto está publicado, em produção, recebendo dados reais, e o repositório é aberto.

**Palavras-chave:** banco de dados, modelagem relacional, telemetria de jogos, jogos digitais, análise de dados, PostgreSQL.

---

## 1. Introdução

Jogos digitais — especialmente os do gênero *roguelite*, que se baseiam em corridas curtas (`runs`) com permadeath e geração procedural — produzem volumes enormes de dados de comportamento que podem informar decisões de design. *Slay the Spire*, um dos jogos mais influentes do gênero, expõe um arquivo JSON `runs/*.run.json` para cada partida concluída, descrevendo o caminho percorrido, deck final, escolhas em eventos, dano sofrido por andar, e outros campos. Esses dados alimentaram análises públicas (`spirelogs`, datasets em Kaggle) e foram fundamentais para a manutenção do balanceamento do jogo ao longo dos anos.

Em projetos indie, no entanto, o pipeline necessário para coletar e analisar esses dados raramente está disponível "de fábrica". Este trabalho consiste em projetar e implementar tal pipeline para *Sinless Land*, um jogo autoral em desenvolvimento, com três objetivos:

1. **Validar decisões de design empiricamente.** Em vez de tunar valores baseado em intuição, observar como jogadores reais se comportam — quais rotas escolhem, quais cartas rejeitam, onde morrem.
2. **Servir de estudo de caso para modelagem relacional.** Telemetria de jogos é um problema com cardinalidade variável (uma `run` pode conter 0–9 escolhas de carta, 0–N batalhas, 0–N visitas a cada tipo de sala), exigindo separação adequada entre tabela-pai e tabelas-filhas.
3. **Manter rigor de privacidade.** Mesmo sem informação pessoalmente identificável (PII), o consentimento explícito do jogador é um requisito — desde a coleta até o transporte.

O contexto adicional é que *Sinless Land* já está publicado como demo gratuita em `janeduardo19.itch.io/sinless-land`, com tráfego real, e o sistema descrito aqui está coletando dados de jogadores externos no momento da escrita.

---

## 2. Contexto e motivação

### 2.1 O jogo

*Sinless Land* é um deckbuilder roguelite com mapa ramificado de **11 andares** (bumpado de 9 em v0.4 pra acomodar elite rooms + rotação de bosses), inspirado em *Slay the Spire* mas com identidade própria construída sobre três pilares originais:

- **Folclore brasileiro como ambientação.** Os inimigos do capítulo 1 são Saci, Cururupeba e Ipupiara como regulares; a partir de v0.4, **um pool de quatro bosses** é sorteado por run: Cururupeba Anciã (boss original), Curupira (misdirection com intent falso), Boitatá (DoT via Burning) e Iara (charme + life steal). Os planejados para capítulos 2 e 3 incluem ainda o Boto, Anhangá, Saci adulto e outros. A escolha do boss é persistida em `save.json` (campo `boss_species`) então um reload mid-run mantém o mesmo encontro final.
- **Sistema moral dual (karma + emoção).** Cada inimigo pode ser **morto** (ataque agressivo), **morto por parry** (autodefesa) ou **pacificado** (drenando sua emoção até zero sem zerar HP). O karma resultante influencia, em runs seguintes, a raridade das cartas oferecidas no reward, o drop de moeda e a intensidade emocional inicial dos próximos inimigos da mesma espécie. Em v0.4 entram também **status effects ativos durante a luta** — Vulnerable (Curupira amplifica próximo dano), Burning (Boitatá causa DoT) e Charmed (Iara reduz mana do player).
- **Sinergia como vetor de profundidade.** A filosofia de design é que cartas e mecânicas individuais sejam "razoáveis" sozinhas mas **dominantes em combinação**. Há três sub-rotas de cartas (Volume / Converter / Preservar) e três camadas de defesa (Bloqueio / Parry / Esquiva), todas pensadas para se reforçarem em pares específicos.

A partir de v0.4 o mapa ganhou um novo tipo de sala — **Elite** (`Room.Type.ELITE`) — que aparece a partir do andar 5 e dispara um encontro de Monster com bonus de +3 de emoção em todos os inimigos do encontro. Visualmente é distinguida no mapa por um ícone de espada em chamas. O `room_type` lookup table do banco recebe a nova entrada.

### 2.2 Pergunta de pesquisa

> *É possível, com modelagem relacional bem projetada e um pipeline opt-in de coleta de telemetria, capturar dados suficientes para responder empiricamente perguntas de balanceamento em um jogo indie em desenvolvimento — sem comprometer a privacidade do jogador?*

As perguntas de balanceamento que motivam este trabalho são, especificamente:

1. Em qual rota moral (pacifista / agressivo / autodefesa / mista) os jogadores estão terminando suas runs?
2. Quais cartas são mais escolhidas vs. mais rejeitadas no reward de batalha?
3. Em que andar do mapa ocorre maior mortalidade?
4. A economia de cruzeiros (moeda) está calibrada — sobra dinheiro ao final, ou falta?
5. As três espécies de inimigo recebem tratamento moral equilibrado dos jogadores, ou alguma é desproporcionalmente atacada/pacificada?
6. Qual é a duração típica de uma run?
7. Qual é a composição de deck dos jogadores vencedores?

Cada pergunta tem implicações diretas em decisões de design ainda em aberto.

---

## 3. Trabalhos relacionados

**Slay the Spire** (MegaCrit, 2017) expõe runs como JSON estruturado no diretório `~/.config/Slay the Spire/runs`. Um campo `victory: boolean`, um caminho percorrido `path_per_floor` (string compacta tipo `"MM?TRMM$BB"`), o deck final `master_deck`, e um array `card_choices` com `{floor, picked, not_picked}` por reward. A genialidade do design é manter o JSON minimal mas suficiente para reconstruir a run completa para análise posterior.

**Hades** (Supergiant, 2020) usa telemetria interna fechada mas a equipe descreveu publicamente (GDC 2020) como métricas de "tempo até a morte por bioma" e "duração de tentativas até clear" guiaram ajustes de dificuldade.

**Game Analytics Maturity Model** (Drachen, 2013) propõe níveis: (1) métricas brutas, (2) métricas agregadas, (3) inferência de comportamento, (4) recomendações automáticas. Este projeto opera no nível 2 com vista ao 3.

A diferença chave em relação a essas referências é que este trabalho é **explicitamente acadêmico** sobre a modelagem relacional do esquema: enquanto Slay the Spire opera apenas com JSON, *Sinless Land* propõe e implementa uma decomposição em tabelas relacionais com FKs, índices, e consultas SQL — material apropriado para discussão em disciplina de banco de dados.

---

## 4. Arquitetura de coleta

O pipeline completo, da geração do dado ao banco:

```
[Jogo Godot] → RunTracker (autoload) → JSON em memória
       ↓ (clique do jogador no botão "Enviar feedback")
   snapshot_compact() → JSON → gzip → base64 → "SL1:<payload>"
       ↓ OS.shell_open(URL pré-preenchida)
[Google Form] (com payload preenchido no campo via URL)
       ↓ submit
[Google Sheets] (1 linha por submissão)
       ↓ download CSV semanal
[tools/ingest_runs.py] → decode + insert
       ↓
[PostgreSQL: sinless_land]
       ↓ tools/queries.sql
[Análise de balanceamento]
```

### 4.1 Geração do dado (lado do jogo)

Implementado como autoload `RunTracker.gd` em GDScript. Acumula em memória:

- `run_id` (UUID-ish hex, 16 bytes aleatórios via `Crypto.new()`)
- `schema_version` (inteiro, atualmente `6`)
- Timestamps Unix de início e fim
- `outcome`: `"in_progress"` → `"boss_win"` | `"died"` | `"abandoned"`
- `locale`, `max_floor_reached`, contadores por tipo de sala visitada
- Snapshot completo do autoload `Karma` (contadores globais + por espécie)
- Lista de aquisições de carta (com `picked`, `skipped`, `cost`, `source`)
- Lista de remoções de carta
- Deck final e cruzeiros finais

O método `snapshot_compact(character)` serializa essa estrutura como JSON, comprime via gzip, e codifica em base64 com prefixo `"SL1:"` para versionamento do formato de fio:

```gdscript
func snapshot_compact(character: CharacterStats) -> String:
    var json: String = JSON.stringify(snapshot(character))
    var raw: PackedByteArray = json.to_utf8_buffer()
    var gz: PackedByteArray = raw.compress(FileAccess.COMPRESSION_GZIP)
    return "SL1:" + Marshalls.raw_to_base64(gz)
```

A compressão tipicamente reduz o payload de ~3.000 caracteres para ~1.100 — uma economia de **~63%**, importante para o transporte via URL (Google Forms aceita ~7.000 caracteres em pré-fill).

### 4.2 Transporte (lado do jogador)

A escolha de transporte foi guiada por restrições reais encontradas no desenvolvimento:

| Tentativa | Problema |
|---|---|
| `DisplayServer.clipboard_set()` (auto-copy) | iframe do itch.io não inclui `allow="clipboard-write"`; falha silenciosa em browser |
| Textbox com seleção manual | No macOS dentro de iframe, foco é perdido entre browser e tab, Cmd+C não captura |
| `OS.shell_open(URL_pre_preenchida)` | **Funciona em todas as combinações** |

A solução final usa a API de **pre-fill URL do Google Forms**, que aceita `?entry.NNN=VALOR` para cada campo. O botão "Enviar feedback" no jogo:

```gdscript
var url := "%s?usp=pp_url&entry.%s=%s" % [FORM_URL_BASE, FORM_ENTRY_ID, payload.uri_encode()]
OS.shell_open(url)
```

Como o método é invocado a partir de um `Button.pressed` (gesto de usuário), o browser permite a abertura de nova aba mesmo com bloqueador de pop-ups ativo. **Esta foi a decisão técnica mais importante do projeto**: removeu a dependência de qualquer API de clipboard, eliminou três pontos de falha conhecidos, e tornou a UX uniforme em Mac, Windows, Linux, web e mobile.

### 4.3 Ingestão (lado do desenvolvedor)

Script Python `tools/ingest_runs.py` lê um arquivo (CSV exportado do Google Sheets, ou TXT cru), extrai todos os payloads `SL1:` via regex, decodifica cada um, e insere nas tabelas. Suporta dois drivers via *connection string*:

```bash
# PostgreSQL (recomendado)
python tools/ingest_runs.py runs.csv postgresql:///sinless_land

# SQLite (fallback zero-instalação)
python tools/ingest_runs.py runs.csv runs.db
```

A ingestão é **idempotente**: o `run_id` é chave primária da tabela `run`, então re-rodar o script sobre o mesmo CSV pula linhas duplicadas (gerando um relatório `new: N, duplicates: M, failed: K` ao final).

---

## 5. Modelagem do banco de dados

### 5.1 Diagrama Entidade-Relacionamento

```mermaid
erDiagram
    RUN ||--|| KARMA_SUMMARY        : "1:1 agrega karma"
    RUN ||--o{ KARMA_PER_SPECIES    : "1:N por espécie"
    RUN ||--o{ ROOM_VISIT           : "1:N por tipo de sala"
    RUN ||--o{ CARD_ACQUISITION     : "1:N por escolha"
    RUN ||--o{ CARD_REMOVAL         : "1:N por remoção"
    RUN ||--o{ DECK_FINAL           : "1:N por carta única"
    RUN ||--o{ BATTLE               : "1:N por fight"
    RUN ||--o{ CARD_PLAY_COUNT      : "1:N por carta única"
    RUN ||--|| RUN_DEFENSE_STATS    : "1:1 agrega defesa"
    CARD_ACQUISITION ||--o{ CARD_ACQUISITION_SKIPPED : "1:N alternativas rejeitadas"
    BATTLE           ||--o{ BATTLE_ENEMY              : "1:N por inimigo no encontro"
    ROOM_VISIT       }o--|| ROOM_TYPE : "lookup"
    KARMA_PER_SPECIES }o--|| SPECIES  : "lookup"
    BATTLE_ENEMY     }o--|| SPECIES  : "lookup"
```

### 5.2 Tabelas

A normalização segue a 3FN com decomposições conservadoras. As tabelas-pai e filhas são:

**Tabela-pai (`run`)** — uma linha por sessão de jogo:

```sql
CREATE TABLE run (
    run_id            TEXT PRIMARY KEY,
    schema_version    SMALLINT NOT NULL,
    locale            TEXT NOT NULL,
    started_at        TIMESTAMPTZ NOT NULL,
    ended_at          TIMESTAMPTZ NOT NULL,
    duration_sec      INTEGER NOT NULL CHECK (duration_sec >= 0),
    outcome           TEXT NOT NULL CHECK (outcome IN
                          ('boss_win', 'died', 'abandoned', 'in_progress')),
    max_floor_reached SMALLINT NOT NULL CHECK (max_floor_reached >= 0),
    gold_final        INTEGER,
    ingested_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Tabelas-filhas** (deletadas em cascata se a `run` for removida):

- `karma_summary` — 1:1, contadores agregados (`pacifist`, `aggression`, `self_defense`, `total_score`)
- `karma_per_species` — 1:N, contadores por espécie (chave composta `run_id + species_id`)
- `room_visit` — 1:N, contagem por tipo de sala (chave composta `run_id + room_type_id`)
- `card_acquisition` — 1:N, com chave artificial `acquisition_id BIGSERIAL` para acomodar `card_acquisition_skipped` (1:N relativo a essa)
- `card_removal` — 1:N, com chave artificial
- `deck_final` — 1:N, contagem por carta única (chave composta `run_id + card_id`)

**Tabelas de lookup** (semente populada no schema):

- `room_type (room_type_id PK, name)` — IDs 0–7 espelhando o enum `Room.Type` do código Godot (`NOT_ASSIGNED, MONSTER, TREASURE, CAMPFIRE, SHOP, BOSS, EVENT, ELITE`). A ordem do enum é **append-only** porque os ints são persistidos em `save.json` no campo `rooms_sequence`: inserir uma entrada no meio do enum deslocaria valores antigos e quebraria saves históricos.
- `species (species_id PK, display_name, tribe)` — IDs originais `saci`, `cururupeba`, `cururupeba_ancia`, `ipupiara` mais os de v0.4: `curupira`, `boitata`, `iara`. O campo `tribe` agrupa boss e regulares da mesma espécie (ex.: `cururupeba_ancia` → `tribe = cururupeba`).

### 5.3 Decisões de modelagem justificadas

**(a) `run_id` como `TEXT` e não `UUID`.**
O game Godot gera 16 bytes aleatórios como string hex no formato 8-4-4-4-12 (UUID-like), mas sem setar os bits de variante exigidos pelo RFC 4122. PostgreSQL é estrito quanto a esse formato no tipo `UUID`. Usar `TEXT` mantém a ingestão robusta a drift de formato gerador no lado do jogo (que pode evoluir independentemente do schema), com custo desprezível (~20% mais espaço por chave, mas o campo é PK indexada e isso não muda performance significativamente).

**(b) Tabela `card_acquisition` com `BIGSERIAL` em vez de chave composta natural.**
Uma escolha de carta poderia ser identificada por `(run_id, floor, source)`. Porém, **a mesma run pode ter múltiplas escolhas no mesmo andar e na mesma fonte** (ex: jogador volta ao shop e compra duas cartas; ou um campfire visitado uma vez e um shop visitado depois — embora não no mapa atual, planejado para o futuro). A chave artificial `acquisition_id` evita acoplamento à regra de game design "uma escolha por andar/fonte", que pode mudar.

Também simplifica a tabela `card_acquisition_skipped`, que precisa de FK apontando para a linha pai — uma FK para um inteiro é mais econômica que uma FK composta.

**(c) `deck_final` como `(run_id, card_id, count)` em vez de uma linha por instância.**
Um deck típico tem 10–15 cartas com muitas duplicatas (ex: 5× Barreira no deck inicial). Armazenar instâncias individuais geraria 5 linhas idênticas exceto pelo `acquisition_id`, sem informação adicional. A modelagem agregada por contagem reduz volume em ~3× e simplifica consultas do tipo "qual carta aparece em mais runs vencedoras" (basta `COUNT DISTINCT run_id`).

**(d) Tabelas de lookup populadas via `INSERT ... ON CONFLICT DO NOTHING`.**
O schema é declarativo e re-aplicar `psql -f schema.sql` é idempotente. Isso facilita evolução do projeto: adicionar uma nova espécie de inimigo no jogo só requer adicionar uma linha ao seed do `species` (e o ingester auto-registra IDs desconhecidos como fallback defensivo).

**(e) Índices pré-criados em colunas de filtro frequente.**

| Índice | Por quê |
|---|---|
| `idx_run_outcome` | Quase toda análise filtra por outcome (win-rate, deaths) |
| `idx_run_ingested` | Tendência temporal de submissões |
| `idx_run_locale` | Comparação EN-GB vs PT-BR |
| `idx_acq_picked` | "Qual carta é mais escolhida" |
| `idx_acq_source` | Separar reward vs shop vs treasure |
| `idx_rem_card` | "Qual carta é mais cortada do deck" |
| `idx_deck_card` | "Qual carta aparece em mais decks finais" |

### 5.4 Decisões deliberadamente *não* feitas

- **Não usar JSONB para o payload bruto.** PostgreSQL suporta JSONB com indexação GIN, e seria tentador armazenar a estrutura completa como um único campo `payload JSONB`. Rejeitado porque (i) consultas analíticas SQL ficam mais legíveis sobre colunas explícitas, (ii) o público-alvo é estudo acadêmico de banco relacional, e (iii) JSONB transparente acopla análise a parser de JSON, perdendo as garantias de integridade que FKs e CHECKs oferecem.

- **Não armazenar timestamp de cada ação individual.** Seria possível registrar quando o jogador entrou em cada sala, quando jogou cada carta, etc. — telemetria em "stream" granular. Rejeitado para v0.1 porque: (a) explode volume de dados, (b) levanta novas preocupações de privacidade (timing pode reidentificar jogadores em conjuntos pequenos), (c) responde perguntas mais detalhadas do que as 7 listadas na seção 2.2. Pode ser adicionado em uma `schema_version: 2` futura sem quebrar o pipeline atual.

---

## 6. Análise: consultas e métricas

O arquivo `tools/queries.sql` contém onze consultas auto-documentadas. Quatro delas, com análise crítica:

### 6.1 Distribuição de outcomes

```sql
SELECT outcome, COUNT(*) AS runs,
       ROUND(AVG(duration_sec)) AS avg_dur_sec,
       ROUND(AVG(max_floor_reached), 1) AS avg_floor
FROM run GROUP BY outcome ORDER BY runs DESC;
```

Responde: *"De cada N runs submetidas, qual fração termina em vitória, morte, ou abandono? Quanto tempo dura cada tipo?"*

Implicação de design: se `died` dominar massivamente, o jogo está difícil demais; se `boss_win` for >50%, fácil demais. A duração média separa "morreu rápido" (frustração) de "morreu tarde" (encontro difícil, possivelmente problema de balanceamento de carta).

### 6.2 Win-rate por rota dominante

```sql
SELECT
    CASE
        WHEN k.pacifist > k.aggression AND k.pacifist > k.self_defense THEN 'pacifist'
        WHEN k.aggression > k.pacifist AND k.aggression > k.self_defense THEN 'aggressive'
        WHEN k.self_defense > k.pacifist AND k.self_defense > k.aggression THEN 'self_defense'
        ELSE 'mixed'
    END AS route,
    COUNT(*) FILTER (WHERE r.outcome = 'boss_win') AS wins,
    COUNT(*) FILTER (WHERE r.outcome = 'died')     AS deaths,
    ROUND(100.0 * COUNT(*) FILTER (WHERE r.outcome = 'boss_win')
          / NULLIF(COUNT(*), 0), 1)                AS win_pct
FROM karma_summary k JOIN run r USING (run_id)
GROUP BY route ORDER BY total DESC;
```

Responde: *"A rota pacifista é jogável? Que rota tem maior win-rate?"*

Esta é a consulta-chave do projeto. O design intencional é que **as três rotas sejam viáveis** — agressiva mais fácil, pacifista mais desafiadora mas com recompensas raras, autodefesa híbrida. Win-rates muito diferentes entre rotas indicam desequilíbrio.

### 6.3 Taxa de escolha por carta

```sql
WITH picks AS (
    SELECT picked AS card_id, COUNT(*) AS times_picked
    FROM card_acquisition WHERE picked IS NOT NULL GROUP BY picked
),
skips AS (
    SELECT card_id, COUNT(*) AS times_skipped
    FROM card_acquisition_skipped GROUP BY card_id
)
SELECT
    COALESCE(p.card_id, s.card_id)          AS card_id,
    COALESCE(p.times_picked, 0)             AS picked,
    COALESCE(s.times_skipped, 0)            AS skipped,
    ROUND(100.0 * COALESCE(p.times_picked, 0) /
          NULLIF(COALESCE(p.times_picked, 0) + COALESCE(s.times_skipped, 0), 0), 1)
                                            AS pick_rate_pct
FROM picks p FULL OUTER JOIN skips s USING (card_id)
ORDER BY (picked + skipped) DESC;
```

Responde: *"Quais cartas são oferecidas com mais frequência? Quando oferecidas, quantos % das vezes são escolhidas?"*

Cartas com pick_rate <30% são candidatas a redesign: ou aumentar valor numérico, ou retirar do pool. Cartas com pick_rate >80% podem estar overtuned. Esta análise informa diretamente a próxima rodada de balanceamento.

### 6.4 Composição do deck vencedor

```sql
SELECT df.card_id,
       COUNT(DISTINCT df.run_id)        AS runs_with_card,
       SUM(df.count)                    AS total_copies,
       ROUND(AVG(df.count)::numeric, 2) AS avg_copies_per_run
FROM deck_final df JOIN run r ON r.run_id = df.run_id
WHERE r.outcome = 'boss_win'
GROUP BY df.card_id ORDER BY total_copies DESC;
```

Responde: *"Como é o deck de quem vence o jogo? Há uma carta-staple presente em quase todo deck vencedor?"*

Permite identificar **sinergia dominante**: se cartas X e Y aparecem juntas em 80% dos decks vencedores, há uma sinergia que talvez devesse ser temperada (ou aceita como assinatura da rota).

### 6.5 Outras sete consultas

O arquivo `tools/queries.sql` inclui também: rota dominante agregada, andares de morte mais comuns, karma médio por espécie, mix de salas visitadas, remoções mais frequentes, velocidade de submissões por dia, e split de locale (PT-BR vs EN-GB).

---

## 7. Considerações de privacidade (LGPD)

A coleta foi desenhada para conformidade com a Lei Geral de Proteção de Dados (LGPD, Lei nº 13.709/2018) desde o primeiro commit. Princípios aplicados:

| Princípio LGPD (Art. 6º) | Implementação técnica |
|---|---|
| Finalidade | Coletado apenas com objetivo declarado de balanceamento de design |
| Adequação | Apenas dados de gameplay; nenhum dado pessoal |
| Necessidade | Mínimo conjunto de campos necessário para as 7 perguntas de pesquisa |
| Livre acesso | Player vê o payload antes de enviar (transparência radical) |
| Qualidade dos dados | `schema_version` permite migração quando o formato muda |
| Transparência | Tooltip do botão e descrição da página itch.io explicam o que é enviado |
| Segurança | HTTPS no transporte; banco local; sem PII para vazar |
| Não discriminação | Nenhum dado demográfico coletado |

**Dados que *NÃO* são coletados, deliberadamente:**

- Nome, e-mail, qualquer identificador de conta
- Endereço IP, geolocalização, fuso horário (apenas locale do jogo)
- ID de hardware, sistema operacional, modelo de browser
- Cookies, fingerprint de dispositivo
- Horário em formato que permita correlacionar runs (apenas Unix timestamp de início e fim, usado para calcular `duration_sec`)

**Consentimento.** O envio é estritamente opt-in via clique manual em "Enviar feedback". Não há submissão automática nem em background. O `run_id` é gerado localmente a partir de bytes criptograficamente aleatórios e não tem correspondência com nenhum identificador persistente.

**Dispensa de CEP/Plataforma Brasil.** Como o pipeline coleta exclusivamente dados de comportamento de software (não de pessoas como sujeitos de pesquisa em sentido clínico), e como não há vinculação com identidade, este projeto encaixa em "dados públicos / anonimizados" — dispensando submissão a Comitê de Ética em Pesquisa segundo a Resolução CNS 510/2016. Recomendado, ainda assim, verificar com a coordenação acadêmica da instituição.

---

## 8. Evolução de versão e trabalhos futuros

### 8.1 Schema versionado: v1 → v2 → v3 → v4 → v5 → v6 (implementado)

O esquema atualmente em produção corresponde ao **`schema_version 6`** (prefixo de fio `SL6:`). Cada versão é um superset estrito da anterior — campos novos simplesmente não existem nos payloads antigos, então o banco aceita runs de qualquer combinação de versões. As capturas por versão:

| Versão | Prefixo | O que captura |
|---|---|---|
| 1 | `SL1:` | Agregados de run (karma totais, deck final, salas visitadas, escolhas de carta) |
| 2 | `SL2:` | + Per-batalha (`battle`, `battle_enemy`): floor, turns, damage, outcome, fate por inimigo |
| 3 | `SL3:` | + Per-carta (`card_play_count`): drawn vs played counters por card id |
| 4 | `SL4:` | + Defesa ativa (`run_defense_stats`): triggers e successes de parry/dodge, block total ganho |
| 5 | `SL5:` | + Eventos decompostos (`event_choice`) + pontos de meta-progressão (`run_points`, `run_points_by_source`, `run_points_unlocked`) |
| 6 | `SL6:` | + `damage_dealt` por inimigo em `battle_enemy` (dano que o inimigo causou ao jogador) + descansos de fogueira (`campfire_rest`) |

Adicionado em **v2**:
| Tabela | Captura |
|---|---|
| `battle (battle_id, run_id, floor, encounter_type, duration_turns, damage_taken, clean, outcome)` | Uma linha por batalha (regular ou boss) |
| `battle_enemy (battle_id, species_id, slot_index, fate, damage_taken)` | Uma linha por inimigo no encontro |

Adicionado em **v3**:
| Tabela | Captura |
|---|---|
| `card_play_count (run_id, card_id, drawn, played)` | Quantas vezes cada carta foi DRAWN para a mão e PLAYED em campo durante a run |

Adicionado em **v4**:
| Tabela | Captura |
|---|---|
| `run_defense_stats (run_id, dodges_triggered, dodges_successful, parries_triggered, parries_successful, block_gained)` | Uso das três camadas defensivas (Bloqueio / Parry / Esquiva) por run |

Adicionado em **v5**:
| Tabela | Captura |
|---|---|
| `event_choice (run_id, floor, event_id, choice_id, gold_delta)` | Uma linha por evento narrativo resolvido — decompõe as escolhas de evento (antes aninhadas no payload) numa superfície própria de análise |
| `run_points (run_id, total)` | Total de Pontos de Experiência ganhos na run |
| `run_points_by_source (run_id, source, amount)` | Pontos por origem (combat / pacify / clean / minigame / run_complete) |
| `run_points_unlocked (run_id, item_id)` | Itens desbloqueados até o fim da run (1:N) |

Adicionado em **v6**:
| Tabela / coluna | Captura |
|---|---|
| `battle_enemy.damage_dealt` (coluna nova) | HP que cada inimigo tirou DO jogador (pós-bloqueio, pós-parry); complementa `damage_taken` (dano do jogador no inimigo) |
| `campfire_rest (run_id, floor, heal)` | Uma linha por fogueira em que o jogador escolheu descansar em vez de remover carta |

Perguntas que **só** v2+ responde:
- Em **qual andar** o jogador morre — não apenas qual andar foi o máximo da run, mas em qual encontro específico veio o golpe letal
- **Duração média** de uma batalha (em turnos) — diferencia "morreu rápido" de "morreu numa luta longa"
- **Damage absorbed por espécie** — quanto dano cada Cururupeba, Saci, Ipupiara individualmente recebeu até virar morto/pacificado
- **Pacifist tax**: quantos turnos a mais uma batalha leva quando termina em pacificação vs kill
- **Clean battle rate** por tipo de encontro — bosses costumam ser limpos ou sempre custam HP?

Perguntas que **só** v3 responde:
- **Cartas mortas**: quais cartas vão pra mão mas raramente são jogadas? `played / drawn < 30%` indica problema (custo errado, contexto raro, ou comunicação ruim)
- **Pegou ≠ usou**: a carta foi escolhida frequentemente no reward mas é rara em campo? Sinal clássico de overpromise visual
- **Assinatura de vitória**: cartas com média de plays significativamente maior em runs vencedoras vs derrotadas — identificam staples e win conditions empíricos

Perguntas que **só** v4 responde:
- **Players estão usando defesa ativa?** Quantas runs terminam sem um único parry ou dodge triggered — sinal de pillar de design não-comunicado
- **Taxa de sucesso de parry/dodge**: `successful / triggered`. Abaixo de 20% = timing punitivo demais; acima de 90% = sistema permissivo demais (sem ceiling de habilidade)
- **Defesa ativa correlaciona com vitória?** Comparar uso médio entre `boss_win` e `died` valida (ou refuta) empiricamente a premissa de que skill em defesa importa

Perguntas que **só** v5 responde:
- **Qual ramo de cada evento vence?** Distribuição de `choice_id` por `event_id` — ex.: qual fork da Rivalidade é mais escolhido, jogadores pacifistas chegam a pegar o ouro da Oferenda?
- **Eventos são economicamente neutros?** Soma de `gold_delta` por evento mostra se algum evento está dando/tirando cruzeiros demais
- **Meta-progressão correlaciona com desfecho?** Cruzar `run_points.total` (e a quebra por origem) com `outcome` — jogadores com mais pontos vencem mais?
- **Quais itens são desbloqueados primeiro?** Frequência em `run_points_unlocked` indica o ritmo de progressão de longo prazo

Perguntas que **só** v6 responde:
- **Quais espécies causam mais dano ao jogador?** `AVG(damage_dealt)` por `species_id` identifica os inimigos mais letais (distinto de quais são mais atacados/pacificados)
- **Pacificar reduz o dano sofrido?** Comparar `damage_dealt` entre inimigos pacificados e mortos quantifica o custo/benefício de cada rota em HP
- **Descansar ou afinar o deck?** Razão entre `campfire_rest` e remoções de carta na fogueira mostra qual decisão os jogadores preferem — e quanto HP um descanso de fato recupera (`AVG(heal)`)

### 8.2 Compatibilidade reversa

A bump de versão é estritamente não-destrutiva:

- O prefixo do fio (`SLn:`) sinaliza qual schema o jogo gerou. O ingester (`tools/ingest_runs.py`) usa regex `SL\d+:` para extrair payloads de qualquer versão, sem precisar de adapter explícito por versão.
- Para v1, os campos novos (`battles`, `card_plays`, `defense_stats`) simplesmente não existem no JSON; os loops de inserção são no-ops.
- Para v2, o `card_plays` e `defense_stats` dicts não existem; os loops de v3/v4 são no-ops.
- Para v3, falta apenas `defense_stats` — loop v4 é no-op.
- Para v4, faltam `event_choices` e `points` — loops v5 são no-op.
- Para v5, falta `campfire_rests` e o campo `damage_dealt` por inimigo (que cai no DEFAULT 0 da coluna) — adições v6 são no-op.
- Para v6 (atual), todos os loops funcionam — cada versão é um superset estrito da anterior.

Isso permite que o banco contenha runs de qualquer combinação de versões. Queries que dependem só de v1 operam normalmente sobre tudo; queries v2+ filtram naturalmente via JOIN com `battle` (que está vazia para runs v1); queries v3+ filtram via JOIN com `card_play_count`.

### 8.3 Evolução desde v4 e próximos passos

As duas versões inicialmente planejadas já foram **implementadas** (com escopo ajustado em relação ao esboço original):

- **`schema_version 5` (implementado)** — Decomposição de eventos + pontos de meta-progressão. A tabela `event_choice (run_id, floor, event_id, choice_id, gold_delta)` tira as escolhas de evento de dentro do payload aninhado e as expõe em SQL ("qual ramo da Rivalidade vence?"). O snapshot de pontos foi normalizado em três tabelas (`run_points`, `run_points_by_source`, `run_points_unlocked`) para correlacionar progressão de longo prazo com desfecho de run. (O rastreio de `boss_species` foi adiado por não ser prioridade de balanceamento atual.)
- **`schema_version 6` (implementado)** — Detalhe "o que aconteceu nesta sala" para o tooltip do resumo de karma. Adiciona `damage_dealt` por inimigo em `battle_enemy` (HP que o inimigo tirou do jogador, complementando `damage_taken`) e a tabela `campfire_rest (run_id, floor, heal)` ("descansar ou afinar o deck?"). (A telemetria de status effects continua como candidata futura.)

Próximos passos ainda em aberto:

- **Telemetria de status effects** — Com Vulnerable/Burning/Charmed, uma tabela `status_effect_application (run_id, battle_id, status_id, source, applied_to, stacks, turns)` daria métricas de uso e impacto ("Burning correlaciona com mortes?").
- **Rastreio de `boss_species`** — Persistir qual dos quatro bosses do pool apareceu em cada run, permitindo "Iara é mais letal que Curupira?".
- **Karma persistente per-species** — Persistir `aggression_by_species` / `pacifist_by_species` entre runs num `species_lifetime_stats` por slot.
- **Migração de stack** — De PostgreSQL local para Supabase free tier, com submissão direta via HTTPRequest e Google Forms como fallback.
- **Dashboards** — Já implementados como camada reproduzível (matplotlib → PNG + CSVs para Power BI) neste repositório; evolução para Metabase/Grafana fica como opção.

### 8.4 Mudanças de v0.4 que afetam o pipeline (não-quebrantes)

A versão v0.4 do jogo (em desenvolvimento) introduz mudanças que o pipeline existente absorve sem quebra graças aos princípios de modelagem das seções 5.3 e 8.2:

- **Mapa expandido de 9 → 11 andares.** O CHECK `max_floor_reached >= 0` da tabela `run` aceita qualquer valor; queries que assumiam `max_floor_reached BETWEEN 0 AND 9` precisam ser revisadas, mas nenhuma estrutural quebra. Análises de "andar de morte" agora têm range maior.
- **Multi-slot save (3 slots) + isolamento legacy vs dev.** O lado do jogador agora pode ter 3 progressões paralelas (`user://slot_0..2/`) e o build itch.io escreve em `user://legacy/` (separação intencional pra evitar mistura entre versões). Cada slot tem seu próprio `run_history.json` mas o pipeline de telemetria continua sendo `RunTracker` → snapshot manual via botão — runs de slots diferentes geram payloads independentes com `run_id` único, então o banco não vê diferença.
- **3 bosses novos no pool.** Apenas exigem entradas novas em `species` (vide seção 5.2). O ingester (`tools/ingest_runs.py`) já registra IDs desconhecidos como fallback defensivo, então mesmo um build antigo do ingester aceita os novos sem patch.
- **`Room.Type.ELITE`** (id=7). Append-only no enum: saves antigos com room types 0–6 continuam carregando corretos. A `room_type` lookup table ganha uma linha. Queries existentes que filtram por tipo específico (ex.: `WHERE room_type_id = 5` pra boss) continuam corretas; queries que iteram todos os tipos automaticamente incluem ELITE.

### 8.2 Migração de stack

- **De PostgreSQL local para Supabase.** Free tier oferece 500 MB e 50k requests/mês — suficiente para um demo indie. Migração é trivial (mesmo dialeto SQL).
- **Submissão direta do jogo.** Adicionar botão "Enviar (anônimo)" que faz `HTTPRequest.request()` direto para o endpoint Supabase, sem passar por Google Forms. Mantém Forms como fallback.
- **Dashboards.** Metabase ou Grafana apontando ao banco, gerando gráficos automáticos das 11 queries. Útil para apresentações.

### 8.3 Publicação acadêmica

Os artefatos deste trabalho — esquema, pipeline, consultas e análises iniciais — formam material suficiente para submissão em:

- **SBGames 2026** (Symposium on Computer Games and Digital Entertainment), trilha estudantil ou trilha de Computação
- **WJOGOS** (Workshop de Jogos)
- **Jornadas de Iniciação Científica** da instituição
- Relatório técnico para horas complementares de extensão tecnológica

O ângulo principal recomendado é: ***"Modelagem relacional para telemetria de roguelites: um estudo de caso com pré-fill de formulário como mecanismo de transporte opt-in"***. O detalhe técnico do transporte (que evitou múltiplos pitfalls de Clipboard API + iframe + permissões de browser) é novidade defensável.

---

## 9. Conclusão

Este relatório demonstrou que é possível, com modelagem relacional cuidadosa e uma stack ferramental enxuta (PostgreSQL + Python stdlib + Google Forms + Godot autoload), construir um pipeline completo de telemetria de jogos que (i) responde perguntas concretas de balanceamento, (ii) respeita rigorosamente a privacidade do jogador, (iii) funciona em produção com tráfego real, e (iv) serve como artefato pedagógico para discussão de decisões de modelagem em disciplina de banco de dados.

O esquema apresenta um exemplo realista de modelagem com **cardinalidade variável** (uma run pode ter 0–9 escolhas de carta, 0–N visitas por sala, 0–N remoções de carta) que exige decomposição em tabelas-filhas com chaves estrangeiras e cascade — não um caso "de livro" mas um problema concreto.

A maior decisão técnica não-óbvia — usar URL pre-fill do Google Forms em vez de Clipboard API — emergiu da intersecção entre restrições de browser (permissões de iframe), restrições de plataforma (políticas de hosting do itch.io), e diferenças entre sistemas operacionais (macOS lidando com focus de iframe diferente de Linux/Windows). Documentar essa decisão é tão importante quanto documentar o esquema.

O projeto está vivo, recebendo dados reais, e o repositório é aberto.

---

## Apêndices

### Apêndice A — Estrutura do repositório

```
project_tale/
├── docs/
│   ├── architecture/   (10 arquivos descrevendo decisões de implementação)
│   ├── design/         (16 arquivos descrevendo conteúdo e regras)
│   ├── release/        (guia de upload itch.io)
│   └── research/
│       └── 01-relatorio-telemetria.md   ← este arquivo
├── global/
│   ├── run_tracker.gd  (autoload Godot — geração do payload)
│   ├── karma.gd        (autoload Godot — contadores morais)
│   └── ...
├── tools/
│   ├── schema.sql      (Apêndice B)
│   ├── queries.sql     (Apêndice C)
│   ├── decode_runs.py  (decodificador standalone)
│   ├── ingest_runs.py  (ingestor PostgreSQL / SQLite)
│   └── README.md       (guia operacional)
├── scenes/             (cenas Godot — UI, batalhas, mapa)
├── scripts/            (lógica de gameplay)
└── translations/
    └── game.csv        (PT-BR / EN-GB, ~220 chaves)
```

### Apêndice B — Schema completo

Arquivo `sql/schema.sql` no repositório. Cobre 19 tabelas com FKs, CHECKs, índices e seeds.

### Apêndice C — Consultas de análise

Arquivo `tools/queries.sql` no repositório. Contém 11 consultas auto-documentadas respondendo as 7 perguntas de pesquisa da seção 2.2.

### Apêndice D — Exemplo de payload decodificado

Run real coletada do próprio autor para validação do pipeline:

```json
{
  "run_id": "83ddc83e-8896-df96-0ed2-da03e1caf552",
  "schema_version": 1,
  "locale": "pt_BR",
  "started_at_unix": 1779728372,
  "ended_at_unix": 1779728688,
  "duration_sec": 316,
  "outcome": "boss_win",
  "max_floor_reached": 9,
  "rooms_visited": {"1": 5, "2": 1, "3": 1, "4": 1, "5": 1},
  "karma": {
    "pacifist": 7, "aggression": 0, "self_defense": 0,
    "sd_aggravator": 0, "total_score": 21,
    "pacifist_by_species": {"saci": 1, "cururupeba": 6},
    "aggression_by_species": {},
    "self_defense_by_species": {}
  },
  "card_acquisitions": [
    {"floor": 1, "source": "reward", "picked": "estudo_da_forma",
     "skipped": ["pulso_de_choque", "reverberacao"], "cost": 0},
    {"floor": 2, "source": "reward", "picked": "barreira",
     "skipped": ["pilar", "pulso_de_choque"], "cost": 0},
    {"floor": 6, "source": "treasure", "picked": "barreira",
     "skipped": [], "cost": 0}
  ],
  "card_removals": [],
  "deck_final": ["barreira", "barreira", "barreira", "barreira",
                 "barreira", "estilhaco", "estilhaco", "estilhaco",
                 "repulsao", "pilar", "estudo_da_forma",
                 "barreira", "barreira"],
  "gold_final": 28
}
```

### Apêndice E — Links

- **Jogo publicado:** [janeduardo19.itch.io/sinless-land](https://janeduardo19.itch.io/sinless-land)
- **Repositório:** [github.com/janeduardo19/project_tale](https://github.com/janeduardo19/project_tale)
- **Formulário de coleta:** definido no jogo, acessível pelo botão "Enviar feedback"

---

*Este relatório acompanha o estado do projeto em 2026-05. O sistema continua em desenvolvimento ativo.*

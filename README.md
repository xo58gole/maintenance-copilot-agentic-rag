# Turbofan maintenance copilot

**A technician asks a question in plain English. An agent decides which of four tools to use, then answers with a citation on every claim — running entirely on a CPU-only laptop with no paid API.**

[Live demo](https://xo58gole.github.io/maintenance-copilot-agentic-rag/) · [EU AI Act note](docs/eu-ai-act.md) · [Design](docs/superpowers/specs/2026-11-29-maintenance-copilot-design.md) · [Run it yourself](#run-it-yourself)

![Python](https://img.shields.io/badge/Python-3.11-2a78d6) ![LangGraph](https://img.shields.io/badge/LangGraph-agent-1baf7a) ![Ollama](https://img.shields.io/badge/Ollama-llama3.2%3A3b-eb6834) ![DuckDB](https://img.shields.io/badge/DuckDB-fleet%20%2B%20vectors-eda100) ![FastAPI](https://img.shields.io/badge/FastAPI-%2Fask-e87ba4) ![Tests](https://img.shields.io/badge/tests-210%20passing-008300)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/dashboard-hero-dark.png">
  <img src="docs/img/dashboard-hero.png" alt="Headline evaluation figures for the maintenance copilot">
</picture>

## The question

A technician looking at a flagged engine needs three different things at once: what the model predicts, what the fleet's own records say, and what the manual tells them to do. This asks whether a 3-billion-parameter model running locally can pick the right source for each part of that question and never state anything it cannot cite.

## What it does

A question goes to a LangGraph agent that chooses among four tools, one call at a time:

| Tool | What it reaches |
| --- | --- |
| `search_manuals` | 706 chunks of maintenance documentation, hybrid BM25 + dense retrieval |
| `query_sensors` | Text-to-SQL over 13,096 sensor readings, 100 engines and a 350-entry maintenance log in DuckDB |
| `predict_rul` | The remaining-life API from [project 03](https://github.com/xo58gole/turbofan-rul-predictor), including its explain endpoint |
| `draft_ticket` | Writes a maintenance ticket to a file for a human to review. Never sent anywhere |

Every factual sentence carries a marker naming a manual page, the SQL that ran, or the API call. A factual sentence with no usable citation is removed before you see it, and the removal is visible.

![The chat page answering a question live](docs/img/chat-in-use.png)

That is one real answer on a CPU-only laptop, not a mock-up. The badges are the system
reporting on itself: how long it took, the citation coverage it reached, why the agent
stopped, and how many sentences were dropped for want of a source. The cited figure —
196 cycles — is identical on every run I made; what varies between runs is how much
uncited prose the model adds around it, and none of that reaches the reader.

## What the evaluation says

45 questions across six categories, split into 20 for tuning and 25 held out. **Headline figures are the 20-question tuning split, because no fix was ever tuned against it** — see [Honesty about these numbers](#honesty-about-these-numbers) for why that is the right way round here.

| Finding | Number |
| --- | --- |
| Exact tool sequence chosen | **30 %** (76 % F1 over the tool set) |
| Gold manual page retrieved at k = 4 | **80 %** |
| Required facts present in the answer | **75 %** |
| Factual sentences carrying a real citation | **68 %** |
| Unanswerable questions correctly declined | **100 %** (4 of 4) |
| Fabricated statements | **0** |
| False refusals | 2 of 16 answerable questions |
| Median answer time, 4 CPU cores | **69.3 s** |

**The business takeaway: retrieval and grounding are close to production quality, and tool choice is not.** The copilot finds the right manual page 80 % of the time and invented nothing across three consecutive evaluation runs, but it picks the exact right sequence of tools only 30 % of the time — usually calling the right tool and then an unnecessary second one. On single-tool database questions it is already at 100 %; on multi-tool chains it is at 0 %. That is the honest shape of a 3B model doing agentic work on a laptop, and it says where the next engineering effort belongs.

![Evaluation charts](docs/img/dashboard-charts.png)

### Scores by category

| Category | n | Tool choice | Recall@k | Facts | Citations | Median |
| --- | --- | --- | --- | --- | --- | --- |
| Manual lookup | 5 | 0 % | 80 % | 50 % | 74 % | 93.8 s |
| Sensor & log SQL | 5 | **100 %** | — | 80 % | 71 % | 44.7 s |
| Remaining-life chain | 2 | 0 % | — | 100 % | 33 % | 69.7 s |
| Multi-tool | 3 | 0 % | — | 83 % | 63 % | 96.6 s |
| Ticket drafting | 1 | 0 % | — | 100 % | 25 % | 83.4 s |
| Must refuse | 4 | 25 % | — | — | 88 % | 55.5 s |
| **All 20** | 20 | **30 %** | 80 % | 75 % | 68 % | 69.4 s |

With one to five questions per category, a single question moves a category score by 20 to 100 points. Only the 20-question total is stable enough to compare against anything.

## How it's built

```mermaid
flowchart LR
  Q[Technician question] --> P[LangGraph plan]
  P -->|tool call| V[Schema validation]
  V -->|invalid| P
  V -->|valid| X[Execute tool]
  X --> P
  P -->|done| C[Compose]
  C --> E[Citation enforcement]
  E --> A[Answer + trace]
```

| Layer | What happens | Where |
| --- | --- | --- |
| Ingest | Four public-domain FAA handbook chapters (84.2 MB of PDF) plus ten labelled synthetic work instructions | [`scripts/fetch_manuals.py`](scripts/fetch_manuals.py), [`build_corpus.py`](scripts/build_corpus.py) |
| Index | 706 chunks over 229 pages from 11 documents; 2 of 188 PDF pages dropped as unextractable | [`corpus.py`](src/maintenance_copilot/corpus.py) |
| Retrieve | BM25 and `nomic-embed-text` vectors fused by reciprocal rank fusion, vectors committed so results reproduce without Ollama | [`retrieval.py`](src/maintenance_copilot/retrieval.py) |
| Decide | Plan → validate → execute loop, one retry against the schema error, keyword fallback, duplicate-call guard | [`agent.py`](src/maintenance_copilot/agent.py) |
| Ground | Uncited factual sentences removed; the composer is asked once for markers before any refusal | [`citations.py`](src/maintenance_copilot/citations.py) |
| Serve | `POST /ask` and a static chat page showing answer, citations and tool trace | [`api.py`](src/maintenance_copilot/api.py) |

Chunks never span a page, so every citation names a page a reader can open.

### Three design decisions worth defending

**The model everyone would pick was the wrong one.** `qwen3:4b` was the obvious choice and it is measurably worse here: 2 of 4 tool calls correct in 292 s, against 4 of 4 in 34 s for `llama3.2:3b`. Both misses were the reasoning model spending its entire 500-token budget thinking and never emitting a call. Reproduce with `python scripts/compare_models.py`.

**The only tool with a side effect is withheld unless asked for.** `draft_ticket` is not offered to the model unless the question actually requests a ticket. Without that gate the model reached for it on "what should I do", and the only thing preventing a spurious ticket was argument validation failing by luck.

**The SQL tool refuses to answer with a column nobody asked about.** Asked for a vibration reading — this fleet records no vibration channel — the text-to-SQL step substituted `sensor_4`, exhaust gas temperature, and the copilot reported 1401.52 as a vibration reading with a complete and accurate citation. A prompt instruction did not fix it. A statement selecting a sensor column the question gives no reason to select is now refused before it runs.

### Evaluation

`python -m eval.run --split dev` scores six things per question: tool choice (F1 and exact sequence), page-level retrieval recall, required facts present, forbidden facts absent, citation coverage, and refusal correctness. 18 recorded API responses make the figures reproducible without project 03 running.

A refusal is reported by the system, not guessed from the answer's wording. Three versions of a keyword detector all misjudged the same answers — one scored a correct decline as an invention, one scored irrelevant handbook prose as a decline — so `Answer.refused` is now set when a tool reports it found nothing, when the composer signals the evidence does not answer, or when citation enforcement strips the answer to nothing.

### Honesty about these numbers

The held-out split was run three times. Its first run exposed a fabricated answer and its second exposed four defects in my own scorer; both were fixed and the split re-run, so **it is development history, not a blind measurement**, and it is reported second for that reason:

| | Tuning split (headline) | Held-out split (run 3) |
| --- | --- | --- |
| Questions | 20 | 25 |
| Tool choice (exact) | 30 % | 24 % |
| Recall@k | 80 % | 86 % |
| Facts | 75 % | 71 % |
| Citations | 68 % | 74 % |
| Refusals correct | 100 % | 75 % |
| Fabricated statements | 0 | 0 |

Two further caveats. Citation coverage counts a refusal as fully grounded, since a refusal asserts nothing — that convention raised the figure and is not a model improvement. And five defects in the evaluation set itself were found by reading answers rather than totals, including a gold label of "131" for a fleet average that is 130.96, which scored a correct answer as wrong. Every numeric label in `eval/questions.yaml` was then re-checked against the database.

## Run it yourself

```powershell
git clone https://github.com/xo58gole/maintenance-copilot-agentic-rag.git
cd maintenance-copilot-agentic-rag
.\run.ps1
```

```bash
git clone https://github.com/xo58gole/maintenance-copilot-agentic-rag.git
cd maintenance-copilot-agentic-rag
./run.sh
```

`run.ps1 -Fast` skips the manual download and the evaluation. The tests pass with no Ollama installed, and the remaining-life tool falls back to recorded API responses when project 03 is not running, so the repository is usable without either.

Requires Python 3.11+ and, for live answers, [Ollama](https://ollama.com) with `ollama pull llama3.2:3b` and `ollama pull nomic-embed-text`.

## Repo layout

```
src/maintenance_copilot/
  agent.py          LangGraph plan-validate-execute loop and citation enforcement
  citations.py      removes factual sentences that no source supports
  retrieval.py      BM25 + dense, fused by reciprocal rank fusion
  tools/            search_manuals, query_sensors, predict_rul, draft_ticket
  api.py            FastAPI /ask and the static chat page
eval/
  questions.yaml    45 questions, 20 dev and 25 held out
  run.py            scoring, caching and the markdown report
  results-run1..3   the three held-out runs, kept so the history is auditable
docs/
  index.html        the findings-first page, data in generated data.js
  eu-ai-act.md      risk classification, written from the EUR-Lex text
scripts/            data download, corpus build, fixtures, model comparison, screenshots
```

## What I'd add next

- **Tool choice is the bottleneck.** A small classifier in front of the agent, or few-shot routing examples, would lift the 30 % exact-sequence figure and remove both wrong-tool false refusals.
- **Alias aggregate columns in generated SQL.** One false refusal followed a correct `count(*)` query whose result column reads `count_star()`. Plausible cause, unproven: a structurally identical query in the same run answered correctly.
- **A stronger model behind the same graph.** Nothing here assumes a 3B model; the seam is one `LLMClient` protocol.

## Data and licence

Sensor data: [NASA C-MAPSS](https://www.nasa.gov/intelligent-systems-division/) FD001 turbofan degradation set. Manuals: FAA-H-8083-32B *Aviation Maintenance Technician Handbook — Powerplant*, a US government work in the public domain. Work instructions beginning `FD001-WI` are synthetic, written for this project and labelled as such in their own text and in every citation. The maintenance log is synthetic and every row says so. Code MIT.

---

**Zainab Sohail** · MSc Artificial Intelligence, FAU Erlangen-Nürnberg · [Portfolio](https://xo58gole.github.io/)

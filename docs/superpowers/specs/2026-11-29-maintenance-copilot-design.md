# Industrial maintenance copilot — design

Date: 2026-11-29
Author: Zainab Sohail (design written with Claude)
Status: awaiting approval

## Intent and why

Portfolio project 04, the flagship of the Germany 2027 portfolio plan. Projects 01
(`energiewende-analytics`) and 03 (`turbofan-rul-predictor`) show data engineering and
classical ML. Neither shows **agentic AI**: a system that decides which tool to use,
grounds its answer in documents and data, cites what it used, and is measured on whether
it got the tool choice right.

The audience is a hiring manager or graduate-programme reviewer at Siemens, Bosch or
Accenture who spends about 30 seconds on the repo. They need to see, without running
anything: a real industrial question, a real tool trace, real citations, and an evaluation
table with honest numbers.

The scenario: a maintenance technician on a turbofan fleet asks a plain question
("Why is engine 31 at high risk and what should I do?"). The copilot works out that it
needs the engine's sensor history, a risk prediction, the relevant manual procedure, and
possibly a ticket — and does those steps in order, showing its work.

## Goals

1. An agent that picks tools itself (not a fixed script) and chains at least two of them
   on a realistic question.
2. Four tools: manual search (RAG), SQL over sensor readings and a maintenance log,
   the project 03 RUL API, and maintenance-ticket drafting.
3. Every factual sentence in an answer carries a citation: manual chapter and page,
   the SQL that ran, or the API endpoint and its response.
4. An evaluation set of 30–50 questions scoring answer correctness, retrieval quality and
   tool choice, runnable offline with one command.
5. A one-page EU AI Act risk-classification note with real article references.
6. Tests, and a one-command run script for PowerShell and bash.
7. The full showcase treatment: README, findings-first GitHub Pages page, screenshots,
   push steps.

## Non-goals

- No fine-tuning, no training of any model. All models are pulled, not trained.
- No cloud or paid API. Everything runs on a CPU-only Windows laptop.
- No multi-agent crew. One agent with four tools; a crew would add latency and nothing
  to show.
- No authentication, no multi-user state, no deployment infrastructure.
- No real work-order system integration. Tickets are drafted and stored locally, never sent.

## Anti-goals (ways this fails even if it works)

- **Fake-looking data.** If a reviewer suspects the manuals or the log were invented and
  not labelled as such, the whole portfolio loses credibility. Every synthetic document is
  marked synthetic in its own text and in every citation of it.
- **Unverifiable numbers.** A README number that does not come out of a script run is
  worse than no number.
- **A demo that only works on Zainab's laptop.** Someone cloning the repo must get a
  working system, and must see a sensible answer even with no Ollama installed.
- **Hidden failure.** If the agent cannot ground an answer, it must say so rather than
  write plausible prose. The eval measures this with deliberately unanswerable questions.

## Constraints

- Windows 11, PowerShell, Python 3.11.9.
- 16 GB RAM, 4-core Intel i5-1135G7, no discrete GPU. All LLM work is CPU-bound.
- Ollama 0.40.16 already installed, currently only `llama3.2:3b`.
- No paid API keys, so no GPT-4-class judge for evaluation.
- Project 03's API takes a window of readings, not an engine id, so `/predict` can only be
  called after `/sample/{id}`. This is a genuine two-step tool chain.
- Project 03 owns the risk thresholds. The copilot quotes what the API returns and never
  recomputes risk itself.

## Approaches considered

### Corpus: where the manuals come from
- **Chosen: real FAA public-domain documents plus clearly labelled synthetic work
  instructions.** FAA-H-8083-32B (Aviation Maintenance Technician Handbook — Powerplant,
  2023) is a US government work, public domain, and published as per-chapter PDFs that
  download without blocking. Real text, real page numbers, so a reviewer can look up any
  citation. Roughly 10 synthetic FD001 fleet work instructions cover what no public
  document can: procedures tied to this simulation's sensor numbers and thresholds. Every
  synthetic page carries a `SYNTHETIC` banner in its body text, and its citations render as
  `[SYNTHETIC] FD001-WI-004 §2`.
- Rejected, real documents only: the agent would have to answer "not covered" for most
  FD001 sensor questions, which hollows out the demo.
- Rejected, synthetic only: fastest to build, but a reviewer sees no real-document
  retrieval and has no way to check a citation.

### Agent framework
- **Chosen: LangGraph over Ollama's native tool calling.** LangGraph is the framework named
  in German industrial AI job adverts, and its explicit state graph renders as a diagram for
  the showcase page. Tools are declared as JSON schemas.
- Rejected, hand-rolled loop (~150 lines): simpler and fully transparent, but no framework
  keyword on the CV and nothing to diagram.
- Rejected, PydanticAI: nicer code, weaker recognition, no graph picture.

Because a 4B model drops and malforms tool calls, the graph includes a validation node: an
unusable tool call is retried once with the schema error appended, then falls back to a
deterministic route chosen by keyword rules. Both the retry rate and the fallback rate are
reported in the eval, because hiding them would be the dishonest option.

### Model
- **Originally chosen: `qwen3:4b`. Reversed after measurement; the default is
  `llama3.2:3b`.** The reasoning behind qwen3 was that a 4B reasoning model picks better
  among four tools. Measured on this laptop with `scripts/compare_models.py`, the opposite
  held: `llama3.2:3b` chose the right tool in 4 of 4 cases in 29 seconds total, while
  `qwen3:4b` managed 2 of 4 in 357 seconds. Its two failures were not wrong choices but no
  choice at all — it spent the whole token budget reasoning out loud and never emitted a
  call. A related trap: passing Ollama `think: false` does not disable that reasoning, it
  moves it from the separate `thinking` field into `content`, where it becomes part of the
  answer. The client therefore passes no `think` flag and caps generation with
  `num_predict`.
- `qwen3:4b` remains supported through `MC_GEN_MODEL` and the comparison is published,
  because "why not the bigger model" is the obvious interview question.
- Rejected, `qwen2.5:7b-instruct` q4: slower still on four cores.

### Retrieval
- **Chosen: hybrid BM25 + dense, fused with reciprocal rank fusion, vectors stored in
  DuckDB.** BM25 comes from `rank_bm25` (pure Python). Dense embeddings come from
  `nomic-embed-text` through Ollama (~274 MB pull), which avoids installing PyTorch
  entirely. DuckDB is already a dependency for the SQL tool, so it holds the vectors too
  and cosine similarity is a SQL expression. No Chroma, no FAISS, no new service.
- Rejected, BM25 only: no dense retrieval to show, and it misses paraphrased questions.
- Rejected, sentence-transformers: pulls in ~2 GB of PyTorch for one small model.
- Rejected, Chroma or FAISS: a second store for a few hundred chunks.

### Evaluation without a paid judge
- **Chosen: deterministic rubric as the headline score, local LLM judge as a clearly
  secondary signal.** Each question carries an expected tool sequence, the gold source
  documents, required facts and forbidden facts. Tool choice is scored by set match plus
  an ordering credit; retrieval by recall@k over gold sources; correctness by required-fact
  coverage minus forbidden-fact hits. A `qwen3:4b` judge score is reported in a separate
  column and labelled as weak, because a 4B judge is not trustworthy and pretending
  otherwise would be the mistake.
- Rejected, LLM judge as headline: unreproducible and not credible at this model size.
- Rejected, exact string match: punishes correct paraphrase.

## What gets built

### Data (`data/`)
- **Sensor readings**: NASA C-MAPSS FD001 test set, the same data project 03 uses, loaded
  into DuckDB as one row per engine per cycle. Downloaded by script, not committed.
- **Maintenance log**: synthetic, generated with a fixed seed from the FD001 engine
  histories, so it is internally consistent with the sensor data (an engine whose sensors
  drift has matching log entries). Marked synthetic in the table itself and in every
  citation. Committed as a small CSV so the repo runs without regeneration.
- **Manual corpus**: three or four engine-relevant chapters of FAA-H-8083-32B, downloaded
  as PDFs (gitignored, ~50 MB), extracted and chunked to a JSONL that *is* committed
  (public domain, a few MB), so a clone runs without reaching faa.gov. Plus the synthetic
  FD001 work instructions as Markdown.

### Tools
1. `search_manuals(query, k)` — hybrid retrieval, returns chunks with document, chapter and
   page.
2. `query_sensors(question)` — text to SQL over the DuckDB tables, from a fixed schema
   prompt. Read-only connection, single statement, `SELECT` only, row cap. Returns the SQL
   it ran together with the rows.
3. `predict_rul(engine_id)` — calls project 03: `/sample/{id}` then `/predict`, optionally
   `/explain`. Returns RUL, risk level and the endpoints used. If the API is down it returns
   a clear unavailable result; it never guesses a number.
4. `draft_ticket(engine_id, problem, actions, priority)` — writes a Markdown ticket to
   `out/tickets/` and a row to DuckDB. Drafting only; nothing is ever sent.

### Agent
LangGraph state graph: plan → call tool → validate → (retry once | deterministic fallback)
→ loop until answered or step cap → compose answer with citations. Hard caps on steps and
wall-clock time. The full trace (every tool call, its arguments, its result) is returned
with the answer and rendered in the UI, because the trace is the thing worth showing.

### Interface
FastAPI with `/health`, `/ask`, and a small static chat page at `/`, mirroring project 03's
shape. The page shows question, tool trace and citations together. Port 8010 to avoid
clashing with project 03 on 8000. A recorded sample answer ships with the GitHub Pages copy
so the demo page works without Ollama.

### Evaluation (`eval/`)
30–50 questions in YAML across six kinds: single-tool manual lookup, single-tool SQL,
RUL chain (two API calls), multi-tool (manual + SQL + API), ticket drafting, and roughly
eight deliberately unanswerable or out-of-scope questions that must be refused. One command
runs the set and writes `eval/results.json` plus a Markdown table. Every number in the
README and on the web page comes from that file.

### EU AI Act note (`docs/eu-ai-act.md`)
One page: what the system is, why it is not high-risk under Annex III, the Article 2(2)
aviation-regulation interaction, the Article 50 transparency duty, the Article 4 AI-literacy
duty, and which design decisions in this repo exist because of them (citations, refusal
behaviour, human-in-the-loop ticket drafting, logged traces). Article references verified
against the published regulation text before writing, not from memory.

### Showcase
Per the portfolio-showcase skill: README in the fixed order with badges, hero screenshot,
findings table, Mermaid pipeline and agent diagrams, evaluation section, PowerShell-first
run instructions. `docs/index.html` with generated `docs/data.js`, four KPI tiles, charts
and the pipeline strip. Plotly loaded from `https://cdn.plot.ly` (Zainab's explicit
override of the skill's cdnjs default, because cdnjs failed to render on project 01).
Screenshots at light 1200px, dark 1200px, light 390px.

### Run script
`run.ps1` and `run.sh`: create the venv, install, download data, build the DuckDB tables,
extract and chunk the manuals, build embeddings, run tests, run the eval, start the API.
Flags to skip the slow steps.

## Left to the builder

- Exact chapter selection from FAA-H-8083-32B and the chunking strategy (page-based with
  heading detection is the starting point).
- Chunk size and overlap, k, and the RRF constant, tuned against the eval set.
- The text-to-SQL schema prompt.
- Table and file layout within the choices above.
- Whether `/explain` is worth the latency in the default chain.

## Risks

- **A 4B model may choose tools poorly.** Mitigated by the validation node and the
  deterministic fallback, and measured rather than hidden. If tool-choice accuracy comes out
  below roughly 70%, that gets reported plainly and discussed in the README.
- **PDF text extraction from image-heavy two-column FAA pages will be messy.** Spot-checked
  during the build; badly extracted pages get dropped rather than indexed dirty.
- **Project 03's API must be running** for the RUL tool. The run script starts it if it can
  find the sibling repo, and the eval records API-unavailable as a tool failure rather than
  silently passing.
- **Latency.** A multi-tool answer on this laptop may take 30–60 seconds. The UI streams
  the trace so it does not look hung.

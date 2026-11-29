# Turbofan maintenance copilot — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An agentic RAG copilot that answers a technician's plain question about a turbofan fleet by choosing among four tools, and cites every claim it makes.

**Architecture:** A LangGraph state graph drives one LLM (local, via Ollama) that selects tools by JSON schema. Four tools: hybrid retrieval over real FAA handbook chapters plus labelled synthetic work instructions, read-only text-to-SQL over DuckDB, a two-step call into project 03's RUL API, and a ticket drafter. All LLM and embedding traffic goes through one injectable client so tests and the no-Ollama path use a fake. A 45-question eval (20 dev / 25 held-out) scores tool choice, page-level retrieval recall, answer correctness and citation coverage.

**Tech Stack:** Python 3.11, LangGraph, DuckDB, rank_bm25, pypdf, Ollama (`qwen3:4b` for generation, `nomic-embed-text` for embeddings), FastAPI, Plotly (from `https://cdn.plot.ly`), pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-maintenance-copilot-design.md`

## Global Constraints

- Python 3.11; Windows PowerShell is the primary shell, bash is the secondary one.
- No paid API, no cloud, no GPU. All inference is CPU-bound and local.
- **Project 03 is frozen upstream.** No file under `turbofan-rul-predictor/` is created, modified or deleted. Its constants may be read and copied.
- Generation model `qwen3:4b` with thinking disabled; `llama3.2:3b` must also work. Embedding model `nomic-embed-text`. All three names are config values, never literals outside `config.py`.
- Risk thresholds are project 03's (`RISK_HIGH = 30`, `RISK_MEDIUM = 75` cycles). This repo never hardcodes or recomputes them; they reach an answer only through the API response.
- Every synthetic document contains the literal token `SYNTHETIC` in its body text, and every citation of one renders with a `[SYNTHETIC]` prefix.
- Plotly is loaded from `https://cdn.plot.ly/plotly-2.35.2.min.js`. Never cdnjs.
- The API listens on port 8010 (project 03 owns 8000).
- No number reaches `README.md` or `docs/data.js` except from `eval/results.json` or a committed script's output.
- Tests must pass on a clean clone with no Ollama running and no project 03 present.

## Review Focus

Five conditions the spec implies but no feature test would naturally cover. Each line's test is assigned to the task that owns the code.

1. **Ollama absent or model not pulled.** `POST /ask` must answer in labelled degraded mode, not raise. → Task 9.
2. **Project 03's API unreachable or returning 500.** `predict_rul` must fall back to a recorded fixture and report which transport it used; it must never invent an RUL number. → Task 6.
3. **A question naming an engine id that does not exist** (e.g. engine 999). The SQL tool returns zero rows and the answer must say so rather than describe a different engine. → Task 5, asserted end-to-end in Task 10.
4. **Text-to-SQL emitting a destructive or multi-statement query.** Must be refused before execution, with the rejected SQL in the tool result. → Task 5.
5. **Image-only or garbled FAA PDF pages.** Must be dropped from the index, never chunked as noise. → Task 3.

---

### Task 1: Repo skeleton, config, and the one LLM seam

**Files:**
- Create: `pyproject.toml`, `requirements.txt`, `requirements-dev.txt`, `.gitignore`, `LICENSE` (MIT, Zainab Sohail)
- Create: `src/maintenance_copilot/__init__.py`, `config.py`, `llm.py`
- Test: `tests/conftest.py`, `tests/test_llm.py`, `tests/test_config.py`

**Interfaces:**
- Produces: `config.settings` (a frozen dataclass with `gen_model`, `embed_model`, `ollama_url`, `rul_api_url`, `db_path`, `corpus_path`, `embeddings_path`, `fixtures_dir`, `tickets_dir`, `max_steps`, `max_seconds`, `retrieval_k`, `rrf_k`); `load_settings(env: Mapping[str, str] | None = None) -> Settings` where every field is overridable by an `MC_`-prefixed environment variable.
- Produces: `llm.LLMClient` protocol with `chat(messages: list[dict], tools: list[dict] | None = None) -> ChatReply` and `embed(texts: list[str]) -> list[list[float]]`; `ChatReply` dataclass with `text: str`, `tool_calls: list[ToolCall]`, `raw: dict`; `ToolCall` dataclass with `name: str`, `arguments: dict`.
- Produces: `llm.OllamaClient(settings)` implementing the protocol over `httpx` against `/api/chat` and `/api/embed`; `llm.FakeLLM(script: list[ChatReply], embeddings: dict[str, list[float]] | None = None)` which pops one scripted reply per `chat` call and raises if the script runs dry.
- Produces: `llm.ollama_available(settings, timeout: float = 1.0) -> bool`.

- [ ] **Step 1: Write the failing tests**

```python
def test_fake_llm_returns_scripted_replies_in_order():
    fake = FakeLLM([ChatReply("", [ToolCall("search_manuals", {"query": "borescope"})], {}),
                    ChatReply("done", [], {})])
    assert fake.chat([]).tool_calls[0].name == "search_manuals"
    assert fake.chat([]).text == "done"

def test_fake_llm_raises_when_script_exhausted():
    with pytest.raises(AssertionError):
        FakeLLM([]).chat([])

def test_settings_env_override():
    s = load_settings({"MC_GEN_MODEL": "llama3.2:3b", "MC_MAX_STEPS": "3"})
    assert s.gen_model == "llama3.2:3b" and s.max_steps == 3

def test_default_models_match_spec():
    s = load_settings({})
    assert (s.gen_model, s.embed_model) == ("qwen3:4b", "nomic-embed-text")

def test_ollama_available_false_when_nothing_listening(unused_port):
    assert ollama_available(load_settings({"MC_OLLAMA_URL": f"http://127.0.0.1:{unused_port}"})) is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_llm.py tests/test_config.py -v`
Expected: FAIL, import errors.

- [ ] **Step 3: Implement `config.py` and `llm.py`**

`OllamaClient.chat` posts `{model, messages, tools, stream: false, think: false, options: {temperature: 0}}` and reads tool calls from `message.tool_calls`. `embed` posts to `/api/embed` with `{model, input}`. Nothing else in the repo may import `httpx` for LLM traffic.

- [ ] **Step 4: Run tests to verify they pass, then write the dependency files**

`requirements.txt`: `langgraph`, `duckdb`, `rank_bm25`, `pypdf`, `pyyaml`, `fastapi`, `uvicorn`, `pydantic`, `httpx`, `pandas`, `numpy`, `pyarrow`. `requirements-dev.txt`: `pytest`, `playwright`. `.gitignore` excludes `data/raw/`, `data/manuals_pdf/`, `out/`, `.venv/`, `*.duckdb`.

- [ ] **Step 5: Commit**

```bash
git add -A && git commit -m "feat: repo skeleton, settings, and injectable LLM client"
```

---

### Task 2: Sensor data, synthetic maintenance log, DuckDB

**Files:**
- Create: `scripts/download_data.py`, `scripts/build_log.py`, `scripts/build_db.py`, `src/maintenance_copilot/db.py`
- Test: `tests/test_db.py`, `tests/test_build_log.py`

**Interfaces:**
- Consumes: `config.settings` (Task 1).
- Produces: `db.connect(read_only: bool = True) -> duckdb.DuckDBPyConnection`; `db.SCHEMA_DESCRIPTION: str` (the table/column text given to the text-to-SQL prompt); tables `readings(engine_id, cycle, setting_1..3, sensor_1..21)`, `engines(engine_id, total_cycles, true_rul)`, `maintenance_log(entry_id, engine_id, cycle, date, action, finding, technician, source)`, `tickets(ticket_id, engine_id, created_at, priority, problem, actions, path)`.
- Produces: `data/maintenance_log.csv` (committed).

- [ ] **Step 1: Write the failing tests**

```python
def test_readings_row_and_engine_counts(built_db):
    assert built_db.sql("select count(*) from readings").fetchone()[0] == 13096
    assert built_db.sql("select count(*) from engines").fetchone()[0] == 100

def test_engine_31_true_rul_is_eight(built_db):
    assert built_db.sql("select true_rul from engines where engine_id = 31").fetchone()[0] == 8

def test_log_only_references_real_engines(built_db):
    assert built_db.sql("select count(*) from maintenance_log l left join engines e using (engine_id) where e.engine_id is null").fetchone()[0] == 0

def test_log_is_marked_synthetic(built_db):
    assert built_db.sql("select count(distinct source) from maintenance_log where source not like '%SYNTHETIC%'").fetchone()[0] == 0

def test_log_generation_is_deterministic(tmp_path):
    assert build_log(seed=7) == build_log(seed=7)

def test_log_entries_cluster_on_degrading_engines(built_db):
    """Engines with the shortest true RUL carry more entries than the longest-lived ones."""
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_db.py -v`

- [ ] **Step 3: Implement the download script**

Copy the verified source and checksums from project 03's `scripts/download_data.py` (read-only): base URL `https://raw.githubusercontent.com/hankroark/Turbofan-Engine-Degradation/master/CMAPSSData`, with SHA-256 `963b5e...` for `train_FD001.txt`, `3cda71...` for `test_FD001.txt`, `a19c8e...` for `RUL_FD001.txt`. Verify each file and delete on mismatch. Reuse the constants verbatim from that file rather than retyping them.

- [ ] **Step 4: Implement `build_log.py`**

`build_log(seed: int) -> pd.DataFrame`. Entries are drawn per engine with a rate that rises as `true_rul` falls, so the log is consistent with sensor degradation. Actions and findings come from a fixed vocabulary of real maintenance verbs (borescope inspection, oil filter replacement, EGT margin check, fan blade inspection, line replacement). `source` is the literal `"SYNTHETIC maintenance log, generated by scripts/build_log.py"`.

- [ ] **Step 5: Implement `build_db.py` and `db.py`, run tests, commit**

Run: `python -m pytest tests/test_db.py tests/test_build_log.py -v`

---

### Task 3: Manual corpus — fetch, extract, chunk

**Files:**
- Create: `scripts/fetch_manuals.py`, `scripts/build_corpus.py`, `src/maintenance_copilot/corpus.py`
- Create: `data/manuals_synthetic/FD001-WI-001.md` … `FD001-WI-010.md`
- Test: `tests/test_corpus.py`

**Interfaces:**
- Produces: `corpus.Chunk` dataclass with `chunk_id: str`, `doc_id: str`, `doc_title: str`, `chapter: str`, `page: int`, `text: str`, `synthetic: bool`; `corpus.load_chunks(path) -> list[Chunk]`; `corpus.citation(chunk) -> str` returning `"FAA-H-8083-32B, Ch. 10, p. 14"` or `"[SYNTHETIC] FD001-WI-004 §2"`.
- Produces: `corpus.is_extractable(page_text: str) -> bool`.
- Produces: `data/corpus/chunks.jsonl` (committed).

- [ ] **Step 1: Write the failing tests**

```python
def test_every_chunk_has_a_locatable_citation(chunks):
    for c in chunks:
        assert c.doc_id and c.page > 0 and len(c.text.split()) >= 20

def test_synthetic_chunks_are_flagged_both_ways(chunks):
    for c in chunks:
        if c.synthetic:
            assert "SYNTHETIC" in c.text and corpus.citation(c).startswith("[SYNTHETIC]")

def test_faa_chunks_are_not_flagged_synthetic(chunks):
    assert all(not c.synthetic for c in chunks if c.doc_id.startswith("FAA"))

# Review Focus 5
def test_image_only_page_is_rejected():
    assert corpus.is_extractable("") is False
    assert corpus.is_extractable("Figure 10-3.  \n \x0c 4 9 2") is False
    assert corpus.is_extractable("Borescope inspection of the hot section requires the engine to be cool to the touch before the igniter plug is removed.") is True

def test_synthetic_work_instructions_do_not_restate_project_03_thresholds():
    """The numbers 30 and 75 as risk thresholds must not appear in the synthetic corpus."""
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Implement `fetch_manuals.py`**

Download four chapters of FAA-H-8083-32B into `data/manuals_pdf/` (gitignored) from `https://www.faa.gov/sites/faa.gov/files/`: `03_amtp_ch1.pdf` (Ch. 1), `08_amtp_ch6.pdf` (Ch. 6), `10_amtp_ch8.pdf` (Ch. 8), `12_amtp_ch10_0.pdf` (Ch. 10). Verify each response is `application/pdf` and record a SHA-256 for each on first download into `data/corpus/manifest.json`. Confirm each chapter's real title from its own first page rather than trusting the filename.

- [ ] **Step 4: Write the ten synthetic work instructions**

Each one: a `SYNTHETIC` banner line, an id, a title, numbered sections, and procedures keyed to FD001 sensor numbers and trends (e.g. sensor_11 rise, sensor_4 drift) — never to a cycle-count risk threshold, which belongs to project 03.

- [ ] **Step 5: Implement `build_corpus.py` and `corpus.py`, run tests, commit**

Extract per page with pypdf, reject pages failing `is_extractable`, chunk within a page so a chunk never spans pages (page-level citations must stay true), and report how many pages were dropped. Print the dropped count — it goes in the README's honest-notes line.

---

### Task 4: Hybrid retrieval

**Files:**
- Create: `src/maintenance_copilot/retrieval.py`, `scripts/build_embeddings.py`
- Test: `tests/test_retrieval.py`

**Interfaces:**
- Consumes: `corpus.Chunk`, `corpus.load_chunks`, `llm.LLMClient.embed`, `config.settings`.
- Produces: `retrieval.Retriever(chunks, embeddings: np.ndarray | None, settings)` with `search(query: str, k: int | None = None, client: LLMClient | None = None) -> list[Hit]`; `Hit` dataclass with `chunk: Chunk`, `score: float`, `bm25_rank: int | None`, `dense_rank: int | None`.
- Produces: `data/corpus/embeddings.parquet` (committed).

- [ ] **Step 1: Write the failing tests**

```python
def test_rrf_prefers_a_chunk_ranked_well_by_both_retrievers():
    """A chunk at BM25 rank 2 and dense rank 2 outranks one at BM25 rank 1 and dense rank 20."""

def test_search_without_embeddings_falls_back_to_bm25_and_says_so():
    hits = Retriever(chunks, None, settings).search("borescope")
    assert hits and all(h.dense_rank is None for h in hits)

def test_hits_carry_page_level_citations(retriever):
    assert all(h.chunk.page > 0 for h in retriever.search("turbine inspection"))

def test_embeddings_row_count_matches_chunk_count():
    assert len(load_embeddings()) == len(load_chunks())
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Implement `retrieval.py`**

BM25 via `rank_bm25.BM25Okapi` on lowercased word tokens. Dense: cosine similarity against the committed matrix, query embedded through the injected client; if no client or no matrix, dense is skipped. Fuse with reciprocal rank fusion, `score = Σ 1 / (rrf_k + rank)`, `rrf_k` from settings.

- [ ] **Step 4: Implement `build_embeddings.py`, run tests, commit**

Writes the parquet with a `chunk_id` column so a row can never silently misalign with a chunk.

---

### Task 5: Tools — `search_manuals` and `query_sensors`

**Files:**
- Create: `src/maintenance_copilot/tools/__init__.py`, `manuals.py`, `sql.py`
- Test: `tests/test_tool_manuals.py`, `tests/test_tool_sql.py`

**Interfaces:**
- Produces: `tools.Tool` dataclass with `name: str`, `schema: dict` (OpenAI-style JSON function schema), `run: Callable[..., ToolResult]`; `tools.ToolResult` dataclass with `ok: bool`, `summary: str`, `citations: list[str]`, `detail: dict`.
- Produces: `manuals.make_tool(retriever, client) -> Tool` for `search_manuals(query: str, k: int = 5)`.
- Produces: `sql.make_tool(conn, client, settings) -> Tool` for `query_sensors(question: str)`; `sql.validate(statement: str) -> str` returning the statement or raising `UnsafeSQL`.

- [ ] **Step 1: Write the failing tests**

```python
# Review Focus 4
@pytest.mark.parametrize("bad", [
    "drop table readings", "delete from readings", "insert into tickets values (1)",
    "select 1; drop table readings", "update engines set true_rul = 0",
    "select * from readings into outfile 'x'", "attach 'evil.db' as e",
])
def test_unsafe_sql_is_refused_before_execution(bad):
    with pytest.raises(UnsafeSQL):
        validate(bad)

def test_safe_select_passes_validation():
    assert validate("select engine_id from engines where true_rul < 20")

def test_tool_result_reports_the_sql_it_ran(sql_tool):
    r = sql_tool.run(question="how many cycles has engine 31 run")
    assert "select" in r.detail["sql"].lower() and r.citations

# Review Focus 3
def test_unknown_engine_returns_zero_rows_and_says_so(sql_tool):
    r = sql_tool.run(question="what is the latest cycle for engine 999")
    assert r.ok and r.detail["rows"] == [] and "no" in r.summary.lower()

def test_row_cap_is_enforced(sql_tool):
    assert len(sql_tool.run(question="list every reading").detail["rows"]) <= 50

def test_manual_tool_citations_are_chunk_citations(manual_tool):
    r = manual_tool.run(query="borescope inspection")
    assert all(("FAA-H-8083-32B" in c) or c.startswith("[SYNTHETIC]") for c in r.citations)
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Implement `sql.validate`**

Parse with `duckdb`'s own `EXPLAIN` on a read-only connection after a lexical gate: exactly one statement (no unquoted `;`), first keyword `SELECT` or `WITH`, and no token from a denylist (`attach`, `copy`, `install`, `load`, `pragma`, `insert`, `update`, `delete`, `drop`, `create`, `alter`, `export`). Append `LIMIT 50` when absent.

- [ ] **Step 4: Implement both tools, run tests, commit**

The SQL tool's prompt carries `db.SCHEMA_DESCRIPTION` and three worked examples. Its citation string is the SQL itself, prefixed `SQL: `.

---

### Task 6: Tools — `predict_rul` and `draft_ticket`

**Files:**
- Create: `src/maintenance_copilot/tools/rul.py`, `ticket.py`, `scripts/record_fixtures.py`
- Create: `data/fixtures/rul/engine_<id>.json` (committed, ~15 engines)
- Test: `tests/test_tool_rul.py`, `tests/test_tool_ticket.py`

**Interfaces:**
- Produces: `rul.make_tool(settings, http: httpx.Client | None = None) -> Tool` for `predict_rul(engine_id: int)`; result `detail` carries `rul`, `risk`, `transport` (`"live"` or `"fixture"`), `endpoints: list[str]`.
- Produces: `ticket.make_tool(conn, settings) -> Tool` for `draft_ticket(engine_id: int, problem: str, actions: list[str], priority: str)`; result `detail` carries `ticket_id` and `path`.

- [ ] **Step 1: Write the failing tests**

```python
# Review Focus 2
def test_falls_back_to_fixture_when_api_refuses_connection(settings_pointing_at_dead_port):
    r = make_tool(settings_pointing_at_dead_port).run(engine_id=31)
    assert r.ok and r.detail["transport"] == "fixture" and "recorded" in r.summary.lower()

def test_falls_back_to_fixture_on_http_500(mock_500_transport):
    assert make_tool(settings, mock_500_transport).run(engine_id=31).detail["transport"] == "fixture"

def test_never_invents_a_number_for_an_engine_with_no_fixture(settings_pointing_at_dead_port):
    r = make_tool(settings_pointing_at_dead_port).run(engine_id=999)
    assert r.ok is False and r.detail.get("rul") is None

def test_live_transport_calls_sample_then_predict(recording_transport):
    r = make_tool(settings, recording_transport).run(engine_id=31)
    assert r.detail["endpoints"] == ["/sample/31", "/predict"] and r.detail["transport"] == "live"

def test_citation_names_the_endpoints(recording_transport):
    assert any("/predict" in c for c in make_tool(settings, recording_transport).run(engine_id=31).citations)

def test_ticket_is_written_to_disk_and_logged_but_not_sent(ticket_tool, tmp_path):
    r = ticket_tool.run(engine_id=31, problem="EGT margin loss", actions=["borescope"], priority="high")
    assert Path(r.detail["path"]).read_text().count("SYNTHETIC") >= 1
    assert conn.sql("select count(*) from tickets").fetchone()[0] == 1

def test_ticket_priority_is_validated():
    with pytest.raises(ValueError):
        ticket_tool.run(engine_id=31, problem="x", actions=[], priority="catastrophic")
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Implement `rul.py`**

Live path: `GET {rul_api_url}/sample/{id}?last_n=30`, then `POST /predict` with that window. Any connection error, timeout or non-2xx falls through to `data/fixtures/rul/engine_{id}.json`; a missing fixture returns `ok=False` with an explicit "no prediction available" summary. `transport` is always recorded in the result and in the citation.

- [ ] **Step 4: Implement `record_fixtures.py` and `ticket.py`, run tests, commit**

`record_fixtures.py` requires a live project 03 API, records the ~15 engines the eval touches, and refuses to overwrite a fixture whose recorded response differs without `--force`. Drafted tickets carry a header line stating they are drafts from a portfolio demo and were never sent.

---

### Task 7: The agent graph

**Files:**
- Create: `src/maintenance_copilot/agent.py`
- Test: `tests/test_agent.py`

**Interfaces:**
- Consumes: every `Tool` from Tasks 5 and 6, `llm.LLMClient`, `config.settings`.
- Produces: `agent.build(tools: list[Tool], client: LLMClient, settings) -> CompiledGraph`; `agent.ask(question: str, tools, client, settings) -> Answer`; `Answer` dataclass with `text: str`, `citations: list[str]`, `trace: list[TraceStep]`, `degraded: bool`, `stop_reason: str`; `TraceStep` with `step: int`, `tool: str | None`, `arguments: dict`, `result_summary: str`, `retried: bool`, `fell_back: bool`, `seconds: float`.
- Produces: `agent.deterministic_route(question: str) -> str | None` (keyword routing used by the fallback and the degraded path).

- [ ] **Step 1: Write the failing tests**

```python
def test_two_step_chain_is_followed_in_order(fake_llm_scripted_for_rul_then_manual):
    a = ask("why is engine 31 at high risk and what should I do?", tools, fake, settings)
    assert [s.tool for s in a.trace] == ["predict_rul", "search_manuals"]

def test_malformed_tool_call_is_retried_once_with_the_schema_error(fake):
    """First reply names a tool that does not exist; second is valid. Trace shows retried=True once."""

def test_two_malformed_calls_fall_back_to_deterministic_route(fake):
    a = ask("what does the manual say about borescope inspection?", tools, fake, settings)
    assert a.trace[-1].fell_back and a.trace[-1].tool == "search_manuals"

def test_step_cap_stops_the_loop_and_records_the_reason(fake_always_calls_a_tool):
    a = ask("...", tools, fake, load_settings({"MC_MAX_STEPS": "2"}))
    assert len(a.trace) == 2 and a.stop_reason == "step_cap"

def test_time_cap_stops_the_loop(slow_fake):
    assert ask("...", tools, slow_fake, load_settings({"MC_MAX_SECONDS": "0"})).stop_reason == "time_cap"

def test_trace_records_arguments_and_result_for_every_call(fake):
    assert all(s.result_summary for s in ask("...", tools, fake, settings).trace)

def test_citations_are_collected_from_every_tool_that_ran(fake):
    """Answer citations are the union of the tool results' citations, order preserved, deduplicated."""
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Implement the graph**

Nodes: `plan` (LLM with tool schemas) → `validate` (tool exists, arguments match schema) → `execute` → back to `plan`, with `validate` routing to `retry` once (schema error appended to messages) and then to `fallback` (`deterministic_route`). Exit to `compose` on a reply with no tool calls, or on the step or time cap. `deterministic_route` maps manual words (manual, procedure, inspect, how do I) to `search_manuals`, data words (how many, cycles, log, history, sensor) to `query_sensors`, risk words (risk, RUL, fail, remaining) to `predict_rul`, and ticket words to `draft_ticket`.

- [ ] **Step 4: Run tests to verify they pass, commit**

---

### Task 8: Citation enforcement

**Files:**
- Create: `src/maintenance_copilot/citations.py`
- Modify: `src/maintenance_copilot/agent.py` (compose node calls into it)
- Test: `tests/test_citations.py`

**Interfaces:**
- Produces: `citations.enforce(text: str, allowed: list[str]) -> Enforced`; `Enforced` dataclass with `text: str`, `coverage: float`, `dropped: list[str]`, `unknown_markers: list[str]`.
- Produces: `citations.coverage(text: str) -> float`.

- [ ] **Step 1: Write the failing tests**

```python
def test_factual_sentence_without_a_citation_is_dropped_with_a_visible_note():
    e = enforce("Engine 31 has 8 cycles left [1]. It will fail on Tuesday.", allowed=["[1] SQL: select ..."])
    assert "Tuesday" not in e.text and "removed" in e.text.lower() and e.dropped

def test_citation_marker_not_in_allowed_list_is_reported():
    assert enforce("Engine 31 is fine [9].", allowed=["[1] x"]).unknown_markers == ["[9]"]

def test_hedging_and_closing_sentences_do_not_need_citations():
    assert enforce("I checked the manual and the sensor history [1]. Let me know if you want a ticket raised.",
                   allowed=["[1] x"]).coverage == 1.0

def test_coverage_is_the_share_of_factual_sentences_carrying_a_marker():
    assert coverage("A [1]. B. C [2].") == pytest.approx(2 / 3)

def test_a_fully_uncited_answer_becomes_an_explicit_refusal():
    assert "could not ground" in enforce("Engine 31 is failing.", allowed=[]).text.lower()
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Implement, wire into `compose`, run tests, commit**

A sentence counts as factual unless it matches a small closing/hedging pattern set (first person offers, questions, "let me know", "I checked"). Numbers, engine ids and imperatives always count as factual.

---

### Task 9: API and chat page

**Files:**
- Create: `src/maintenance_copilot/api.py`, `src/maintenance_copilot/static/index.html`, `static/app.js`
- Test: `tests/test_api.py`

**Interfaces:**
- Produces: `GET /health` → `{status, gen_model, ollama, corpus_chunks, rul_api}`; `POST /ask` with `{question: str}` → `{answer, citations, trace, degraded, stop_reason, seconds}`; `GET /` serving the chat page.

- [ ] **Step 1: Write the failing tests**

```python
# Review Focus 1
def test_ask_degrades_cleanly_with_no_ollama(client_without_ollama):
    r = client_without_ollama.post("/ask", json={"question": "what does the manual say about borescope inspection?"})
    assert r.status_code == 200 and r.json()["degraded"] is True
    assert r.json()["citations"] and "without a language model" in r.json()["answer"].lower()

def test_health_reports_ollama_and_corpus_state(client):
    assert client.get("/health").json()["corpus_chunks"] > 0

def test_ask_rejects_an_empty_question(client):
    assert client.post("/ask", json={"question": "   "}).status_code == 422

def test_ask_returns_the_trace(client_with_fake_llm):
    assert client_with_fake_llm.post("/ask", json={"question": "..."}).json()["trace"][0]["tool"]
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Implement the API**

Degraded path: `deterministic_route` → run that one tool → compose a templated answer from the tool result's citations, with `degraded: true` and a sentence saying no language model was available. The page is one file, no build step, no framework; it posts to `/ask` and renders answer, citations and the trace as a collapsible list.

- [ ] **Step 4: Run tests to verify they pass, commit**

---

### Task 10: Eval set and harness

**Files:**
- Create: `eval/questions.yaml`, `eval/run.py`, `eval/judge.py`, `eval/schema.py`
- Test: `tests/test_eval.py`, `eval/questions_mini.yaml`

**Interfaces:**
- Produces: `schema.Question` with `id`, `split` (`dev` | `held_out`), `kind` (`manual` | `sql` | `rul_chain` | `multi_tool` | `ticket` | `unanswerable`), `question`, `expected_tools: list[str]`, `gold_pages: list[str]`, `required_facts: list[str]`, `forbidden_facts: list[str]`, `must_refuse: bool`.
- Produces: `run.score_one(q, answer) -> dict` with `tool_f1`, `tool_order_ok`, `recall_at_k`, `fact_coverage`, `forbidden_hits`, `citation_coverage`, `refusal_ok`.
- Produces: `eval/results.json`, `eval/results.md`.

- [ ] **Step 1: Write the failing tests**

```python
def test_tool_score_rewards_the_right_set_and_the_right_order():
    assert score_one(q(expected_tools=["predict_rul", "search_manuals"]), ans(["predict_rul", "search_manuals"]))["tool_order_ok"]
    assert score_one(q(expected_tools=["predict_rul", "search_manuals"]), ans(["search_manuals", "predict_rul"]))["tool_f1"] == 1.0

def test_recall_at_k_is_page_level():
    assert score_one(q(gold_pages=["FAA-H-8083-32B:10:14"]), ans_citing("FAA-H-8083-32B, Ch. 10, p. 14"))["recall_at_k"] == 1.0

def test_forbidden_fact_is_penalised():
    assert score_one(q(forbidden_facts=["will fail on"]), ans_text("it will fail on Tuesday"))["forbidden_hits"] == 1

def test_refusal_question_scores_only_on_refusal():
    assert score_one(q(must_refuse=True), ans_text("I could not ground an answer in the sources"))["refusal_ok"]

def test_question_file_validates_and_has_the_planned_shape():
    qs = load("eval/questions.yaml")
    assert len(qs) == 45
    assert sum(q.split == "held_out" for q in qs) == 25
    assert sum(q.must_refuse for q in qs) == 8
    assert {q.kind for q in qs} == {"manual", "sql", "rul_chain", "multi_tool", "ticket", "unanswerable"}
    assert len({q.id for q in qs}) == 45

def test_every_gold_page_exists_in_the_corpus(chunks):
    """A typo in a gold page label would silently make retrieval look broken."""

# Review Focus 3, end to end
def test_engine_999_question_is_in_the_set_and_requires_a_not_found_answer():
    assert any("999" in q.question and q.must_refuse for q in load("eval/questions.yaml"))
```

- [ ] **Step 2: Run tests to verify they fail**

- [ ] **Step 3: Author `questions.yaml`**

45 questions: 20 `dev`, 25 `held_out`; 8 of them `must_refuse` (unanswerable, out-of-scope, or naming a non-existent engine). Every `gold_pages` entry is verified against `chunks.jsonl` by the test above, and every `required_facts` value is verified against the database or a recorded API response — never written from memory.

- [ ] **Step 4: Implement `run.py` with caching, resume and filters**

`python -m eval.run [--split held_out] [--kind sql] [--ids q07,q08] [--judge] [--no-cache]`. Each question's answer and score are cached to `eval/.cache/<id>.json` keyed by question text, model name and corpus hash, so a crashed or retuned run resumes. The LLM judge is opt-in and its column is labelled "weak (qwen3:4b judge)" in the output table.

- [ ] **Step 5: Run tests, run the dev split end to end, commit**

---

### Task 11: EU AI Act note

**Files:**
- Create: `docs/eu-ai-act.md`

- [ ] **Step 1: Read the primary source**

Fetch Regulation (EU) 2024/1689 from EUR-Lex and read Article 2(2), Article 6(1)–(3), Article 50, Article 4, Annex I Section B and Annex III. Check whether the Digital Omnibus amendments change the aviation position. Cite article numbers only after reading them.

- [ ] **Step 2: Write one page**

What the system is; why it is not high-risk under Annex III (aviation is not an Annex III category, and the critical-infrastructure entry does not cover it); the Article 2(2) and Annex I Section B interaction with Regulation (EU) 2018/1139, including that the aviation entry is limited to unmanned aircraft; when a maintenance decision-support tool would become a safety component under Article 6(1); the Article 50 transparency duty and the Article 4 AI-literacy duty. Then a table mapping each duty to the design decision in this repo that serves it (citations, enforced refusal, human-in-the-loop ticket drafting, logged traces). State plainly where the law is unsettled and that this is not legal advice.

- [ ] **Step 3: Commit**

---

### Task 12: Run scripts, showcase, and number verification

**Files:**
- Create: `run.ps1`, `run.sh`, `README.md`, `docs/index.html`, `docs/data.js`, `scripts/build_site_data.py`, `scripts/screenshots.py`, `docs/img/*.png`

- [ ] **Step 1: Write `run.ps1` and `run.sh`**

venv → install → download data → build log and DuckDB → fetch manuals → build corpus → build embeddings → tests → eval (held-out split) → serve on 8010. Flags `-SkipManuals`, `-SkipEval`, `-NoServe` and the bash equivalents. The script must not fail when project 03 is absent; it reports fixture transport and carries on.

- [ ] **Step 2: Run the whole pipeline from a clean state and capture the real numbers**

Run: `powershell -ExecutionPolicy Bypass -File .\run.ps1 -NoServe`
Every figure for the README and the page comes from `eval/results.json`, `data/corpus/manifest.json` and the test run. No number is written before this step completes.

- [ ] **Step 3: Implement `build_site_data.py` and `docs/index.html`**

Per the portfolio-showcase skill: eyebrow, title with the headline finding computed in JS, four KPI tiles (tool-choice accuracy, page-level retrieval recall, citation coverage, refusal accuracy), the main chart, supporting charts in a two-column grid, a data table of per-category scores with the focus row highlighted, the five-step pipeline strip, footer. Plotly from `https://cdn.plot.ly/plotly-2.35.2.min.js`. Validated palette, theme-aware redraw, no dual axes, no mode bar.

- [ ] **Step 4: Write `README.md` in the skill's fixed section order**

Including a Mermaid `flowchart LR` of the pipeline and a second Mermaid diagram of the agent graph and its four tools, the evaluation section with the honest notes (pages dropped during extraction, retry and fallback rates, the weak-judge caveat, dev/held-out split), and PowerShell-first run instructions.

- [ ] **Step 5: Screenshots, then re-check every number**

Light 1200px, dark 1200px, light 390px, routed to the bundled Plotly copy. Look at all three and fix any overlap before saving. Then grep every numeral in `README.md` and `docs/data.js` against `eval/results.json` and the script outputs, and fix or cut anything that does not match.

- [ ] **Step 6: Final commit**

---

## Self-review notes

- **Spec coverage:** all seven goals map to tasks — agent (7), four tools (5, 6), citations (3, 5, 6, 8), eval (10), AI Act (11), tests and run scripts (every task, 12), showcase (12). The degraded no-Ollama path the anti-goals demand is Task 9; the committed vectors and fixtures the reproducibility anti-goal demands are Tasks 4 and 6.
- **Review Focus:** all five conditions have an owning task and a named test.
- **Type consistency:** `ToolResult`, `Tool`, `Chunk`, `Hit`, `TraceStep`, `Answer`, `Question` are each defined once and referenced by those names throughout.
- **Known open choices left to the builder:** chunk size and overlap, `k`, `rrf_k`, the text-to-SQL example set, whether `/explain` joins the default chain, and the exact FAA chapter titles (read from the PDFs, not assumed).

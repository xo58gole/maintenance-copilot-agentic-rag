# Progress — turbofan-maintenance-copilot

Last updated: 2026-11-30. Stopped at your request mid-way through tuning the agent loop.

Repo: `C:\Users\49157\Documents\Projects\turbofan-maintenance-copilot` (git initialised,
2 commits, nothing pushed yet). Design and plan are in
`docs/superpowers/specs/` and `docs/superpowers/plans/`.

## What is done and verified

All numbers below came out of a real run, not from memory.

**Data layer.** DuckDB fleet database built from NASA C-MAPSS FD001: 13,096 sensor
readings, 100 engines, 21 named sensors (the real C-MAPSS list, so `sensor_4` is T50, the
exhaust gas temperature analogue), and a 350-entry synthetic maintenance log generated
from a fixed seed so it is consistent with sensor degradation. Every log row declares
itself SYNTHETIC.

**Manual corpus.** 706 chunks over 186 pages: 663 from four public-domain FAA
powerplant handbook chapters (1, 6, 8, 10 — about 84 MB of PDF, not committed), and 43
from ten synthetic FD001 work instructions. 2 of 188 PDF pages were dropped as
unextractable. Chunks never span a page, so every citation names a page a reader can open.

**Retrieval.** Hybrid BM25 plus `nomic-embed-text` dense vectors fused by reciprocal rank
fusion, 706 vectors of 768 dimensions committed so the numbers reproduce without Ollama.

**Four tools.** Manual search, read-only text-to-SQL with a strict statement gate, the
remaining-life chain into project 03, and ticket drafting that writes a file and never
sends anything.

**Project 03 integration.** 18 engines' API responses recorded to `data/fixtures/rul/`,
so the evaluation is reproducible without building project 03. Verified live:
engine 31 predicts 15.1 cycles, high risk, top factor s3 (HPC outlet temperature) costing
21.3 cycles; engine 34 is 3.0 cycles; engine 25 is 122.5 and low. **Project 03 was not
modified**, as you asked.

**Agent.** LangGraph graph with schema validation, one retry against the schema error, a
keyword fallback, and a duplicate-call guard.

**Evaluation set.** 45 questions in `eval/questions.yaml`: 20 dev, 25 held out, 8 that must
be refused, across six categories. Every expected fact was verified against the database,
the live API or the cited handbook page. A test checks every gold page exists in the corpus.

**EU AI Act note.** `docs/eu-ai-act.md`, written from the EUR-Lex text rather than
secondary guides. Two findings worth knowing: the common claim that predictive maintenance
is high-risk under Annex III is wrong (aviation is not an Annex III category), and Annex I
Section B lists the aviation regulation only "where it concerns unmanned aircraft". Also
verified Regulation (EU) 2026/1744, which defers the high-risk dates to 2 December 2027
and 2 August 2028.

**Tests.** 178 passing, and they pass with no Ollama running.

**Model choice was reversed on measurement.** I recommended `qwen3:4b` and that was wrong.
Measured on your laptop: `llama3.2:3b` picked the right tool in 4 of 4 cases in 29 seconds
total; `qwen3:4b` managed 2 of 4 in 357 seconds, because its thinking mode spends the token
budget before it emits a call. A related trap: passing Ollama `think: false` does not
disable the reasoning, it moves it into the answer text. The default is now
`llama3.2:3b` and `scripts/compare_models.py` reproduces the comparison.

## The step I was on

**Tuning the agent loop for latency and correctness. Not finished.**

Latency is down from 325 seconds per question to 74–131, by shrinking what gets fed back
into the loop (the loop now sees 240-character observations, the final compose step sees
800) and by refusing repeated identical tool calls. The 178 tests pass. The verification
run finished and exposed the four problems below, none of which is fixed yet.

## Problems and open questions

1. **A correct answer can be turned into a refusal. This is the most important one.**
   On "what does the spectrometric oil analysis programme measure, and in what units?" the
   model produced a correct answer but put no citation markers in it, so the citation
   enforcer stripped every sentence and replaced the whole thing with "I could not ground
   an answer". Citation coverage scored 0.0 on an answer that was right. My fix for one
   failure mode created a worse one. The fix I would make: when the composed answer has
   evidence available but no usable markers, retry compose once with an explicit
   instruction before refusing, and only refuse if the retry also fails.

2. **The agent still wanders between tools.** On a manual question it went
   search_manuals → query_sensors → search_manuals. The duplicate guard stops exact
   repeats but not this. Tool-choice accuracy in the eval will be mediocre and I would
   rather report that honestly than paper over it.

3. **`draft_ticket` is still the model's first instinct on "what should I do".** I
   tightened the tool description and the system prompt, and the verification run then
   showed no ticket being drafted — but for the wrong reason. The model still reached for
   `draft_ticket` twice; both calls failed argument validation, and the keyword fallback
   rerouted it to `predict_rul`. It avoided a side effect by accident, not by judgement.
   A real fix would withhold `draft_ticket` from the tool list unless the question actually
   asks for a ticket.

4. **The citation check cannot catch a wrong fact, only an uncited one.** The same run
   produced "the engine has already used 30 cycles [1]", which misreads the API's
   `cycles_used` field (the 30-cycle window the model was given) as the engine's life so
   far, which is 196. The sentence carried a real citation, so enforcement passed it. This
   is what the evaluation's required and forbidden facts are for, and it is worth saying
   plainly in the README.

5. **No evaluation results exist yet.** `eval/results.json` has not been produced, so the
   README, `docs/data.js` and the web page have no numbers in them. Nothing has been
   written with a made-up figure. A full held-out run is roughly 40–55 minutes at current
   latency.

6. **`qwen3:4b` is still on disk** (2.5 GB) and is no longer the default. Keep it if you
   want `scripts/compare_models.py` to reproduce the comparison; delete it with
   `ollama rm qwen3:4b` if you want the space back.

7. **Project 03's `data/raw/RUL_FD001.txt` is still 0 KB** over in its repo, as you asked.
   This project downloads its own verified copy, so nothing here depends on it.

## Next steps, in order

1. Fix problem 1 (compose retry before refusing), then re-run the two trace checks.
2. Run the dev split: `python -m eval.run --split dev`. Use it to tune retrieval and the
   prompts. Do not look at the held-out split while doing this.
3. Run `python scripts/compare_models.py` to write `eval/model_comparison.json`.
4. Run the held-out split: `python -m eval.run --split held_out`. These are the only
   numbers that go on the README and the page.
5. `python scripts/build_site_data.py` then `python scripts/screenshots.py`.
6. Write `README.md` against `eval/results.json`, then re-check every numeral in it
   against that file.
7. Push: create the repo at github.com/new as `turbofan-maintenance-copilot`, public, no
   README, then `git remote add origin ...` and `git push -u origin main`, then
   Settings → Pages → deploy from `main` and `/docs`.

## How to run what exists

```powershell
cd C:\Users\49157\Documents\Projects\turbofan-maintenance-copilot
.\run.ps1 -Fast          # set up, build the database, run the tests, then serve on 8010
```

The remaining-life tool prefers project 03's live API on port 8000 and falls back to the
recorded responses, so it works either way.

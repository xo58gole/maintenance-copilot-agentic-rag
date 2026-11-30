# Progress — maintenance-copilot-agentic-rag

Last updated: 2026-11-30. **The build is complete.** The README is the document to
read; this file records what is left and what is known to be imperfect.

## State

Everything in the brief is built and measured: four tools, an agent that chooses
between them, a citation on every factual sentence, a 45-question evaluation split
20 / 25, the EU AI Act note, 210 tests, and one-command run scripts for PowerShell
and bash. Six commits, nothing pushed yet.

Headline figures (20-question tuning split, never tuned against): 30% exact tool
sequence, 80% retrieval recall@k, 75% fact coverage, 68% citation coverage, 4 of 4
unanswerable questions declined, 0 fabricated statements, 69.3s median answer.

## Still to do

1. Push to GitHub and enable Pages — see the push steps in the README's
   "Run it yourself" section for the clone URL, and Settings → Pages → `main` → `/docs`.
2. Add your own screenshots of the chat page in use, if you want them in the README.

## Known imperfections, in the order I would fix them

1. **Tool choice is the bottleneck.** 30% exact sequence on the tuning split, 24% on
   the held-out one. It usually calls the right tool and then an unnecessary second.
   Both wrong-tool false refusals trace back to this.
2. **Two false refusals in 16 answerable questions.** One is tool choice (a manual
   question routed to SQL). The other followed a correct `count(*)` query, and a
   structurally identical query in the same run answered fine — so no clean cause.
3. **The held-out split is no longer blind.** It was run three times while fixing what
   its first two runs exposed. The README says so; the tuning split is the clean one.
4. **Citation coverage counts a refusal as grounded**, since a refusal asserts nothing.
   That convention raised the number and is stated on the page and in the README.
5. **`qwen3:4b` is still on disk** (2.5 GB). Keep it if you want
   `scripts/compare_models.py` to reproduce the model comparison; otherwise
   `ollama rm qwen3:4b`.
6. **Project 03's `data/raw/RUL_FD001.txt` is still 0 KB** in its own repo, untouched as
   you asked. This project downloads its own verified copy and does not depend on it.

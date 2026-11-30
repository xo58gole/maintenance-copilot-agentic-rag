# Evaluation results (held_out split)

Model `llama3.2:3b`, 6 questions, corpus `b467419cb553`, run 2026-11-30 12:01:03.

| Metric | Score |
| --- | --- |
| Tool choice (exact sequence) | 50% |
| Tool choice (F1 over the set) | 83% |
| Retrieval recall@k (page level) | n/a |
| Answer fact coverage | 50% |
| Citation coverage | 67% |
| Refusal accuracy (unanswerable questions) | 75% |
| Forbidden statements made | 0 |
| False refusals on answerable questions | 0 |
| Schema retries / keyword fallbacks | 0 / 0 |
| Median answer time | 68.16 s |

## By category

| Category | n | Tool exact | Recall@k | Facts | Citations |
| --- | --- | --- | --- | --- | --- |
| rul_chain | 1 | 100% | n/a | 100% | 38% |
| sql | 1 | 100% | n/a | 0% | 33% |
| unanswerable | 4 | 25% | n/a | n/a | 83% |

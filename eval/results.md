# Evaluation results (dev split)

Model `llama3.2:3b`, 20 questions, corpus `b467419cb553`, run 2026-11-30 12:54:56.

| Metric | Score |
| --- | --- |
| Tool choice (exact sequence) | 30% |
| Tool choice (F1 over the set) | 76% |
| Retrieval recall@k (page level) | 80% |
| Answer fact coverage | 75% |
| Citation coverage | 68% |
| Refusal accuracy (unanswerable questions) | 100% |
| Forbidden statements made | 0 |
| False refusals on answerable questions | 2 |
| Schema retries / keyword fallbacks | 0 / 0 |
| Median answer time | 69.35 s |

## By category

| Category | n | Tool exact | Recall@k | Facts | Citations |
| --- | --- | --- | --- | --- | --- |
| manual | 5 | 0% | 80% | 50% | 74% |
| multi_tool | 3 | 0% | n/a | 83% | 62% |
| rul_chain | 2 | 0% | n/a | 100% | 33% |
| sql | 5 | 100% | n/a | 80% | 71% |
| ticket | 1 | 0% | n/a | 100% | 25% |
| unanswerable | 4 | 25% | n/a | n/a | 88% |

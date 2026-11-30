# Evaluation results (held_out split)

Model `llama3.2:3b`, 25 questions, corpus `b467419cb553`, run 2026-11-30 10:52:46.

| Metric | Score |
| --- | --- |
| Tool choice (exact sequence) | 24% |
| Tool choice (F1 over the set) | 68% |
| Retrieval recall@k (page level) | 86% |
| Answer fact coverage | 69% |
| Citation coverage | 64% |
| Refusal accuracy (unanswerable questions) | 50% |
| Forbidden statements made | 1 |
| False refusals on answerable questions | 1 |
| Schema retries / keyword fallbacks | 1 / 0 |
| Median answer time | 104.14 s |

## By category

| Category | n | Tool exact | Recall@k | Facts | Citations |
| --- | --- | --- | --- | --- | --- |
| manual | 7 | 0% | 86% | 57% | 84% |
| multi_tool | 3 | 0% | n/a | 83% | 60% |
| rul_chain | 4 | 25% | n/a | 62% | 54% |
| sql | 5 | 80% | n/a | 70% | 60% |
| ticket | 2 | 0% | n/a | 100% | 60% |
| unanswerable | 4 | 25% | n/a | n/a | 46% |

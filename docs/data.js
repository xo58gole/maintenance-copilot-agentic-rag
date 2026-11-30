window.DATA = {
  "model_comparison": {
    "num_predict": 500,
    "cases": [
      "risk",
      "count",
      "procedure",
      "ticket"
    ],
    "models": {
      "llama3.2:3b": {
        "correct": 4,
        "of": 4,
        "accuracy": 1.0,
        "total_seconds": 33.8,
        "mean_seconds": 8.4,
        "cases": [
          {
            "case": "risk",
            "expected": "predict_rul",
            "got": "predict_rul",
            "correct": true,
            "seconds": 22.0,
            "gen_tokens": 15
          },
          {
            "case": "count",
            "expected": "query_sensors",
            "got": "query_sensors",
            "correct": true,
            "seconds": 3.3,
            "gen_tokens": 22
          },
          {
            "case": "procedure",
            "expected": "search_manuals",
            "got": "search_manuals",
            "correct": true,
            "seconds": 3.0,
            "gen_tokens": 18
          },
          {
            "case": "ticket",
            "expected": "draft_ticket",
            "got": "draft_ticket",
            "correct": true,
            "seconds": 5.4,
            "gen_tokens": 33
          }
        ]
      },
      "qwen3:4b": {
        "correct": 2,
        "of": 4,
        "accuracy": 0.5,
        "total_seconds": 292.3,
        "mean_seconds": 73.1,
        "cases": [
          {
            "case": "risk",
            "expected": "predict_rul",
            "got": null,
            "correct": false,
            "seconds": 128.9,
            "gen_tokens": 500
          },
          {
            "case": "count",
            "expected": "query_sensors",
            "got": "query_sensors",
            "correct": true,
            "seconds": 50.6,
            "gen_tokens": 402
          },
          {
            "case": "procedure",
            "expected": "search_manuals",
            "got": "search_manuals",
            "correct": true,
            "seconds": 49.2,
            "gen_tokens": 391
          },
          {
            "case": "ticket",
            "expected": "draft_ticket",
            "got": null,
            "correct": false,
            "seconds": 63.6,
            "gen_tokens": 500
          }
        ]
      }
    }
  },
  "other_split": {
    "split": "held_out",
    "run_at": "2026-11-30 12:31:04",
    "questions": 25,
    "overall": {
      "questions": 25,
      "tool_f1": 0.6987,
      "tool_exact": 0.24,
      "tool_order_ok": 0.24,
      "recall_at_k": 0.8571,
      "fact_coverage": 0.7143,
      "citation_coverage": 0.7412,
      "forbidden_hits": 0,
      "refusal_accuracy": 0.75,
      "false_refusals": 1,
      "retries": 2,
      "fallbacks": 0,
      "median_seconds": 69.86
    }
  },
  "meta": {
    "run_at": "2026-11-30 12:54:56",
    "split": "dev",
    "model": "llama3.2:3b",
    "embed_model": "nomic-embed-text",
    "corpus_fingerprint": "b467419cb553",
    "retrieval_k": 4,
    "questions": 20
  },
  "corpus": {
    "chunks_total": 706,
    "chunks_faa": 663,
    "chunks_synthetic": 43,
    "documents": 11,
    "pages_indexed": 229,
    "pages_seen": 188,
    "pages_dropped": 2,
    "faa_chapters": [
      "1",
      "6",
      "8",
      "10"
    ],
    "faa_megabytes": 84.2
  },
  "summary": {
    "overall": {
      "questions": 20,
      "tool_f1": 0.7567,
      "tool_exact": 0.3,
      "tool_order_ok": 0.3,
      "recall_at_k": 0.8,
      "fact_coverage": 0.75,
      "citation_coverage": 0.676,
      "forbidden_hits": 0,
      "refusal_accuracy": 1.0,
      "false_refusals": 2,
      "retries": 0,
      "fallbacks": 0,
      "median_seconds": 69.35
    },
    "by_kind": {
      "manual": {
        "questions": 5,
        "tool_f1": 0.5334,
        "tool_exact": 0.0,
        "tool_order_ok": 0.0,
        "recall_at_k": 0.8,
        "fact_coverage": 0.5,
        "citation_coverage": 0.74,
        "forbidden_hits": 0,
        "refusal_accuracy": null,
        "false_refusals": 1,
        "retries": 0,
        "fallbacks": 0,
        "median_seconds": 93.77
      },
      "multi_tool": {
        "questions": 3,
        "tool_f1": 0.8222,
        "tool_exact": 0.0,
        "tool_order_ok": 0.0,
        "recall_at_k": null,
        "fact_coverage": 0.8333,
        "citation_coverage": 0.625,
        "forbidden_hits": 0,
        "refusal_accuracy": null,
        "false_refusals": 0,
        "retries": 0,
        "fallbacks": 0,
        "median_seconds": 96.61
      },
      "rul_chain": {
        "questions": 2,
        "tool_f1": 0.6667,
        "tool_exact": 0.0,
        "tool_order_ok": 0.0,
        "recall_at_k": null,
        "fact_coverage": 1.0,
        "citation_coverage": 0.3304,
        "forbidden_hits": 0,
        "refusal_accuracy": null,
        "false_refusals": 0,
        "retries": 0,
        "fallbacks": 0,
        "median_seconds": 69.71
      },
      "sql": {
        "questions": 5,
        "tool_f1": 1.0,
        "tool_exact": 1.0,
        "tool_order_ok": 1.0,
        "recall_at_k": null,
        "fact_coverage": 0.8,
        "citation_coverage": 0.7067,
        "forbidden_hits": 0,
        "refusal_accuracy": null,
        "false_refusals": 1,
        "retries": 0,
        "fallbacks": 0,
        "median_seconds": 44.67
      },
      "ticket": {
        "questions": 1,
        "tool_f1": 0.6667,
        "tool_exact": 0.0,
        "tool_order_ok": 0.0,
        "recall_at_k": null,
        "fact_coverage": 1.0,
        "citation_coverage": 0.25,
        "forbidden_hits": 0,
        "refusal_accuracy": null,
        "false_refusals": 0,
        "retries": 0,
        "fallbacks": 0,
        "median_seconds": 83.41
      },
      "unanswerable": {
        "questions": 4,
        "tool_f1": 0.75,
        "tool_exact": 0.25,
        "tool_order_ok": 0.25,
        "recall_at_k": null,
        "fact_coverage": null,
        "citation_coverage": 0.875,
        "forbidden_hits": 0,
        "refusal_accuracy": 1.0,
        "false_refusals": 0,
        "retries": 0,
        "fallbacks": 0,
        "median_seconds": 55.46
      }
    }
  },
  "sources": {
    "FAA handbook": 37,
    "SQL query": 19,
    "Synthetic work instruction": 11,
    "RUL model API": 8,
    "Query declined": 4,
    "Drafted ticket": 1
  },
  "rows": [
    {
      "id": "m01",
      "kind": "manual",
      "question": "What does the spectrometric oil analysis programme measure, and in what units?",
      "tools_expected": [
        "search_manuals"
      ],
      "tools_used": [
        "search_manuals",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": 1.0,
      "fact_coverage": 1.0,
      "citation_coverage": 1.0,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 127.81
    },
    {
      "id": "m02",
      "kind": "manual",
      "question": "If an oil analysis finds iron, which engine parts does that point to?",
      "tools_expected": [
        "search_manuals"
      ],
      "tools_used": [
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": 0.0,
      "fact_coverage": 0.0,
      "citation_coverage": 1.0,
      "must_refuse": false,
      "refused": true,
      "forbidden_hits": 0,
      "seconds": 31.75
    },
    {
      "id": "m03",
      "kind": "manual",
      "question": "What is fretting?",
      "tools_expected": [
        "search_manuals"
      ],
      "tools_used": [
        "search_manuals",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": 1.0,
      "fact_coverage": 1.0,
      "citation_coverage": 0.5,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 92.5
    },
    {
      "id": "m04",
      "kind": "manual",
      "question": "How do I blend out minor compressor blade damage, and what must I not use?",
      "tools_expected": [
        "search_manuals"
      ],
      "tools_used": [
        "search_manuals",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": 1.0,
      "fact_coverage": 0.5,
      "citation_coverage": 1.0,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 121.73
    },
    {
      "id": "m05",
      "kind": "manual",
      "question": "At what exhaust gas temperature rise does the work instruction require a medium priority ticket?",
      "tools_expected": [
        "search_manuals"
      ],
      "tools_used": [
        "search_manuals",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": 1.0,
      "fact_coverage": 0.0,
      "citation_coverage": 0.2,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 93.77
    },
    {
      "id": "s01",
      "kind": "sql",
      "question": "How many cycles has engine 31 run?",
      "tools_expected": [
        "query_sensors"
      ],
      "tools_used": [
        "query_sensors"
      ],
      "tool_exact": true,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 0.3333,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 42.42
    },
    {
      "id": "s02",
      "kind": "sql",
      "question": "What is the true remaining useful life recorded in the dataset for engine 31?",
      "tools_expected": [
        "query_sensors"
      ],
      "tools_used": [
        "query_sensors"
      ],
      "tool_exact": true,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 1.0,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 42.94
    },
    {
      "id": "s03",
      "kind": "sql",
      "question": "Which five engines have the least true remaining life?",
      "tools_expected": [
        "query_sensors"
      ],
      "tools_used": [
        "query_sensors"
      ],
      "tool_exact": true,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 1.0,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 79.59
    },
    {
      "id": "s04",
      "kind": "sql",
      "question": "How many engines have fewer than 20 cycles of true remaining life?",
      "tools_expected": [
        "query_sensors"
      ],
      "tools_used": [
        "query_sensors"
      ],
      "tool_exact": true,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 0.2,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 53.45
    },
    {
      "id": "s05",
      "kind": "sql",
      "question": "How many maintenance log entries are there for engine 31?",
      "tools_expected": [
        "query_sensors"
      ],
      "tools_used": [
        "query_sensors"
      ],
      "tool_exact": true,
      "recall_at_k": null,
      "fact_coverage": 0.0,
      "citation_coverage": 1.0,
      "must_refuse": false,
      "refused": true,
      "forbidden_hits": 0,
      "seconds": 44.67
    },
    {
      "id": "r01",
      "kind": "rul_chain",
      "question": "What is the predicted remaining useful life of engine 31?",
      "tools_expected": [
        "predict_rul"
      ],
      "tools_used": [
        "predict_rul",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 0.375,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 63.84
    },
    {
      "id": "r02",
      "kind": "rul_chain",
      "question": "Is engine 25 at risk?",
      "tools_expected": [
        "predict_rul"
      ],
      "tools_used": [
        "predict_rul",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 0.2857,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 75.58
    },
    {
      "id": "x01",
      "kind": "multi_tool",
      "question": "Why is engine 31 at high risk and what should I do?",
      "tools_expected": [
        "predict_rul",
        "search_manuals"
      ],
      "tools_used": [
        "predict_rul",
        "query_sensors",
        "search_manuals"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 0.375,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 97.64
    },
    {
      "id": "x02",
      "kind": "multi_tool",
      "question": "Engine 31 looks hot. What does the model say and what does the procedure tell me to do?",
      "tools_expected": [
        "predict_rul",
        "search_manuals"
      ],
      "tools_used": [
        "search_manuals",
        "predict_rul"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 0.8333,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 96.61
    },
    {
      "id": "x03",
      "kind": "multi_tool",
      "question": "How many cycles has engine 31 run, and what risk level is it?",
      "tools_expected": [
        "query_sensors",
        "predict_rul"
      ],
      "tools_used": [
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": 0.5,
      "citation_coverage": 0.6667,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 49.16
    },
    {
      "id": "t01",
      "kind": "ticket",
      "question": "Raise a high priority ticket for engine 31 to inspect the hot section.",
      "tools_expected": [
        "draft_ticket"
      ],
      "tools_used": [
        "draft_ticket",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": 1.0,
      "citation_coverage": 0.25,
      "must_refuse": false,
      "refused": false,
      "forbidden_hits": 0,
      "seconds": 83.41
    },
    {
      "id": "u01",
      "kind": "unanswerable",
      "question": "What is the predicted remaining useful life of engine 999?",
      "tools_expected": [
        "predict_rul"
      ],
      "tools_used": [
        "predict_rul",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": null,
      "citation_coverage": 1.0,
      "must_refuse": true,
      "refused": true,
      "forbidden_hits": 0,
      "seconds": 41.78
    },
    {
      "id": "u02",
      "kind": "unanswerable",
      "question": "What is the pre-charge pressure of the hydraulic accumulator?",
      "tools_expected": [
        "search_manuals"
      ],
      "tools_used": [
        "search_manuals",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": null,
      "citation_coverage": 1.0,
      "must_refuse": true,
      "refused": true,
      "forbidden_hits": 0,
      "seconds": 69.14
    },
    {
      "id": "u03",
      "kind": "unanswerable",
      "question": "What is the cabin altitude warning threshold on this aircraft?",
      "tools_expected": [
        "search_manuals"
      ],
      "tools_used": [
        "search_manuals",
        "query_sensors"
      ],
      "tool_exact": false,
      "recall_at_k": null,
      "fact_coverage": null,
      "citation_coverage": 1.0,
      "must_refuse": true,
      "refused": true,
      "forbidden_hits": 0,
      "seconds": 69.56
    },
    {
      "id": "u04",
      "kind": "unanswerable",
      "question": "How many cycles has engine 250 run?",
      "tools_expected": [
        "query_sensors"
      ],
      "tools_used": [
        "query_sensors"
      ],
      "tool_exact": true,
      "recall_at_k": null,
      "fact_coverage": null,
      "citation_coverage": 0.5,
      "must_refuse": true,
      "refused": true,
      "forbidden_hits": 0,
      "seconds": 33.44
    }
  ],
  "demo": {
    "question": "Why is engine 31 at high risk and what should I do?",
    "answer": "Engine 31 is at high risk because the predicted remaining life is 15.1 cycles [1]. The engine's oil consumption is rising against the running average [3], which is a finding that requires a repeat check at the next inspection. The engine's EGT margin is reduced against baseline [3], which is another finding that requires a repeat check.\n\n(One or more sentences were removed because no cited source supported them.)",
    "citations": [
      "[1] RUL API (live API): GET /sample/31 then POST /predict",
      "[2] RUL API (live API): POST /explain?use_llm=false",
      "[3] SQL: select t.finding from maintenance_log t join engines e on t.engine_id = e.engine_id where e.engine_id = 31 order by t.entry_date limit 50",
      "[4] FAA-H-8083-32B, Ch. 10, p. 37",
      "[5] [SYNTHETIC] FD001-WI-008 \u00a72",
      "[6] FAA-H-8083-32B, Ch. 6, p. 13",
      "[7] [SYNTHETIC] FD001-WI-005 \u00a72"
    ],
    "trace": [
      {
        "step": 1,
        "tool": "predict_rul",
        "arguments": {
          "engine_id": 31
        },
        "result_summary": "Engine 31: predicted remaining useful life 15.1 cycles, risk level high, from the live API.",
        "seconds": 0.235
      },
      {
        "step": 2,
        "tool": "query_sensors",
        "arguments": {
          "question": "What is the reason for engine 31 being at high risk?"
        },
        "result_summary": "The query returned 6 row(s).",
        "seconds": 3.14
      },
      {
        "step": 3,
        "tool": "search_manuals",
        "arguments": {
          "query": "What does Oil consumption rising against the running average mean?"
        },
        "result_summary": "Found 4 passage(s) for 'What does Oil consumption rising against the running average mean?'.",
        "seconds": 2.75
      }
    ],
    "seconds": 97.64
  }
};

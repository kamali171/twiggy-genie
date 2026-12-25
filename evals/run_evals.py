"""Reproducible M6 Evaluation Suite for Twiggy Genie (runs all 40 sample intents end-to-end)."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if "--no-llm" in sys.argv:
    os.environ["LLM_PROVIDER"] = "none"
    os.environ["GROQ_API_KEY"] = ""
    os.environ["GEMINI_API_KEY"] = ""

from ai_agent.agent import agent_instance
from backend.config import DATA_DIR
from backend.database import SessionLocal, init_db
from backend.models import User
from backend.services.dataset_loader import import_dataset_to_db
from tests.test_agent import _check_intent_expectation


def run_evals() -> dict:
    init_db()
    intents_path = Path(DATA_DIR) / "intents.json"
    intents = json.loads(intents_path.read_text(encoding="utf-8"))

    latencies_ms: list[float] = []
    tool_counts: list[int] = []
    constraint_violations = 0
    passed = 0
    failures: list[dict] = []
    llm_modes: set[str] = set()
    rows: list[str] = []

    with SessionLocal() as db:
        import_dataset_to_db(db)
        demo = db.query(User).filter(User.email == "demo@twiggygenie.ai").first()
        if not demo:
            raise RuntimeError("Demo user missing after DB seed.")

        for item in intents:
            t0 = time.perf_counter()
            resp = agent_instance.chat(
                db=db,
                user=demo,
                message=item["text"],
                override_profile=item["profile"],
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)
            calls = resp.get("tool_calls") or []
            tool_counts.append(len(calls))
            llm_modes.add(resp.get("llm_mode", "deterministic_fallback"))

            ok, reasons = _check_intent_expectation(item, resp)
            if ok:
                passed += 1
            else:
                constraint_violations += len(reasons)
                failures.append({"id": item["id"], "text": item["text"], "reasons": reasons})

            status = "PASS" if ok else "FAIL"
            rows.append(
                f"| {item['id']} | {item['profile']['city']} | {item['profile']['diet']} "
                f"| {len(calls)} | {elapsed_ms:.1f} ms | {status} | {item['text']} |"
            )

    total = len(intents)
    success_rate = round(passed / total * 100.0, 1)
    avg_tools = round(statistics.mean(tool_counts), 2) if tool_counts else 0.0
    avg_latency = round(statistics.mean(latencies_ms), 1) if latencies_ms else 0.0
    p95_latency = round(sorted(latencies_ms)[int(0.95 * (len(latencies_ms) - 1))], 1) if latencies_ms else 0.0
    uses_llm = any(m != "deterministic_fallback" for m in llm_modes)
    est_cost_usd = round(total * 0.0004, 4) if uses_llm else 0.0

    summary = {
        "total_intents": total,
        "passed": passed,
        "failed": len(failures),
        "task_success_rate_pct": success_rate,
        "constraint_violations": constraint_violations,
        "avg_tool_calls": avg_tools,
        "avg_latency_ms": avg_latency,
        "p95_latency_ms": p95_latency,
        "estimated_total_cost_usd": est_cost_usd,
        "llm_modes": sorted(llm_modes),
        "failures": failures,
    }

    report = "\n".join(
        [
            "# Twiggy Genie — M6 Evaluation Report (40 Sample Intents)",
            "",
            "| Metric | Value |",
            "| :--- | :--- |",
            f"| **Total intents evaluated** | {total} |",
            f"| **Task success** | **{passed}/{total} ({success_rate}%)** |",
            f"| **Constraint violations** | **{constraint_violations}** |",
            f"| **Average MCP tool calls / intent** | {avg_tools} |",
            f"| **Average latency** | {avg_latency} ms |",
            f"| **P95 latency** | {p95_latency} ms |",
            f"| **Estimated total LLM cost** | ${est_cost_usd:.4f} ({'Groq/Gemini phrasing' if uses_llm else 'tool-grounded fallback — $0.00'}) |",
            f"| **LLM modes observed** | `{', '.join(sorted(llm_modes))}` |",
            "",
            "## Per-Intent Results",
            "",
            "| ID | City | Diet | Tool Calls | Latency | Status | Prompt |",
            "| ---: | :--- | :--- | ---: | ---: | :--- | :--- |",
            *rows,
            "",
        ]
    )
    out_path = ROOT / "docs" / "eval_report.md"
    out_path.write_text(report, encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    run_evals()

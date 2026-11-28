"""Rebuild derived summaries/indexes only. No model calls, executable tools or training labels."""

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root", type=Path, required=True)
root = parser.parse_args().root

data = {}
all_samples = []
for folder in ["verified-balanced-r1", "unmodified-off-r1"]:
    all_samples += json.loads((root / folder / "automated-scores.json").read_text())
for experiment in ["A", "B", "C", "D", "loop-off"]:
    group = [r for r in all_samples if r["experiment"] == experiment]

    def stats(values):
        values = sorted(v for v in values if v is not None)
        return {
            "count": len(values),
            "p50": statistics.median(values) if values else None,
            "p95_nearest_rank": values[math.ceil(0.95 * len(values)) - 1] if values else None,
        }

    measured = {
        key: stats(r.get(key) for r in group)
        for key in [
            "duration_seconds",
            "first_observable_token_seconds",
            "first_visible_text_seconds",
            "first_tool_seconds",
            "orchestration_and_cleanup_seconds",
        ]
    }
    measured["model_invocations"] = sum(r["model_calls"] for r in group)
    measured["domain_tool_attempts"] = sum(r.get("domain_tool_attempts", 0) for r in group)
    measured["domain_tool_implementations_started"] = sum(
        r.get("domain_tool_implementations_started", 0) for r in group
    )
    measured["missing_required_tool_names"] = {
        r["task_id"]: r["missing_required_tool_names"]
        for r in group
        if r["missing_required_tool_names"]
    }
    measured["phase_durations"] = {
        phase: stats(r["phase_durations_seconds"].get(phase) for r in group)
        for phase in ["planning", "synthesis", "unmodified"]
    }
    measured["runtime_errors"] = {
        r["task_id"]: r["runtime_error"] for r in group if r["runtime_error"]
    }
    raw = [
        json.loads(p.read_text())
        for folder in ["verified-balanced-r1", "unmodified-off-r1"]
        for p in (root / folder).glob(f"r*-{experiment}/result.json")
    ]
    measures = [
        (i.get("response") or {}).get("inference_metrics", {}).get("values", {})
        for run in raw
        for i in run["invocations"]
    ]
    measured["minimum_available_system_bytes"] = min(
        (
            m["minimum_system_available_bytes"]["value"]
            for m in measures
            if "minimum_system_available_bytes" in m
        ),
        default=None,
    )
    measured["maximum_swap_bytes"] = max(
        (m["system_swap_used_bytes"]["value"] for m in measures if "system_swap_used_bytes" in m),
        default=None,
    )
    data[experiment] = measured
summary = json.loads((root / "verified-balanced-r1/summary.json").read_text())
pareto = []
for key, a in summary.items():

    def dominates(b, a=a):
        x = (
            b["task_success"]["value"],
            b["tool_argument_accuracy"]["correct"] / b["tool_argument_accuracy"]["denominator"],
            -b["median_seconds"],
        )
        y = (
            a["task_success"]["value"],
            a["tool_argument_accuracy"]["correct"] / a["tool_argument_accuracy"]["denominator"],
            -a["median_seconds"],
        )
        return all(i >= j for i, j in zip(x, y)) and any(i > j for i, j in zip(x, y))

    if not any(dominates(b) for k, b in summary.items() if k != key):
        pareto.append(key)
(root / "analysis.json").write_text(
    json.dumps(
        {
            "schema_version": "1.0",
            "summary": data,
            "pareto_objectives": [
                "maximize strict task success",
                "maximize conditional requested-domain-call argument accuracy",
                "minimize median task duration",
            ],
            "pareto_efficient_experiments": pareto,
        },
        indent=2,
    )
    + "\n"
)
print(json.dumps({"pareto": pareto, "summary": data}, indent=2))

records = []
for file in sorted(root.glob("*-r1/r*/result.json")):
    run = json.loads(file.read_text())
    ep = file.parent / "events.jsonl"
    events = [json.loads(s) for s in ep.read_text().splitlines()]
    runs = {e["turn"]: e["run_id"] for e in events if e["type"] == "run_started"}
    counts = {}
    for invocation in run["invocations"]:
        turn = sum(m["role"] == "user" for m in invocation["messages"]) - 1
        counts[turn] = counts.get(turn, 0) + 1
        phase = (
            "unmodified"
            if run["experiment"].startswith("loop")
            else ("synthesis" if not invocation["tools"] else "planning")
        )
        records.append(
            {
                "task_id": run["task"]["id"],
                "experiment": run["experiment"],
                "repetition": run["repetition"],
                "turn_index": turn,
                "run_id": runs.get(turn),
                "invocation_id": invocation["id"],
                "invocation_sequence": counts[turn],
                "phase": phase,
                "requested_thinking": invocation["model"].get("inference"),
                "context_fingerprint": invocation["context_fingerprint"],
                "source": str(file.relative_to(root)),
                "raw_invocation_sequence": invocation["sequence"],
            }
        )
(root / "invocation-index.jsonl").write_text(
    "".join(json.dumps(r, sort_keys=True) + "\n" for r in records)
)

groups = defaultdict(list)
for p in sorted(root.glob("verified-balanced-r1/r*/invocation-*.json")):
    row = json.loads(p.read_text())
    groups[row["context_fingerprint"]].append(
        {
            "path": str(p.relative_to(root)),
            "invocation_id": row["id"],
            "requested_thinking": row["model"].get("inference"),
            "visible_response_available": row["response"] is not None,
        }
    )
(root / "identical-context-index.json").write_text(
    json.dumps(
        {
            "schema_version": "1.0",
            "purpose": "Unlabeled exact shared-message/tool context groups; full trajectories are not preference pairs",
            "groups": {k: v for k, v in groups.items() if len(v) > 1},
        },
        indent=2,
    )
    + "\n"
)

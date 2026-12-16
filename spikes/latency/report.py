import argparse
import json
import math
import statistics
from dataclasses import dataclass, field
from pathlib import Path

GO_MEDIAN_MS = 800
GO_P95_MS = 1200
TARGET_TURNS = 30
LATENCY_STEPS = ("listening_ms", "deciding_ms", "speaking_ms", "network_ms", "total_ms")
CONTRIBUTING_STEPS = ("listening_ms", "deciding_ms", "speaking_ms", "network_ms")
STEP_LABELS = {
    "listening_ms": "Listening (speech-to-text)",
    "deciding_ms": "Deciding (language model)",
    "speaking_ms": "Speaking (text-to-speech, to first audio)",
    "network_ms": "Network",
    "total_ms": "Total",
}


@dataclass
class Run:
    config: str
    description: str = ""
    providers: dict = field(default_factory=dict)
    started_at: str = ""
    turns: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    discarded: list[dict] = field(default_factory=list)
    barge_ins: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class StepStats:
    median_ms: float
    p95_ms: float


def median(values: list[float]) -> float:
    return statistics.median(values)


def percentile_nearest_rank(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    rank = math.ceil(percentile / 100 * len(ordered))
    return ordered[max(rank, 1) - 1]


def stats_for(values: list[float]) -> StepStats | None:
    if not values:
        return None
    return StepStats(median(values), percentile_nearest_rank(values, 95))


def summarize_steps(turns: list[dict]) -> dict[str, StepStats | None]:
    return {step: stats_for([turn[step] for turn in turns]) for step in LATENCY_STEPS}


def silence_window_stats(turns: list[dict]) -> StepStats | None:
    return stats_for([t["silence_window_ms"] for t in turns if t.get("silence_window_ms") is not None])


def barge_in_stats(barge_ins: list[dict]) -> StepStats | None:
    return stats_for([b["barge_in_ms"] for b in barge_ins])


def verdict(total: StepStats | None) -> str:
    if total is None:
        return "NO-GO"
    is_go = total.median_ms < GO_MEDIAN_MS and total.p95_ms < GO_P95_MS
    return "GO" if is_go else "NO-GO"


def worst_step(summary: dict[str, StepStats | None]) -> str:
    total = summary["total_ms"]
    use_median = total is None or total.median_ms >= GO_MEDIAN_MS
    pick = (lambda s: s.median_ms) if use_median else (lambda s: s.p95_ms)
    present = {step: summary[step] for step in CONTRIBUTING_STEPS if summary[step] is not None}
    return max(present, key=lambda step: pick(present[step]))


def count_errors_by_step(errors: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for error in errors:
        counts[error["step"]] = counts.get(error["step"], 0) + 1
    return counts


def parse_run(records: list[dict]) -> Run:
    header = next(r for r in records if r["type"] == "run")
    run = Run(
        header["config"],
        header.get("description", ""),
        header.get("providers", {}),
        header.get("started_at", ""),
    )
    buckets = {
        "turn": run.turns,
        "error": run.errors,
        "barge_in": run.barge_ins,
        "discarded": run.discarded,
    }
    for record in records:
        if record["type"] in buckets:
            buckets[record["type"]].append(record)
    return run


def load_run(path: Path) -> Run:
    lines = [line for line in path.read_text().splitlines() if line.strip()]
    return parse_run([json.loads(line) for line in lines])


def load_runs(results_dir: Path) -> list[Run]:
    return [load_run(path) for path in sorted(results_dir.glob("*.jsonl"))]


def total_stats(run: Run) -> StepStats | None:
    return summarize_steps(run.turns)["total_ms"]


def best_run(runs: list[Run]) -> Run:
    measured = [run for run in runs if run.turns]
    return min(measured, key=_best_run_rank)


def _best_run_rank(run: Run) -> tuple:
    total = total_stats(run)
    is_incomplete = len(run.turns) < TARGET_TURNS
    return (is_incomplete, verdict(total) != "GO", total.median_ms, total.p95_ms)


def format_ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0f} ms"


def stats_cells(stats: StepStats | None) -> str:
    if stats is None:
        return "n/a | n/a"
    return f"{format_ms(stats.median_ms)} | {format_ms(stats.p95_ms)}"


def render_step_table(summary: dict[str, StepStats | None]) -> list[str]:
    rows = ["| Step | Median | p95 |", "|---|---|---|"]
    rows += [f"| {STEP_LABELS[step]} | {stats_cells(summary[step])} |" for step in LATENCY_STEPS]
    return rows


def render_providers(run: Run) -> list[str]:
    providers = run.providers
    return [
        f"- Speech-to-text: {providers.get('stt', 'unknown')}",
        f"- Language model: {providers.get('llm', 'unknown')}",
        f"- Text-to-speech: {providers.get('tts', 'unknown')}",
    ]


def render_turn_counts(run: Run) -> str:
    completed, errored = len(run.turns), len(run.errors)
    note = "" if completed >= TARGET_TURNS else f" (below the {TARGET_TURNS}-turn target)"
    discarded = len(run.discarded)
    return f"Turns: {completed} completed, {errored} errored, {discarded} discarded{note}"


def render_discarded(run: Run) -> list[str]:
    reasons: dict[str, int] = {}
    for record in run.discarded:
        reasons[record["reason"]] = reasons.get(record["reason"], 0) + 1
    if not reasons:
        return ["Discarded turns: none"]
    breakdown = ", ".join(f"{reason}: {n}" for reason, n in reasons.items())
    return [f"Discarded turns (excluded from the figures above): {len(run.discarded)} ({breakdown})"]


def render_missing_rtt(run: Run) -> str:
    missing = sum(1 for turn in run.turns if turn.get("rtt_missing"))
    return f"Turns without a measured round trip (network understated): {missing}"


def render_errors(run: Run) -> list[str]:
    if not run.errors:
        return ["Errors and timeouts: none"]
    counts = ", ".join(f"{step}: {n}" for step, n in count_errors_by_step(run.errors).items())
    lines = [f"Errors and timeouts (excluded from the figures above): {len(run.errors)} ({counts})"]
    return lines + [f"- turn {e['turn_id']}, {e['step']}: {e['message']}" for e in run.errors]


def render_extra_lines(run: Run) -> list[str]:
    silence = silence_window_stats(run.turns)
    barge = barge_in_stats(run.barge_ins)
    return [
        f"Silence window before end-of-speech detection (not part of the total): {stats_cells(silence)}",
        f"Barge-in, time for the agent to stop after the caller talks over it (no target): {stats_cells(barge)}"
        f" over {len(run.barge_ins)} interruptions",
    ]


def render_run_section(run: Run) -> list[str]:
    summary = summarize_steps(run.turns)
    lines = [f"### {run.config} ({run.started_at})", "", run.description, "", *render_providers(run), ""]
    lines += [render_turn_counts(run), "", *render_step_table(summary), ""]
    lines += [*render_extra_lines(run), render_missing_rtt(run), ""]
    lines += [*render_errors(run), "", *render_discarded(run), ""]
    return lines


def render_verdict(run: Run) -> list[str]:
    summary = summarize_steps(run.turns)
    result = verdict(summary["total_ms"])
    total = summary["total_ms"]
    detail = (
        f"median total {format_ms(total.median_ms)} (target under {GO_MEDIAN_MS} ms), "
        f"p95 total {format_ms(total.p95_ms)} (target under {GO_P95_MS} ms)"
    )
    lines = [f"## Result: {result}", "", f"Best configuration: **{run.config}**. {detail}.", ""]
    if result == "NO-GO":
        lines += [f"Step contributing most to the miss: **{STEP_LABELS[worst_step(summary)]}**.", ""]
        lines += ["The target is missed. Phase 1 continues with this configuration and the miss documented.", ""]
    return lines


def render_comparison(runs: list[Run]) -> list[str]:
    rows = ["| Configuration | Turns | Errors | Total median | Total p95 | Verdict |", "|---|---|---|---|---|---|"]
    for run in runs:
        total = total_stats(run)
        median_cell = format_ms(total.median_ms) if total else "n/a"
        p95_cell = format_ms(total.p95_ms) if total else "n/a"
        rows.append(f"| {run.config} | {len(run.turns)} | {len(run.errors)} | {median_cell} | {p95_cell} | {verdict(total)} |")
    return rows


def render_report(runs: list[Run]) -> str:
    if not any(run.turns for run in runs):
        return "# Latency spike report\n\nNo completed turns were recorded."
    best = best_run(runs)
    lines = ["# Latency spike report", "", *render_verdict(best)]
    lines += ["## Every configuration tried", "", *render_comparison(runs), "", "## Details", ""]
    for run in runs:
        lines += render_run_section(run)
    return "\n".join(lines)


def main() -> None:
    spike_dir = Path(__file__).parent
    parser = argparse.ArgumentParser(description="Generate the latency spike report")
    parser.add_argument("--results-dir", type=Path, default=spike_dir / "results")
    parser.add_argument("--out", type=Path, default=spike_dir.parent.parent / "docs/spikes/latency-report.md")
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_report(load_runs(args.results_dir)) + "\n")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()

import json

import pytest

from report import (
    Run,
    StepStats,
    best_run,
    count_errors_by_step,
    load_runs,
    median,
    parse_run,
    percentile_nearest_rank,
    render_report,
    silence_window_stats,
    summarize_steps,
    verdict,
    worst_step,
)


def turn(total=500.0, listening=100.0, deciding=100.0, speaking=100.0, network=100.0, silence=None):
    return {
        "type": "turn", "turn_id": 1, "listening_ms": listening, "deciding_ms": deciding,
        "speaking_ms": speaking, "network_ms": network, "total_ms": total,
        "silence_window_ms": silence,
    }


def run_with(totals, config="cfg", errors=(), barge_ins=(), providers=None, **step_overrides):
    return Run(
        config=config,
        providers=providers or {"stt": "stt-x", "llm": "llm-y", "tts": "tts-z"},
        turns=[turn(total=t, **step_overrides) for t in totals],
        errors=list(errors),
        barge_ins=list(barge_ins),
    )


def stats(median_ms, p95_ms):
    return StepStats(median_ms, p95_ms)


def test_median_of_even_count_averages_the_middle_pair():
    assert median([100, 200, 300, 400]) == 250


def test_nearest_rank_p95_of_twenty_values_is_the_nineteenth():
    assert percentile_nearest_rank(list(range(1, 21)), 95) == 19


def test_nearest_rank_p95_of_thirty_values_is_the_twenty_ninth():
    assert percentile_nearest_rank(list(range(1, 31)), 95) == 29


def test_nearest_rank_p95_ignores_input_order():
    assert percentile_nearest_rank([30, 10, 20], 95) == 30


def test_nearest_rank_p95_of_single_value_is_that_value():
    assert percentile_nearest_rank([420], 95) == 420


def test_go_when_median_and_p95_are_both_under_target():
    assert verdict(stats(799, 1199)) == "GO"


def test_median_of_exactly_800_is_no_go():
    assert verdict(stats(800, 1000)) == "NO-GO"


def test_p95_of_exactly_1200_is_no_go():
    assert verdict(stats(700, 1200)) == "NO-GO"


def test_no_go_when_only_p95_misses_target():
    assert verdict(stats(500, 1500)) == "NO-GO"


def test_no_go_when_only_median_misses_target():
    assert verdict(stats(900, 1000)) == "NO-GO"


def test_no_go_when_no_turns_were_measured():
    assert verdict(None) == "NO-GO"


def test_worst_step_on_median_miss_is_step_with_highest_median():
    summary = summarize_steps(
        [turn(total=900, listening=100, deciding=500, speaking=200, network=100)] * 3
    )

    assert worst_step(summary) == "deciding_ms"


def test_worst_step_on_p95_only_miss_is_step_with_highest_p95():
    typical = turn(total=500, listening=100, deciding=300, speaking=50, network=50)
    spiky = turn(total=1500, listening=100, deciding=300, speaking=1000, network=50)
    summary = summarize_steps([typical] * 18 + [spiky] * 2)

    assert worst_step(summary) == "speaking_ms"


def test_total_is_never_picked_as_the_worst_step():
    summary = summarize_steps([turn(total=2000)] * 3)

    assert worst_step(summary) != "total_ms"


def test_errors_are_counted_per_step():
    errors = [{"step": "stt"}, {"step": "tts"}, {"step": "stt"}]

    assert count_errors_by_step(errors) == {"stt": 2, "tts": 1}


def test_silence_window_stats_skip_turns_without_a_measurement():
    turns = [turn(silence=400.0), turn(silence=None), turn(silence=600.0)]

    assert silence_window_stats(turns) == StepStats(500.0, 600.0)


def test_silence_window_is_none_when_no_turn_has_one():
    assert silence_window_stats([turn(silence=None)]) is None


def test_best_run_is_the_configuration_with_lowest_median_total():
    slow, fast = run_with([900] * 3, config="slow"), run_with([600] * 3, config="fast")

    assert best_run([slow, fast]).config == "fast"


def test_best_run_breaks_median_ties_on_lower_p95():
    spiky = run_with([500] * 18 + [2000] * 2, config="spiky")
    steady = run_with([500] * 20, config="steady")

    assert best_run([spiky, steady]).config == "steady"


def test_best_run_ignores_configurations_with_no_completed_turns():
    empty = Run(config="empty")

    assert best_run([empty, run_with([900] * 3, config="measured")]).config == "measured"


def test_report_says_go_for_a_fast_configuration():
    report = render_report([run_with([500] * 30)])

    assert "## Result: GO" in report


def test_report_says_no_go_and_names_worst_step_when_target_missed():
    run = run_with([900] * 30, listening=100, deciding=600, speaking=100, network=100)

    report = render_report([run])

    assert "## Result: NO-GO" in report
    assert "Step contributing most to the miss: **Deciding (language model)**" in report


def test_report_for_go_does_not_name_a_worst_step():
    assert "Step contributing most" not in render_report([run_with([500] * 30)])


def test_report_for_exactly_800_median_is_no_go():
    assert "## Result: NO-GO" in render_report([run_with([800] * 30)])


def test_report_names_the_provider_for_each_step():
    report = render_report([run_with([500] * 30, providers={"stt": "saaras", "llm": "gpt", "tts": "bulbul"})])

    assert "- Speech-to-text: saaras" in report
    assert "- Language model: gpt" in report
    assert "- Text-to-speech: bulbul" in report


def test_report_flags_runs_with_fewer_than_thirty_turns():
    assert "(below the 30-turn target)" in render_report([run_with([500] * 29)])


def test_report_does_not_flag_runs_with_thirty_turns():
    assert "below the 30-turn target" not in render_report([run_with([500] * 30)])


def test_errored_turns_are_counted_but_excluded_from_the_figures():
    errors = [{"type": "error", "turn_id": 31, "step": "tts", "message": "timeout"}]
    run = run_with([500] * 30, errors=errors)

    report = render_report([run])

    assert "Turns: 30 completed, 1 errored" in report
    assert "turn 31, tts: timeout" in report
    assert "| Total | 500 ms | 500 ms |" in report


def test_report_lists_no_errors_when_there_were_none():
    assert "Errors and timeouts: none" in render_report([run_with([500] * 30)])


def test_report_shows_silence_window_line_separate_from_total():
    run = Run(config="cfg", turns=[turn(silence=400.0), turn(silence=600.0)])

    report = render_report([run])

    assert (
        "Silence window before end-of-speech detection (not part of the total): 500 ms | 600 ms"
        in report
    )


def test_report_shows_barge_in_stats_and_interruption_count():
    barge_ins = [{"barge_in_ms": 100.0}, {"barge_in_ms": 300.0}]

    report = render_report([run_with([500] * 30, barge_ins=barge_ins)])

    assert "200 ms | 300 ms over 2 interruptions" in report


def test_report_comparison_table_lists_every_configuration_with_its_verdict():
    report = render_report([run_with([500] * 30, config="fast"), run_with([900] * 30, config="slow")])

    assert "| fast | 30 | 0 | 500 ms | 500 ms | GO |" in report
    assert "| slow | 30 | 0 | 900 ms | 900 ms | NO-GO |" in report


def test_report_headline_uses_the_best_configuration():
    report = render_report([run_with([900] * 30, config="slow"), run_with([500] * 30, config="fast")])

    assert "Best configuration: **fast**" in report


def test_report_without_any_completed_turn_says_so_instead_of_crashing():
    run = Run(config="broken", errors=[{"type": "error", "turn_id": 1, "step": "stt", "message": "x"}])

    assert "No completed turns were recorded." in render_report([run])


def test_parse_run_splits_records_by_type():
    records = [
        {"type": "run", "config": "cfg", "providers": {"stt": "a"}},
        turn(),
        {"type": "error", "turn_id": 2, "step": "llm", "message": "x"},
        {"type": "barge_in", "turn_id": 1, "barge_in_ms": 90.0},
    ]

    run = parse_run(records)

    assert (run.config, len(run.turns), len(run.errors), len(run.barge_ins)) == ("cfg", 1, 1, 1)


def test_load_runs_reads_every_jsonl_file_in_the_directory(tmp_path):
    for name in ("a", "b"):
        lines = [{"type": "run", "config": name}, turn()]
        (tmp_path / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in lines) + "\n\n")

    assert [run.config for run in load_runs(tmp_path)] == ["a", "b"]


def test_headline_prefers_a_go_configuration_over_one_with_a_better_median_that_misses_p95():
    misses_p95 = run_with([700] * 18 + [1300] * 12, config="A")
    goes = run_with([750] * 30, config="B")

    report = render_report([misses_p95, goes])

    assert "## Result: GO" in report
    assert "Best configuration: **B**" in report


def test_smoke_run_with_better_median_loses_to_a_full_run():
    smoke = run_with([300] * 3, config="smoke")
    full = run_with([700] * 30, config="full")

    assert best_run([smoke, full]).config == "full"


def test_when_every_run_is_no_go_best_is_lowest_median_among_full_runs():
    smoke = run_with([500] * 3, config="smoke")
    worse = run_with([1500] * 30, config="worse")
    better = run_with([900] * 30, config="better")

    assert best_run([smoke, worse, better]).config == "better"


def test_turn_count_line_includes_discarded_turns():
    run = run_with([500] * 30)
    run.discarded = [{"type": "discarded", "turn_id": 31, "reason": "caller_resumed"}]

    assert "Turns: 30 completed, 0 errored, 1 discarded" in render_report([run])


def test_discarded_turns_are_broken_down_by_reason():
    run = run_with([500] * 30)
    run.discarded = [
        {"turn_id": 31, "reason": "caller_resumed"},
        {"turn_id": 32, "reason": "overlapping_turn"},
        {"turn_id": 33, "reason": "caller_resumed"},
    ]

    report = render_report([run])

    assert "Discarded turns (excluded from the figures above): 3 (caller_resumed: 2, overlapping_turn: 1)" in report


def test_report_says_no_turns_were_discarded_when_none_were():
    assert "Discarded turns: none" in render_report([run_with([500] * 30)])


def test_parse_run_collects_discarded_records():
    records = [{"type": "run", "config": "cfg"}, {"type": "discarded", "turn_id": 1, "reason": "caller_resumed"}]

    assert parse_run(records).discarded[0]["reason"] == "caller_resumed"


def test_report_counts_turns_without_a_measured_round_trip():
    run = run_with([500] * 30)
    for t in run.turns[:4]:
        t["rtt_missing"] = True

    assert "Turns without a measured round trip (network understated): 4" in render_report([run])


def test_report_shows_zero_unmeasured_round_trips_when_all_were_measured():
    assert "network understated): 0" in render_report([run_with([500] * 30)])


def test_comparison_table_shows_na_for_a_configuration_with_no_completed_turns():
    empty = Run(config="empty", errors=[{"type": "error", "turn_id": 1, "step": "stt", "message": "x"}])

    report = render_report([run_with([500] * 30, config="ok"), empty])

    assert "| empty | 0 | 1 | n/a | n/a | NO-GO |" in report

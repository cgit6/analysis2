from __future__ import annotations

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from analysis import analyze
from analysis.adapters import get_adapter
from analysis.errors import AnalysisConfigurationError, AnalysisDataError

ROOT = Path(__file__).resolve().parents[2]
TESTDATA = ROOT / "analysis" / "data" / "testdata"


STRICT_RULES = {
    "filter_threshold": 1e-10,
    "min_kept_sample_n": 1,
    "max_dropped_weight_ratio_warn": 1.0,
    "max_dropped_weight_ratio_fail": 1.0,
    "coverage_bg_ranges": [(0.0, 0.0), (0.0, 1.0), (1.0, 10.0), (10.0, 10000.0)],
    "coverage_fg_ranges": [(0.0, 0.0), (0.0, 1.0), (1.0, 10.0), (10.0, 10000.0), "+10000"],
    "coverage_missing_warn": False,
    "median_min_fail": 0.0,
    "median_bg_only_exclude_zero_wins": False,
    "median_bg_only_min_fail": 0.0,
    "median_bg_only_max_fail": 10000.0,
    "median_fg_only_min_fail": 0.0,
    "median_fg_only_max_fail": 10000.0,
    "bg_max_x": 10000.0,
    "fg_max_x": 10000.0,
    "bg_hit_rate_min_warn": 0.0,
    "bg_hit_rate_min_fail": 0.0,
    "bg_hit_rate_max_warn": 1.0,
    "bg_hit_rate_max_fail": 1.0,
    "fg_trigger_rate_min_warn": 0.0,
    "fg_trigger_rate_min_fail": 0.0,
    "fg_trigger_rate_max_warn": 1.0,
    "fg_trigger_rate_max_fail": 1.0,
    "fg_retrigger_rate_min_warn": 0.0,
    "fg_retrigger_rate_min_fail": 0.0,
    "fg_retrigger_rate_max_warn": 1.0,
    "fg_retrigger_rate_max_fail": 1.0,
    "fg_hit_round_rate_min_warn": 0.0,
    "fg_min_hit_rounds_window": 3,
    "fg_min_hit_rounds_min_fail": 2,
    "fg_segment_815_win_share_min_fail": 0.0,
    "fg_segment_815_win_share_max_fail": 1.0,
    "fg_scatter_min_win_x_gt_after_4": -1.0,
    "fg_scatter_min_win_x_gt_after_5": -1.0,
    "fg_scatter_min_win_x_gt_after_6": -1.0,
    "fg_scatter_min_acc_total_mult_ge_after_4": 5.0,
    "fg_scatter_min_acc_total_mult_ge_after_5": 15.0,
    "fg_scatter_min_acc_total_mult_ge_after_6": 50.0,
    "scatter_weight_sum_tolerance": 1e-6,
    "drop_n_max_warn": 1000,
    "drop_n_max_fail": 1000,
    "multiplier_wasted_ratio_warn": 0.8,
    "multiplier_wasted_ratio_fail": 0.95,
    "multiplier_effective_share_bg_min_fail": 0.0,
    "multiplier_effective_share_bg_max_fail": 1.0,
    "multiplier_effective_share_fg_min_fail": 0.0,
    "multiplier_effective_share_fg_max_fail": 1.0,
    "multiplier_discrete_bg_bins": [[1.0, 5.0], [6.0, 10.0]],
    "multiplier_discrete_bg_bin_min_fail": [0.0, 0.0],
    "multiplier_discrete_bg_bin_max_fail": [1.0, 1.0],
    "multiplier_discrete_bg_outside_bins_max_fail": 1.0,
    "multiplier_discrete_fg_bins": [[1.0, 5.0], [6.0, 10.0]],
    "multiplier_discrete_fg_bin_min_fail": [0.0, 0.0],
    "multiplier_discrete_fg_bin_max_fail": [1.0, 1.0],
    "multiplier_discrete_fg_outside_bins_max_fail": 1.0,
    "mystery_box_zero_trigger_warn": True,
    "split_symbol_zero_trigger_warn": True,
    "sticky_symbol_zero_trigger_warn": True,
    "super_scatter_zero_trigger_warn": True,
}


def strict_rules(**overrides):
    rules = deepcopy(STRICT_RULES)
    rules.update(overrides)
    return rules


def analyze_payload(game_id: int, payload: dict, **kwargs):
    normalize_fg_acc_total = kwargs.pop("normalize_fg_acc_total", True)
    if normalize_fg_acc_total:
        payload = with_default_fg_acc_total(payload)
    if "rule_overrides" not in kwargs:
        kwargs["rule_overrides"] = strict_rules()
    elif kwargs["rule_overrides"] is not None:
        kwargs["rule_overrides"] = strict_rules(**kwargs["rule_overrides"])
    kwargs.setdefault("merge_rule_defaults", False)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "payload.json"
        path.write_text(json.dumps(payload))
        return analyze(game_id, path, **kwargs)


def with_default_fg_acc_total(payload: dict) -> dict:
    payload = deepcopy(payload)
    for match in payload.get("matches", []):
        flags = (match.get("common") or {}).get("flags") or {}
        if not flags.get("has_fg", match.get("has_fg", False)):
            continue
        features = match.setdefault("features", {})
        mult = features.setdefault("multiplier_symbol", {})
        fg = mult.setdefault("fg", {})
        fg.setdefault("acc_total", 0)
    return payload


def fg_sample(
    seed_index: int,
    scatter_count: int,
    wins: list[int],
    *,
    acc_total: int | None = 0,
    include_acc_total: bool = True,
    actual_round_n: int | None = None,
    weight: float = 1.0,
    fg_retrigger_round_n: int = 0,
) -> dict:
    actual_round_n = actual_round_n if actual_round_n is not None else len(wins)
    bet = 20
    bg_win = 40
    total_win = bg_win + sum(wins)
    fg_mult_facts = {
        "round_totals": [0 for _ in range(actual_round_n)],
        "round_symbol_counts": [0 for _ in range(actual_round_n)],
        "round_values": [[] for _ in range(actual_round_n)],
    }
    if include_acc_total:
        fg_mult_facts["acc_total"] = acc_total
    return {
        "common": {
            "seed_index": seed_index,
            "win_x": total_win / bet,
            "seed_weight": weight,
            "bet": bet,
            "total_win": total_win,
            "flags": {
                "has_fg": True,
                "has_retrigger": actual_round_n > 15,
                "fg_retrigger_round_n": fg_retrigger_round_n,
            },
        },
        "bg": {"win": bg_win, "scatter_count": scatter_count, "drop_n": 0, "win_symbols": [], "win_counts": []},
        "fg": {
            "wins": wins,
            "actual_round_n": actual_round_n,
            "drop_ns": [0 for _ in range(actual_round_n)],
            "win_symbols": [[] for _ in range(actual_round_n)],
            "win_counts": [[] for _ in range(actual_round_n)],
        },
        "features": {
            "multiplier_symbol": {
                "bg": {"round_totals": [0], "round_symbol_counts": [0], "settle_values": []},
                "fg": fg_mult_facts,
            }
        },
    }


class AdapterTests(unittest.TestCase):
    def test_1801_raw_schema_loads(self) -> None:
        bundle = analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=strict_rules())
        self.assertEqual(bundle.schema_version, 3)
        self.assertIn("payout.median", bundle.metric_results)
        self.assertEqual(bundle.metric_results["judgement.boundary_check"].status, "pass")
        self.assertEqual(bundle.metric_results["trigger.fg_retrigger_rate"].status, "pass")

    def test_fg_retrigger_rate_uses_retrigger_count_per_fg(self) -> None:
        payload = {
            "schema_version": 3,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                fg_sample(1, 4, [10, 0, 20], actual_round_n=3, weight=2.0, fg_retrigger_round_n=1),
                fg_sample(2, 4, [10, 10], actual_round_n=2, weight=1.0, fg_retrigger_round_n=2),
            ],
        }
        bundle = analyze_payload(1801, payload)
        result = bundle.metric_results["trigger.fg_retrigger_rate"]
        # 分子: 2*1 + 1*2 = 4（加局事件加權次數）；分母: 2+1 = 3（FG 權重）
        self.assertAlmostEqual(result.value, 4.0 / 3.0, places=9)

    def test_1803_legacy_schema_missing_declared_mystery_data_errors(self) -> None:
        with self.assertRaises(AnalysisDataError):
            analyze(1803, TESTDATA / "optimal_range_1803_legacy_fixture.json", rule_overrides=strict_rules())

    def test_1312_contract_bundle_reports_not_supported_specials(self) -> None:
        bundle = analyze(1312, TESTDATA / "optimal_range_1312_synthetic.json", rule_overrides=strict_rules())
        self.assertEqual(bundle.metric_results["special.special_settle"].status, "not_supported")
        self.assertEqual(bundle.metric_results["special.special_symbol"].status, "not_supported")


class RuleEvaluationTests(unittest.TestCase):
    def test_rule_overrides_are_required(self) -> None:
        with self.assertRaises(AnalysisConfigurationError):
            analyze(1801, TESTDATA / "optimal_range_1801_fixture.json")

    def test_merge_rule_defaults_true_is_disabled(self) -> None:
        with self.assertRaises(AnalysisConfigurationError):
            analyze(
                1801,
                TESTDATA / "optimal_range_1801_fixture.json",
                rule_overrides=strict_rules(),
                merge_rule_defaults=True,
            )

    def test_missing_required_rule_errors(self) -> None:
        rules = strict_rules()
        rules.pop("filter_threshold")
        with self.assertRaisesRegex(AnalysisConfigurationError, "filter_threshold"):
            analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=rules)

    def test_missing_metric_standard_rule_errors(self) -> None:
        for key in (
            "median_min_fail",
            "coverage_bg_ranges",
            "coverage_fg_ranges",
            "fg_min_hit_rounds_window",
            "fg_scatter_min_acc_total_mult_ge_after_5",
            "fg_segment_815_win_share_min_fail",
            "drop_n_max_fail",
            "multiplier_discrete_bg_bins",
        ):
            with self.subTest(key=key):
                rules = strict_rules()
                rules.pop(key)
                with self.assertRaisesRegex(AnalysisConfigurationError, key):
                    analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=rules)

    def test_unknown_rule_key_errors(self) -> None:
        with self.assertRaisesRegex(AnalysisConfigurationError, "unknown_rule"):
            analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=strict_rules(unknown_rule=1))

    def test_wrong_rule_type_errors(self) -> None:
        rules = strict_rules(coverage_bg_ranges="bad")
        with self.assertRaisesRegex(AnalysisConfigurationError, "coverage_bg_ranges"):
            analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=rules)

    def test_legacy_coverage_ranges_key_errors(self) -> None:
        with self.assertRaisesRegex(AnalysisConfigurationError, "coverage_ranges"):
            analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=strict_rules(coverage_ranges=[]))

    def test_multiplier_rule_list_length_errors(self) -> None:
        rules = strict_rules(multiplier_discrete_bg_bin_min_fail=[0.0])
        with self.assertRaisesRegex(AnalysisConfigurationError, "multiplier_discrete_bg_bin_min_fail"):
            analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=rules)

    def test_analysis_1801_report_rules_validate(self) -> None:
        from analysis.rules import load_rule_config, validate_rules

        rules = load_rule_config(1801, ROOT / "analysis" / "config" / "analysis_1801.yaml")
        validate_rules(1801, rules)

    def test_analyze_can_use_yaml_config_path(self) -> None:
        bundle = analyze(
            1801,
            TESTDATA / "optimal_range_1801_fixture.json",
            config_path=ROOT / "analysis" / "config" / "analysis_1801.yaml",
        )
        self.assertEqual(bundle.schema_version, 3)
        self.assertEqual(bundle.evaluation_rules["filter_threshold"], 1e-10)

    def test_config_path_conflicts_with_runtime_rule_inputs(self) -> None:
        config_path = ROOT / "analysis" / "config" / "analysis_1801.yaml"
        with self.assertRaisesRegex(AnalysisConfigurationError, "config_path"):
            analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", config_path=config_path, filter_threshold=1e-9)
        with self.assertRaisesRegex(AnalysisConfigurationError, "config_path"):
            analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", config_path=config_path, rule_overrides={})

    def test_yaml_config_metadata_errors(self) -> None:
        from analysis.rules import load_rule_config

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.yaml"
            path.write_text("game_id: 1801\ncommon: {}\nfeatures: {}\n")
            with self.assertRaisesRegex(AnalysisConfigurationError, "config_version"):
                load_rule_config(1801, path)

            path.write_text("config_version: 1\ncommon: {}\nfeatures: {}\n")
            with self.assertRaisesRegex(AnalysisConfigurationError, "game_id"):
                load_rule_config(1801, path)

            path.write_text("config_version: 1\ngame_id: 1802\ncommon: {}\nfeatures: {}\n")
            with self.assertRaisesRegex(AnalysisConfigurationError, "不一致"):
                load_rule_config(1801, path)

    def test_yaml_config_unknown_and_duplicate_rule_keys_error(self) -> None:
        from analysis.rules import load_rule_config

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.yaml"
            path.write_text("config_version: 1\ngame_id: 1801\ncommon:\n  x:\n    unknown_rule: 1\nfeatures: {}\n")
            with self.assertRaisesRegex(AnalysisConfigurationError, "unknown_rule"):
                load_rule_config(1801, path)

            path.write_text(
                "config_version: 1\n"
                "game_id: 1801\n"
                "common:\n"
                "  a:\n"
                "    filter_threshold: 1.0e-10\n"
                "features:\n"
                "  b:\n"
                "    filter_threshold: 1.0e-10\n"
            )
            with self.assertRaisesRegex(AnalysisConfigurationError, "重複 rule key"):
                load_rule_config(1801, path)

            path.write_text(
                "config_version: 1\n"
                "game_id: 1801\n"
                "common:\n"
                "  sample_quality:\n"
                "    filter_threshold: 1.0e-10\n"
                "    filter_threshold: 1.0e-9\n"
                "features: {}\n"
            )
            with self.assertRaisesRegex(AnalysisConfigurationError, "重複 key"):
                load_rule_config(1801, path)

    def test_bg_fg_coverage_metrics_use_split_samples_and_boundaries(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {"seed_index": 1, "win_x": 0.0, "seed_weight": 1.0, "bet": 1, "total_win": 0, "flags": {"has_fg": False, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 0, "drop_n": 0},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {},
                },
                {
                    "common": {"seed_index": 2, "win_x": 1.0, "seed_weight": 1.0, "bet": 1, "total_win": 1, "flags": {"has_fg": False, "has_retrigger": False}},
                    "bg": {"win": 1, "scatter_count": 0, "drop_n": 0},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {},
                },
                {
                    "common": {"seed_index": 3, "win_x": 10000.0, "seed_weight": 1.0, "bet": 1, "total_win": 10000, "flags": {"has_fg": True, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 4, "drop_n": 0},
                    "fg": {"wins": [10000], "actual_round_n": 1, "drop_ns": [0], "win_symbols": [[]], "win_counts": [[]]},
                    "features": {},
                },
                {
                    "common": {"seed_index": 4, "win_x": 10001.0, "seed_weight": 1.0, "bet": 1, "total_win": 10001, "flags": {"has_fg": True, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 4, "drop_n": 0},
                    "fg": {"wins": [10001], "actual_round_n": 1, "drop_ns": [0], "win_symbols": [[]], "win_counts": [[]]},
                    "features": {},
                },
            ],
        }
        bundle = analyze_payload(
            1801,
            payload,
            rule_overrides={
                "coverage_missing_warn": False,
                "coverage_bg_ranges": [[0, 0], [0, 1], [1, 2]],
                "coverage_fg_ranges": [[2000, 10000], "+10000"],
                "fg_max_x": 20000.0,
                "median_fg_only_max_fail": 20000.0,
            },
        )
        self.assertNotIn("sample_quality.coverage_buckets", bundle.metric_results)

        bg_rows = bundle.metric_results["sample_quality.coverage_buckets_bg"].evidence_tables["coverage_buckets_bg"]
        self.assertEqual([(row["range"], row["sample_n"]) for row in bg_rows], [("0", 1), ("0-1", 1), ("1-2", 0)])

        fg_rows = bundle.metric_results["sample_quality.coverage_buckets_fg"].evidence_tables["coverage_buckets_fg"]
        self.assertEqual([(row["range"], row["sample_n"]) for row in fg_rows], [("2000-10000", 1), ("+10000", 1)])

    def test_fg_min_hit_rounds_first_n_checks_each_fg_sample(self) -> None:
        pass_wins = [1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 0, 999]
        fail_wins = [1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0]
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                fg_sample(1, 4, pass_wins, acc_total=5, actual_round_n=16),
                fg_sample(2, 4, fail_wins, acc_total=5),
            ],
        }
        bundle = analyze_payload(
            1801,
            payload,
            rule_overrides={
                "coverage_missing_warn": False,
                "fg_min_hit_rounds_window": 15,
                "fg_min_hit_rounds_min_fail": 6,
            },
        )
        result = bundle.metric_results["hit_behavior.fg_min_hit_rounds_first_n"]
        self.assertEqual(result.status, "fail")
        self.assertEqual(result.value["failed_sample_n"], 1)
        rows = result.evidence_tables["fg_min_hit_rounds_first_n"]
        self.assertEqual(rows[0]["checked_round_n"], 15)
        self.assertEqual(rows[0]["hit_round_n"], 6)
        self.assertTrue(rows[0]["passed"])
        self.assertEqual(rows[1]["hit_round_n"], 5)
        self.assertFalse(rows[1]["passed"])

    def test_fg_min_hit_rounds_errors_when_wins_do_not_cover_declared_rounds(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [fg_sample(1, 4, [1, 0, 1], acc_total=5, actual_round_n=15)],
        }
        with self.assertRaisesRegex(AnalysisDataError, "fg.wins"):
            analyze_payload(
                1801,
                payload,
                rule_overrides={
                    "coverage_missing_warn": False,
                    "fg_min_hit_rounds_window": 15,
                    "fg_min_hit_rounds_min_fail": 6,
                },
            )

    def test_fg_acc_total_mult_by_scatter_uses_acc_total_thresholds(self) -> None:
        six_hit_wins = [1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 0]
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                fg_sample(1, 4, six_hit_wins, acc_total=5, weight=0.2),
                fg_sample(2, 5, six_hit_wins, acc_total=14, weight=0.3),
                fg_sample(3, 6, six_hit_wins, acc_total=50, weight=0.5),
            ],
        }
        bundle = analyze_payload(
            1801,
            payload,
            rule_overrides={
                "coverage_missing_warn": False,
                "fg_min_hit_rounds_window": 15,
                "fg_min_hit_rounds_min_fail": 6,
            },
        )
        result = bundle.metric_results["judgement.fg_acc_total_mult_by_scatter"]
        self.assertEqual(result.status, "fail")
        rows = {row["scatter_n"]: row for row in result.evidence_tables["fg_acc_total_mult_by_scatter"]}
        self.assertEqual(rows[4]["min_acc_total_mult"], 5.0)
        self.assertEqual(rows[4]["failed_sample_n"], 0)
        self.assertEqual(rows[5]["min_acc_total_mult"], 14.0)
        self.assertEqual(rows[5]["failed_sample_n"], 1)
        self.assertAlmostEqual(rows[5]["failed_weight"], 0.3)
        self.assertEqual(rows[6]["min_acc_total_mult"], 50.0)
        self.assertEqual(rows[6]["failed_sample_n"], 0)

    def test_fg_acc_total_mult_by_scatter_requires_acc_total(self) -> None:
        six_hit_wins = [1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 0]
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [fg_sample(1, 4, six_hit_wins, include_acc_total=False)],
        }
        with self.assertRaisesRegex(AnalysisDataError, "fg.acc_total"):
            analyze_payload(
                1801,
                payload,
                normalize_fg_acc_total=False,
                rule_overrides={
                    "coverage_missing_warn": False,
                    "fg_min_hit_rounds_window": 15,
                    "fg_min_hit_rounds_min_fail": 6,
                },
            )

    def test_fg_segment_win_share_rounds_8_15_pooled_ratio(self) -> None:
        wins = [100] * 10
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [fg_sample(1, 4, wins, acc_total=0, actual_round_n=10)],
        }
        bundle = analyze_payload(
            1801,
            payload,
            rule_overrides={
                "coverage_missing_warn": False,
                "fg_segment_815_win_share_min_fail": 0.3,
                "fg_segment_815_win_share_max_fail": 1.0,
            },
        )
        result = bundle.metric_results["payout.fg_segment_win_share_rounds_8_15"]
        self.assertEqual(result.status, "pass")
        self.assertAlmostEqual(float(result.value), 0.3, places=9)
        row = result.evidence_tables["fg_segment_815_win_share"][0]
        self.assertAlmostEqual(row["win_share_ratio"], 0.3, places=9)

    def test_rule_override_can_turn_boundary_into_fail(self) -> None:
        bundle = analyze(
            1801,
            TESTDATA / "optimal_range_1801_fixture.json",
            rule_overrides=strict_rules(bg_max_x=1.0, fg_max_x=10000.0),
        )
        self.assertEqual(bundle.metric_results["judgement.boundary_check"].status, "fail")

    def test_low_weight_filter_can_fail_when_too_much_weight_is_dropped(self) -> None:
        bundle = analyze(
            1801,
            TESTDATA / "optimal_range_1801_fixture.json",
            filter_threshold=0.5,
            rule_overrides=strict_rules(max_dropped_weight_ratio_warn=0.01, max_dropped_weight_ratio_fail=0.05),
        )
        self.assertEqual(bundle.metric_results["sample_quality.low_weight_filter"].status, "fail")

    def test_multiplier_wasted_ratio_can_fail(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {
                        "seed_index": 1,
                        "win_x": 0.0,
                        "seed_weight": 1.0,
                        "bet": 20,
                        "total_win": 0,
                        "flags": {"has_fg": False, "has_retrigger": False},
                    },
                    "bg": {"win": 0, "scatter_count": 0, "drop_n": 0},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {
                        "multiplier_symbol": {
                            "bg": {"round_totals": [5], "round_symbol_counts": [1], "settle_values": [5]},
                            "fg": {"acc_total": 0, "round_totals": [], "round_symbol_counts": [], "round_values": []},
                        }
                    },
                }
            ],
        }
        bundle = analyze_payload(1801, payload, rule_overrides={"coverage_missing_warn": False})
        self.assertEqual(bundle.metric_results["board_process.multiplier_effectiveness_bg"].status, "fail")

    def test_declared_scatter_capability_missing_input_errors(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {
                        "seed_index": 1,
                        "win_x": 0.0,
                        "seed_weight": 1.0,
                        "bet": 20,
                        "total_win": 0,
                        "flags": {"has_fg": False, "has_retrigger": False},
                    },
                    "bg": {"win": 0, "drop_n": 0},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {},
                }
            ],
        }
        with self.assertRaisesRegex(AnalysisDataError, "scatter_count"):
            analyze_payload(1801, payload, rule_overrides={"coverage_missing_warn": False})

    def test_multiplier_discrete_bg_respects_bins(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {
                        "seed_index": 1,
                        "win_x": 0.0,
                        "seed_weight": 1.0,
                        "bet": 20,
                        "total_win": 0,
                        "flags": {"has_fg": False, "has_retrigger": False},
                    },
                    "bg": {"win": 0, "scatter_count": 0, "drop_n": 0},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {
                        "multiplier_symbol": {
                            "bg": {"round_totals": [5], "round_symbol_counts": [1], "settle_values": [2.0, 8.0]},
                            "fg": {"acc_total": 0, "round_totals": [], "round_symbol_counts": [], "round_values": []},
                        }
                    },
                }
            ],
        }
        bundle = analyze_payload(
            1801,
            payload,
            rule_overrides={
                "coverage_missing_warn": False,
                "multiplier_discrete_bg_bins": [[1.0, 5.0], [6.0, 10.0]],
                "multiplier_discrete_bg_bin_min_fail": [0.6, 0.0],
            },
        )
        self.assertEqual(bundle.metric_results["board_process.multiplier_discrete_bg"].status, "fail")

    def test_1804_special_metrics_compute_when_raw_facts_exist(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1804,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {
                        "seed_index": 10,
                        "win_x": 20.0,
                        "seed_weight": 1.0,
                        "bet": 20,
                        "total_win": 400,
                        "flags": {"has_fg": True, "has_retrigger": True},
                    },
                    "bg": {"win": 100, "scatter_count": 4, "drop_n": 1, "win_symbols": [9], "win_counts": [8]},
                    "fg": {"wins": [100, 200], "actual_round_n": 2, "drop_ns": [1, 0], "win_symbols": [[9], [10]], "win_counts": [[8], [12]]},
                    "features": {
                        "mystery_box": {"triggered": True, "multiplier_x": 25, "win": 500},
                        "special_symbol": {
                            "split_triggered": True,
                            "sticky_triggered": True,
                            "special_symbol_count": 3,
                            "split_new_count": 2,
                            "sticky_symbol_count": 4,
                            "sticky_rounds_left": 5,
                        },
                        "super_scatter": {"triggered": True, "bg_trigger_type": 2, "retriggered": True},
                    },
                }
            ],
        }
        bundle = analyze_payload(1804, payload, rule_overrides={"coverage_missing_warn": False})
        self.assertEqual(bundle.metric_results["special.mystery_box_trigger"].status, "pass")
        self.assertEqual(bundle.metric_results["special.split_symbol"].status, "pass")
        self.assertEqual(bundle.metric_results["special.sticky_symbol"].status, "pass")
        self.assertEqual(bundle.metric_results["special.super_scatter"].status, "pass")

    def test_1804_special_metrics_error_without_declared_raw_facts(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1804,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {
                        "seed_index": 10,
                        "win_x": 2.0,
                        "seed_weight": 1.0,
                        "bet": 20,
                        "total_win": 40,
                        "flags": {"has_fg": False, "has_retrigger": False},
                    },
                    "bg": {"win": 40, "scatter_count": 0, "drop_n": 0, "win_symbols": [9], "win_counts": [8]},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                }
            ],
        }
        with self.assertRaises(AnalysisDataError):
            analyze_payload(1804, payload, rule_overrides={"coverage_missing_warn": False})


class ExtendedRuleBandTests(unittest.TestCase):
    def test_fg_aggregate_hit_round_uses_spin_weighted_rate(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {
                        "seed_index": 1,
                        "win_x": 2.0,
                        "seed_weight": 1.0,
                        "bet": 10,
                        "total_win": 20,
                        "flags": {"has_fg": True, "has_retrigger": False},
                    },
                    "bg": {"win": 0, "scatter_count": 4, "drop_n": 0},
                    "fg": {
                        "wins": [10, 10],
                        "actual_round_n": 2,
                        "drop_ns": [0, 0],
                        "win_symbols": [[], []],
                        "win_counts": [[], []],
                    },
                    "features": {},
                },
                {
                    "common": {
                        "seed_index": 2,
                        "win_x": 1.0,
                        "seed_weight": 1.0,
                        "bet": 10,
                        "total_win": 10,
                        "flags": {"has_fg": True, "has_retrigger": False},
                    },
                    "bg": {"win": 0, "scatter_count": 4, "drop_n": 0},
                    "fg": {
                        "wins": [10, 0, 0, 0],
                        "actual_round_n": 4,
                        "drop_ns": [0, 0, 0, 0],
                        "win_symbols": [[], [], [], []],
                        "win_counts": [[], [], [], []],
                    },
                    "features": {},
                },
            ],
        }
        bundle = analyze_payload(1801, payload, rule_overrides={"coverage_missing_warn": False})
        metric = bundle.metric_results["hit_behavior.fg_aggregate_hit_round"]
        self.assertAlmostEqual(metric.value, 0.625, places=9)

    def test_drop_chain_pattern_can_fail_on_non_monotonic_bg(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {"seed_index": 1, "win_x": 0.0, "seed_weight": 0.2, "bet": 10, "total_win": 0, "flags": {"has_fg": False, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 0, "drop_n": 0},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {},
                },
                {
                    "common": {"seed_index": 2, "win_x": 0.0, "seed_weight": 0.8, "bet": 10, "total_win": 0, "flags": {"has_fg": False, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 0, "drop_n": 1},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {},
                },
            ],
        }
        bundle = analyze_payload(1801, payload, rule_overrides={"coverage_missing_warn": False, "drop_n_max_fail": 4})
        self.assertEqual(bundle.metric_results["board_process.drop_chain_pattern"].status, "fail")

    def test_drop_distribution_reports_exact_max_drop_probability(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {"seed_index": 1, "win_x": 0.0, "seed_weight": 1.0, "bet": 10, "total_win": 0, "flags": {"has_fg": False, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 0, "drop_n": 9},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {},
                },
                {
                    "common": {"seed_index": 2, "win_x": 0.0, "seed_weight": 3.0, "bet": 10, "total_win": 0, "flags": {"has_fg": True, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 4, "drop_n": 0},
                    "fg": {"wins": [0, 0], "actual_round_n": 2, "drop_ns": [9, 0], "win_symbols": [[], []], "win_counts": [[], []]},
                    "features": {},
                },
            ],
        }
        bundle = analyze_payload(1801, payload, rule_overrides={"coverage_missing_warn": False, "drop_n_max_fail": 20})
        result = bundle.metric_results["board_process.drop_distribution"]
        exact = result.evidence_tables["drop_distribution_exact"]
        exact_keys = {(row["scope"], row["drop_n"]) for row in exact}
        for drop_n in range(10):
            self.assertIn(("bg", drop_n), exact_keys)
            self.assertIn(("fg", drop_n), exact_keys)

        from analysis.presentation import COL_VALUE, build_summary_table_row

        row_bg = build_summary_table_row("board_process.drop_distribution", result, bundle.evaluation_rules)
        self.assertIn("連消次數 9", row_bg[COL_VALUE])
        self.assertIn("BG 機率 0.25", row_bg[COL_VALUE])
        self.assertNotIn("FG 機率", row_bg[COL_VALUE])

        chain = bundle.metric_results["board_process.drop_chain_pattern"]
        row_fg = build_summary_table_row("board_process.drop_chain_pattern", chain, bundle.evaluation_rules)
        self.assertIn("連消次數 9", row_fg[COL_VALUE])
        self.assertIn("FG 機率 0.5", row_fg[COL_VALUE])
        self.assertNotIn("BG 機率", row_fg[COL_VALUE])

    def test_drop_summary_rows_use_per_scope_max_drop_n(self) -> None:
        """BG 軌跡峰值與 FG 軌跡峰值不同時，兩摘要列主數字應不同（BG 全為 0 避免桶遞減檢查干擾）。"""
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {"seed_index": 1, "win_x": 1.0, "seed_weight": 1.0, "bet": 10, "total_win": 10, "flags": {"has_fg": False, "has_retrigger": False}},
                    "bg": {"win": 10, "scatter_count": 0, "drop_n": 0, "win_symbols": [], "win_counts": []},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {},
                },
                {
                    "common": {"seed_index": 2, "win_x": 1.0, "seed_weight": 1.0, "bet": 10, "total_win": 10, "flags": {"has_fg": True, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 4, "drop_n": 0, "win_symbols": [], "win_counts": []},
                    "fg": {"wins": [0], "actual_round_n": 1, "drop_ns": [9], "win_symbols": [[]], "win_counts": [[]]},
                    "features": {},
                },
            ],
        }
        bundle = analyze_payload(1801, payload, rule_overrides={"coverage_missing_warn": False, "drop_n_max_fail": 20})
        dist = bundle.metric_results["board_process.drop_distribution"]
        chain = bundle.metric_results["board_process.drop_chain_pattern"]
        self.assertEqual(dist.value.get("max_drop_n_bg"), 0)
        self.assertEqual(dist.value.get("max_drop_n_fg"), 9)

        from analysis.presentation import COL_VALUE, build_summary_table_row

        row_bg = build_summary_table_row("board_process.drop_distribution", dist, bundle.evaluation_rules)
        row_fg = build_summary_table_row("board_process.drop_chain_pattern", chain, bundle.evaluation_rules)
        self.assertIn("連消次數 0", row_bg[COL_VALUE])
        self.assertIn("連消次數 9", row_fg[COL_VALUE])

    def test_multiplier_effectiveness_not_supported_when_no_multiplier_event(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {"seed_index": 1, "win_x": 1.0, "seed_weight": 1.0, "bet": 10, "total_win": 10, "flags": {"has_fg": False, "has_retrigger": False}},
                    "bg": {"win": 10, "scatter_count": 0, "drop_n": 0},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {"multiplier_symbol": {"bg": {"round_symbol_counts": [0], "round_totals": [0]}, "fg": {"round_symbol_counts": [], "round_totals": []}}},
                }
            ],
        }
        bundle = analyze_payload(1801, payload, rule_overrides={"coverage_missing_warn": False})
        self.assertEqual(bundle.metric_results["board_process.multiplier_effectiveness_bg"].status, "not_supported")

    def test_multiplier_effectiveness_fg_uses_per_round_win_not_session_sum(self) -> None:
        """有倍符的第一局 win=0、後續局才有贏分時，應判為浪費（舊樣本級邏輯會因 sum(wins)>0 而判有效）。"""
        bet = 20
        bg_win = 40
        wins = [0, 10]
        actual_round_n = 2
        total_win = bg_win + sum(wins)
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {
                        "seed_index": 1,
                        "win_x": total_win / bet,
                        "seed_weight": 1.0,
                        "bet": bet,
                        "total_win": total_win,
                        "flags": {"has_fg": True, "has_retrigger": False, "fg_retrigger_round_n": 0},
                    },
                    "bg": {"win": bg_win, "scatter_count": 4, "drop_n": 0, "win_symbols": [], "win_counts": []},
                    "fg": {
                        "wins": wins,
                        "actual_round_n": actual_round_n,
                        "drop_ns": [0, 0],
                        "win_symbols": [[], []],
                        "win_counts": [[], []],
                    },
                    "features": {
                        "multiplier_symbol": {
                            "bg": {"round_totals": [0], "round_symbol_counts": [0], "settle_values": []},
                            "fg": {
                                "acc_total": 0,
                                "round_totals": [0, 0],
                                "round_symbol_counts": [1, 0],
                                "round_values": [[1], []],
                            },
                        }
                    },
                }
            ],
        }
        bundle = analyze_payload(
            1801,
            payload,
            rule_overrides={"coverage_missing_warn": False},
        )
        result = bundle.metric_results["board_process.multiplier_effectiveness_fg"]
        self.assertEqual(result.status, "fail")
        val = result.value or {}
        self.assertAlmostEqual(float(val.get("effective_active_ratio", -1.0)), 0.0, places=9)
        self.assertAlmostEqual(float(val.get("wasted_active_ratio", -1.0)), 1.0, places=9)

    def test_multiplier_discrete_bg_requires_settle_values(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {"seed_index": 1, "win_x": 1.0, "seed_weight": 1.0, "bet": 10, "total_win": 10, "flags": {"has_fg": False, "has_retrigger": False}},
                    "bg": {"win": 10, "scatter_count": 0, "drop_n": 0},
                    "fg": {"wins": [], "actual_round_n": 0, "drop_ns": [], "win_symbols": [], "win_counts": []},
                    "features": {"multiplier_symbol": {"bg": {"round_totals": [2, 3], "round_symbol_counts": [1, 1]}, "fg": {"round_totals": [], "round_symbol_counts": []}}},
                }
            ],
        }
        with self.assertRaisesRegex(AnalysisDataError, "bg.settle_values"):
            analyze_payload(
                1801,
                payload,
                rule_overrides={
                    "coverage_missing_warn": False,
                    "multiplier_discrete_bg_bins": [[2, 5]],
                    "multiplier_discrete_bg_bin_min_fail": [0.0],
                    "multiplier_discrete_bg_bin_max_fail": [1.0],
                },
            )

    def test_multiplier_discrete_fg_requires_round_values(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {"seed_index": 1, "win_x": 1.0, "seed_weight": 1.0, "bet": 10, "total_win": 10, "flags": {"has_fg": True, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 4, "drop_n": 0},
                    "fg": {"wins": [10], "actual_round_n": 1, "drop_ns": [0], "win_symbols": [[]], "win_counts": [[]]},
                    "features": {"multiplier_symbol": {"bg": {"round_symbol_counts": [], "round_totals": []}, "fg": {"round_totals": [2], "round_symbol_counts": [1]}}},
                }
            ],
        }
        with self.assertRaisesRegex(AnalysisDataError, "fg.round_values"):
            analyze_payload(
                1801,
                payload,
                rule_overrides={
                    "coverage_missing_warn": False,
                    "multiplier_discrete_fg_bins": [[2, 5]],
                    "multiplier_discrete_fg_bin_min_fail": [0.0],
                    "multiplier_discrete_fg_bin_max_fail": [1.0],
                },
            )

    def test_multiplier_discrete_fg_uses_round_values(self) -> None:
        payload = {
            "schema_version": 2,
            "game_id": 1801,
            "bet_mode": 0,
            "matches": [
                {
                    "common": {"seed_index": 1, "win_x": 1.0, "seed_weight": 1.0, "bet": 10, "total_win": 10, "flags": {"has_fg": True, "has_retrigger": False}},
                    "bg": {"win": 0, "scatter_count": 4, "drop_n": 0},
                    "fg": {"wins": [10], "actual_round_n": 1, "drop_ns": [0], "win_symbols": [[]], "win_counts": [[]]},
                    "features": {"multiplier_symbol": {"bg": {"round_symbol_counts": [], "round_totals": []}, "fg": {"round_totals": [8], "round_symbol_counts": [2], "round_values": [[2, 6]]}}},
                }
            ],
        }
        bundle = analyze_payload(
            1801,
            payload,
            rule_overrides={"coverage_missing_warn": False, "multiplier_discrete_fg_bins": [[2, 5], [6, 10]]},
        )
        result = bundle.metric_results["board_process.multiplier_discrete_fg"]
        self.assertEqual(result.status, "pass")
        self.assertAlmostEqual(result.value["bin_1"], 0.5, places=9)
        self.assertAlmostEqual(result.value["bin_2"], 0.5, places=9)

class AdapterFactoryTests(unittest.TestCase):
    def test_factory_returns_expected_adapter(self) -> None:
        adapter = get_adapter(1801)
        self.assertEqual(adapter.metadata.game_id, 1801)
        self.assertTrue(adapter.capabilities().has_multiplier_symbol)


class SummaryRowsTests(unittest.TestCase):
    def test_summary_rows_use_four_display_columns(self) -> None:
        from analysis.presentation import (
            COL_CRITERIA,
            COL_DESCRIPTION,
            COL_STATUS,
            COL_VALUE,
        )

        bundle = analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=strict_rules())
        rows = bundle.summary_rows()
        self.assertTrue(rows)
        expected = {COL_DESCRIPTION, COL_CRITERIA, COL_VALUE, COL_STATUS}
        for row in rows:
            self.assertEqual(set(row.keys()), expected)

    def test_summary_sections_split_common_and_feature_analysis(self) -> None:
        from analysis.metric_sections import SECTION_COMMON, SECTION_FEATURE, metric_section_name

        bundle = analyze(1801, TESTDATA / "optimal_range_1801_fixture.json", rule_overrides=strict_rules())
        sections = bundle.summary_sections()
        self.assertEqual(list(sections.keys()), [SECTION_COMMON, SECTION_FEATURE])
        self.assertEqual(sum(len(rows) for rows in sections.values()), len(bundle.metric_results))

        common_ids = {mid for mid in bundle.metric_results if metric_section_name(mid) == SECTION_COMMON}
        feature_ids = {mid for mid in bundle.metric_results if metric_section_name(mid) == SECTION_FEATURE}
        self.assertIn("sample_quality.low_weight_filter", common_ids)
        self.assertIn("sample_quality.coverage_buckets_bg", common_ids)
        self.assertIn("sample_quality.coverage_buckets_fg", common_ids)
        self.assertIn("payout.median", common_ids)
        self.assertIn("payout.median", common_ids)
        self.assertIn("judgement.boundary_check", common_ids)
        self.assertIn("hit_behavior.bg_hit_rate", common_ids)
        self.assertIn("trigger.fg_trigger_rate", feature_ids)
        self.assertIn("hit_behavior.fg_min_hit_rounds_first_n", feature_ids)
        self.assertIn("judgement.fg_acc_total_mult_by_scatter", feature_ids)
        self.assertIn("payout.fg_segment_win_share_rounds_8_15", feature_ids)
        self.assertIn("board_process.scatter_distribution", feature_ids)
        self.assertIn("board_process.drop_distribution", feature_ids)
        self.assertIn("board_process.multiplier_discrete_bg", feature_ids)
        self.assertFalse(common_ids & feature_ids)
        self.assertEqual(common_ids | feature_ids, set(bundle.metric_results))

    def test_special_metrics_are_feature_analysis(self) -> None:
        from analysis.metric_sections import SECTION_FEATURE, metric_section_name

        bundle = analyze(1312, TESTDATA / "optimal_range_1312_synthetic.json", rule_overrides=strict_rules())
        self.assertEqual(metric_section_name("special.special_settle"), SECTION_FEATURE)
        sections = bundle.summary_sections()
        self.assertEqual(len(sections[SECTION_FEATURE]), len([mid for mid in bundle.metric_results if metric_section_name(mid) == SECTION_FEATURE]))

    def test_summary_sections_error_on_unclassified_metric(self) -> None:
        from analysis.types import AnalysisBundle, CapabilitySet, MetricResult

        bundle = AnalysisBundle(
            game_id=9999,
            schema_version=1,
            filter_threshold=0.0,
            capabilities=CapabilitySet(),
            metric_results={
                "unknown.metric": MetricResult(
                    metric_id="unknown.metric",
                    category="unknown",
                    status="pass",
                    summary_text="",
                )
            },
            summary_text="",
            evaluation_rules={"filter_threshold": 0.0},
        )
        with self.assertRaisesRegex(AnalysisConfigurationError, "unknown.metric"):
            bundle.summary_sections()

    def test_analysis_1801_report_uses_summary_sections(self) -> None:
        src = (ROOT / "analysis" / "reports" / "analysis_1801.ipynb").read_text()
        self.assertIn("config_path=CONFIG_PATH", src)
        self.assertIn("analysis/config/analysis_1801.yaml", src)
        self.assertIn("summary_sections()", src)
        self.assertIn("共同分析", src)
        self.assertIn("特色分析", src)
        self.assertNotIn("_RULE_1801", src)
        self.assertNotIn("RULE_OVERRIDES", src)

    def test_scatter_summary_orders_by_bucket_count(self) -> None:
        from analysis.presentation import COL_VALUE, build_summary_table_row
        from analysis.types import MetricResult

        result = MetricResult(
            metric_id="board_process.scatter_distribution",
            category="board_process",
            status="pass",
            summary_text="",
            value={"0": 0.7, "3(聽牌)": 0.15, "2": 0.09, "1": 0.03, "4": 0.02, "5": 0.006, "6": 0.003, "+7": 0.001},
        )
        value = build_summary_table_row("board_process.scatter_distribution", result, {"scatter_weight_sum_tolerance": 1e-6})[COL_VALUE]
        self.assertEqual(value, "0:0.7000；1:0.0300；2:0.0900；3(聽牌):0.1500；4:0.0200；5:0.0060；6:0.0030；+7:0.0010")

    def test_multiplier_effectiveness_summary_only_shows_active_effective_share(self) -> None:
        from analysis.presentation import COL_VALUE, build_summary_table_row
        from analysis.types import MetricResult

        result = MetricResult(
            metric_id="board_process.multiplier_effectiveness_bg",
            category="board_process",
            status="fail",
            summary_text="",
            value={"effective": 0.103841, "effective_active_ratio": 0.170957, "wasted_active_ratio": 0.829043},
        )
        value = build_summary_table_row("board_process.multiplier_effectiveness_bg", result, {})[COL_VALUE]
        self.assertEqual(value, "有效/(有效+無效) 0.170957")
        self.assertNotIn("有效權重比", value)
        self.assertNotIn("浪費比", value)

    def test_detail_float_formatter_uses_decimal_up_to_9_places(self) -> None:
        from analysis.presentation import format_detail_float

        self.assertEqual(format_detail_float(1e-6), "0.000001")
        self.assertEqual(format_detail_float(1.23456789123), "1.234567891")
        self.assertEqual(format_detail_float(2.0), "2")
        self.assertNotIn("e", format_detail_float(1e-6).lower())


if __name__ == "__main__":
    unittest.main()

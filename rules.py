from __future__ import annotations

from copy import deepcopy
from numbers import Real
from pathlib import Path
from typing import Any

import yaml

from .errors import AnalysisConfigurationError
from .metadata import get_game_metadata


class _UniqueKeyLoader(yaml.SafeLoader):
    pass


def _construct_unique_mapping(loader: _UniqueKeyLoader, node: yaml.nodes.MappingNode, deep: bool = False) -> dict[Any, Any]:
    loader.flatten_mapping(node)
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise AnalysisConfigurationError(f"YAML mapping 含有重複 key: {key}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping)

# Legacy/reference only. These values are intentionally not merged by build_rules().
BASE_DEFAULT_RULES: dict[str, Any] = {
    "filter_threshold": 1e-10,
    "min_kept_sample_n": 1,
    "max_dropped_weight_ratio_warn": 0.01,
    "max_dropped_weight_ratio_fail": 0.05,
    "coverage_bg_ranges": [(0.0, 0.0), (0.0, 1.0), (1.0, 5.0), (5.0, 10.0), (10.0, 50.0), (50.0, 100.0), (100.0, 500.0)],
    "coverage_fg_ranges": [(0.0, 0.0), (0.0, 1.0), (1.0, 5.0), (5.0, 10.0), (10.0, 50.0), (50.0, 100.0), (100.0, 500.0), (500.0, 1000.0), (1000.0, 10000.0)],
    "coverage_missing_warn": True,
    "median_min_fail": 0.0,
    "median_bg_only_exclude_zero_wins": False,
    "median_bg_only_min_fail": 0.0,
    "median_bg_only_max_fail": 10000.0,
    "median_fg_only_min_fail": 0.0,
    "median_fg_only_max_fail": 10000.0,
    "bg_hit_rate_min_warn": 0.20,
    "bg_hit_rate_min_fail": 0.10,
    "bg_hit_rate_max_warn": 1.0,
    "bg_hit_rate_max_fail": 1.0,
    "fg_trigger_rate_min_warn": 0.001,
    "fg_trigger_rate_min_fail": 0.0,
    "fg_trigger_rate_max_warn": 1.0,
    "fg_trigger_rate_max_fail": 1.0,
    "fg_retrigger_rate_min_warn": 0.0,
    "fg_retrigger_rate_min_fail": 0.0,
    "fg_retrigger_rate_max_warn": 1.0,
    "fg_retrigger_rate_max_fail": 1.0,
    "fg_hit_round_rate_min_warn": 0.05,
    "fg_min_hit_rounds_window": 15,
    "fg_min_hit_rounds_min_fail": 6,
    "fg_scatter_min_acc_total_mult_ge_after_4": 5.0,
    "fg_scatter_min_acc_total_mult_ge_after_5": 15.0,
    "fg_scatter_min_acc_total_mult_ge_after_6": 50.0,
    "scatter_weight_sum_tolerance": 1e-6,
    "drop_n_max_warn": 7,
    "drop_n_max_fail": 15,
    "multiplier_wasted_ratio_warn": 0.80,
    "multiplier_wasted_ratio_fail": 0.95,
    "mystery_box_zero_trigger_warn": True,
    "split_symbol_zero_trigger_warn": True,
    "sticky_symbol_zero_trigger_warn": True,
    "super_scatter_zero_trigger_warn": True,
}

PER_GAME_RULES: dict[int, dict[str, Any]] = {
    1801: {"bg_max_x": 500.0, "fg_max_x": 10000.0},
    1802: {"bg_max_x": 500.0, "fg_max_x": 10000.0},
    1803: {"bg_max_x": 500.0, "fg_max_x": 10000.0},
    1804: {"bg_max_x": 500.0, "fg_max_x": 10000.0},
}

LOW_WEIGHT_RULE_KEYS = {
    "filter_threshold",
    "min_kept_sample_n",
    "max_dropped_weight_ratio_warn",
    "max_dropped_weight_ratio_fail",
}
COMMON_REQUIRED_RULE_KEYS = {
    *LOW_WEIGHT_RULE_KEYS,
    "coverage_bg_ranges",
    "coverage_fg_ranges",
    "coverage_missing_warn",
    "median_min_fail",
    "median_bg_only_exclude_zero_wins",
    "median_bg_only_min_fail",
    "median_bg_only_max_fail",
    "median_fg_only_min_fail",
    "median_fg_only_max_fail",
    "bg_max_x",
    "fg_max_x",
    "bg_hit_rate_min_warn",
    "bg_hit_rate_min_fail",
    "bg_hit_rate_max_warn",
    "bg_hit_rate_max_fail",
}
FG_REQUIRED_RULE_KEYS = {
    "fg_trigger_rate_min_warn",
    "fg_trigger_rate_min_fail",
    "fg_trigger_rate_max_warn",
    "fg_trigger_rate_max_fail",
    "fg_hit_round_rate_min_warn",
    "fg_segment_815_win_share_min_fail",
    "fg_segment_815_win_share_max_fail",
    "fg_scatter_min_win_x_gt_after_4",
    "fg_scatter_min_win_x_gt_after_5",
    "fg_scatter_min_win_x_gt_after_6",
    "fg_min_hit_rounds_window",
    "fg_min_hit_rounds_min_fail",
}
RETRIGGER_REQUIRED_RULE_KEYS = {
    "fg_retrigger_rate_min_warn",
    "fg_retrigger_rate_min_fail",
    "fg_retrigger_rate_max_warn",
    "fg_retrigger_rate_max_fail",
}
SCATTER_REQUIRED_RULE_KEYS: set[str] = set()
DROP_REQUIRED_RULE_KEYS = {
    "drop_n_max_warn",
    "drop_n_max_fail",
}
SYMBOL_FREQUENCY_REQUIRED_RULE_KEYS: set[str] = set()
MULTIPLIER_REQUIRED_RULE_KEYS = {
    "multiplier_wasted_ratio_warn",
    "multiplier_wasted_ratio_fail",
    "multiplier_effective_share_bg_min_fail",
    "multiplier_effective_share_bg_max_fail",
    "multiplier_effective_share_fg_min_fail",
    "multiplier_effective_share_fg_max_fail",
    "multiplier_discrete_bg_bins",
    "multiplier_discrete_bg_bin_min_fail",
    "multiplier_discrete_bg_bin_max_fail",
    "multiplier_discrete_bg_outside_bins_max_fail",
    "multiplier_discrete_fg_bins",
    "multiplier_discrete_fg_bin_min_fail",
    "multiplier_discrete_fg_bin_max_fail",
    "multiplier_discrete_fg_outside_bins_max_fail",
    "fg_scatter_min_acc_total_mult_ge_after_4",
    "fg_scatter_min_acc_total_mult_ge_after_5",
    "fg_scatter_min_acc_total_mult_ge_after_6",
}
SPECIAL_REQUIRED_RULE_KEYS = {
    "mystery_box_zero_trigger_warn",
    "split_symbol_zero_trigger_warn",
    "sticky_symbol_zero_trigger_warn",
    "super_scatter_zero_trigger_warn",
}
TECHNICAL_OPTIONAL_RULE_KEYS = {
    "scatter_weight_sum_tolerance",
}

ALLOWED_RULE_KEYS = (
    COMMON_REQUIRED_RULE_KEYS
    | FG_REQUIRED_RULE_KEYS
    | RETRIGGER_REQUIRED_RULE_KEYS
    | SCATTER_REQUIRED_RULE_KEYS
    | DROP_REQUIRED_RULE_KEYS
    | SYMBOL_FREQUENCY_REQUIRED_RULE_KEYS
    | MULTIPLIER_REQUIRED_RULE_KEYS
    | SPECIAL_REQUIRED_RULE_KEYS
    | TECHNICAL_OPTIONAL_RULE_KEYS
)

BOOL_RULE_KEYS = {
    "coverage_missing_warn",
    "median_bg_only_exclude_zero_wins",
    "mystery_box_zero_trigger_warn",
    "split_symbol_zero_trigger_warn",
    "sticky_symbol_zero_trigger_warn",
    "super_scatter_zero_trigger_warn",
}
INT_RULE_KEYS = {
    "min_kept_sample_n",
    "fg_min_hit_rounds_window",
    "fg_min_hit_rounds_min_fail",
    "drop_n_max_warn",
    "drop_n_max_fail",
}
MULTIPLIER_RANGE_LIST_RULE_KEYS = {
    "multiplier_discrete_bg_bins",
    "multiplier_discrete_fg_bins",
}
COVERAGE_RANGE_LIST_RULE_KEYS = {
    "coverage_bg_ranges",
    "coverage_fg_ranges",
}
RANGE_LIST_RULE_KEYS = MULTIPLIER_RANGE_LIST_RULE_KEYS | COVERAGE_RANGE_LIST_RULE_KEYS
LIST_NUMBER_RULE_KEYS = {
    "multiplier_discrete_bg_bin_min_fail",
    "multiplier_discrete_bg_bin_max_fail",
    "multiplier_discrete_fg_bin_min_fail",
    "multiplier_discrete_fg_bin_max_fail",
}
LIST_INT_RULE_KEYS: set[str] = set()


def build_rules(
    game_id: int,
    filter_threshold: float | None = None,
    rule_overrides: dict[str, Any] | None = None,
    *,
    merge_rule_defaults: bool = False,
) -> dict[str, Any]:
    """Return a validated explicit rule snapshot.

    BASE_DEFAULT_RULES and PER_GAME_RULES are kept as legacy/reference material only.
    Analysis must be driven by explicit rule_overrides, with filter_threshold optionally
    provided through the dedicated argument.
    """

    if merge_rule_defaults:
        raise AnalysisConfigurationError(
            "merge_rule_defaults=True 已停用；分析規則必須由 rule_overrides 明確提供。"
        )
    if rule_overrides is None:
        raise AnalysisConfigurationError(
            "rule_overrides 必須明確提供；strict 分析不再套用 BASE_DEFAULT_RULES 或 PER_GAME_RULES。"
        )
    if not isinstance(rule_overrides, dict):
        raise AnalysisConfigurationError("rule_overrides 必須是 dict。")

    rules: dict[str, Any] = deepcopy(rule_overrides)
    if filter_threshold is not None:
        rules["filter_threshold"] = float(filter_threshold)
    validate_rules(game_id, rules)
    return rules


def load_rule_config(game_id: int, config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path)
    try:
        payload = yaml.load(path.read_text(), Loader=_UniqueKeyLoader)
    except OSError as exc:
        raise AnalysisConfigurationError(f"無法讀取 analysis config: {path}") from exc
    except yaml.YAMLError as exc:
        raise AnalysisConfigurationError(f"無法解析 YAML analysis config: {path}") from exc

    if not isinstance(payload, dict):
        raise AnalysisConfigurationError(f"{path} 必須是 YAML mapping。")
    unknown_top = sorted(set(payload) - {"config_version", "game_id", "common", "features"})
    if unknown_top:
        raise AnalysisConfigurationError(f"{path} 有未知 top-level key: {', '.join(str(k) for k in unknown_top)}")
    if "config_version" not in payload:
        raise AnalysisConfigurationError(f"{path} 缺少 config_version。")
    if payload["config_version"] != 1 or isinstance(payload["config_version"], bool):
        raise AnalysisConfigurationError(f"{path} config_version 必須是 1。")
    if "game_id" not in payload:
        raise AnalysisConfigurationError(f"{path} 缺少 game_id。")
    if payload["game_id"] != game_id or isinstance(payload["game_id"], bool):
        raise AnalysisConfigurationError(f"{path} game_id {payload['game_id']} 與 analyze game_id {game_id} 不一致。")
    for group in ("common", "features"):
        if group not in payload:
            raise AnalysisConfigurationError(f"{path} 缺少 {group} 設定區塊。")
        if not isinstance(payload[group], dict):
            raise AnalysisConfigurationError(f"{path} 的 {group} 必須是 mapping。")

    rules: dict[str, Any] = {}
    _flatten_config_rules(payload["common"], ("common",), rules)
    _flatten_config_rules(payload["features"], ("features",), rules)
    validate_rules(game_id, rules)
    return rules


def validate_rules(game_id: int, rules: dict[str, Any]) -> None:
    unknown = sorted(set(rules) - ALLOWED_RULE_KEYS)
    if unknown:
        raise AnalysisConfigurationError(f"未知 rule key: {', '.join(unknown)}")

    required = required_rule_keys(game_id)
    missing = sorted(k for k in required if k not in rules)
    if missing:
        raise AnalysisConfigurationError(f"缺少必要 rule key: {', '.join(missing)}")

    for key in sorted(set(rules) & BOOL_RULE_KEYS):
        if not isinstance(rules[key], bool):
            raise AnalysisConfigurationError(f"{key} 必須是 bool。")
    for key in sorted(set(rules) & INT_RULE_KEYS):
        _require_int(key, rules[key])
    if "fg_min_hit_rounds_window" in rules and int(rules["fg_min_hit_rounds_window"]) <= 0:
        raise AnalysisConfigurationError("fg_min_hit_rounds_window 必須是正整數。")
    if "fg_min_hit_rounds_min_fail" in rules and int(rules["fg_min_hit_rounds_min_fail"]) < 0:
        raise AnalysisConfigurationError("fg_min_hit_rounds_min_fail 不可小於 0。")
    if {"fg_min_hit_rounds_window", "fg_min_hit_rounds_min_fail"} <= set(rules):
        if int(rules["fg_min_hit_rounds_min_fail"]) > int(rules["fg_min_hit_rounds_window"]):
            raise AnalysisConfigurationError("fg_min_hit_rounds_min_fail 不可大於 fg_min_hit_rounds_window。")
    for key in sorted(set(rules) - BOOL_RULE_KEYS - INT_RULE_KEYS - RANGE_LIST_RULE_KEYS - LIST_NUMBER_RULE_KEYS - LIST_INT_RULE_KEYS):
        if key in TECHNICAL_OPTIONAL_RULE_KEYS or key in ALLOWED_RULE_KEYS:
            _require_number(key, rules[key])
    for key in sorted(set(rules) & LIST_INT_RULE_KEYS):
        _require_int_list(key, rules[key])
    for key in sorted(set(rules) & COVERAGE_RANGE_LIST_RULE_KEYS):
        _require_coverage_range_list(key, rules[key])
    for key in sorted(set(rules) & MULTIPLIER_RANGE_LIST_RULE_KEYS):
        _require_number_pair_list(key, rules[key])
    for scope in ("bg", "fg"):
        bins_key = f"multiplier_discrete_{scope}_bins"
        if bins_key in rules:
            bin_n = len(rules[bins_key])
            for limit_key in (
                f"multiplier_discrete_{scope}_bin_min_fail",
                f"multiplier_discrete_{scope}_bin_max_fail",
            ):
                if limit_key in rules:
                    _require_number_list(limit_key, rules[limit_key], expected_len=bin_n)
def required_rule_keys(game_id: int) -> set[str]:
    meta = get_game_metadata(game_id)
    caps = meta.capabilities
    required = set(COMMON_REQUIRED_RULE_KEYS)
    if caps.has_fg:
        required.update(FG_REQUIRED_RULE_KEYS)
    if caps.has_retrigger:
        required.update(RETRIGGER_REQUIRED_RULE_KEYS)
    if caps.has_scatter_trigger:
        required.update(SCATTER_REQUIRED_RULE_KEYS)
    if caps.has_drop_chain:
        required.update(DROP_REQUIRED_RULE_KEYS)
    if caps.has_symbol_frequency:
        required.update(SYMBOL_FREQUENCY_REQUIRED_RULE_KEYS)
    if caps.has_multiplier_symbol:
        required.update(MULTIPLIER_REQUIRED_RULE_KEYS)
    if caps.has_mystery_feature:
        required.add("mystery_box_zero_trigger_warn")
    if caps.has_split_feature:
        required.add("split_symbol_zero_trigger_warn")
    if caps.has_sticky_feature:
        required.add("sticky_symbol_zero_trigger_warn")
    if caps.has_super_scatter:
        required.add("super_scatter_zero_trigger_warn")
    return required


def _require_number(key: str, value: Any) -> None:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise AnalysisConfigurationError(f"{key} 必須是數字。")


def _require_int(key: str, value: Any) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AnalysisConfigurationError(f"{key} 必須是整數。")


def _require_number_pair_list(key: str, value: Any) -> None:
    if not isinstance(value, (list, tuple)) or not value:
        raise AnalysisConfigurationError(f"{key} 必須是非空 list。")
    for idx, item in enumerate(value, start=1):
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise AnalysisConfigurationError(f"{key} 第 {idx} 項必須是 [下限, 上限]。")
        _require_number(f"{key}[{idx}][0]", item[0])
        _require_number(f"{key}[{idx}][1]", item[1])
        if float(item[0]) > float(item[1]):
            raise AnalysisConfigurationError(f"{key} 第 {idx} 項下限不可大於上限。")


def _require_coverage_range_list(key: str, value: Any) -> None:
    if not isinstance(value, (list, tuple)) or not value:
        raise AnalysisConfigurationError(f"{key} 必須是非空 list。")
    for idx, item in enumerate(value, start=1):
        if isinstance(item, str):
            _require_plus_bucket(key, idx, item)
            continue
        if isinstance(item, (list, tuple)) and len(item) == 1 and isinstance(item[0], str):
            _require_plus_bucket(key, idx, item[0])
            continue
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise AnalysisConfigurationError(f"{key} 第 {idx} 項必須是 [下限, 上限] 或 '+N'。")
        _require_number(f"{key}[{idx}][0]", item[0])
        _require_number(f"{key}[{idx}][1]", item[1])
        if float(item[0]) > float(item[1]):
            raise AnalysisConfigurationError(f"{key} 第 {idx} 項下限不可大於上限。")


def _require_plus_bucket(key: str, idx: int, value: str) -> None:
    if not value.startswith("+"):
        raise AnalysisConfigurationError(f"{key} 第 {idx} 項開放尾桶必須寫成 '+N'。")
    try:
        float(value[1:])
    except ValueError as exc:
        raise AnalysisConfigurationError(f"{key} 第 {idx} 項開放尾桶必須寫成 '+N'。") from exc


def _require_number_list(key: str, value: Any, *, expected_len: int) -> None:
    if not isinstance(value, (list, tuple)):
        raise AnalysisConfigurationError(f"{key} 必須是 list。")
    if len(value) != expected_len:
        raise AnalysisConfigurationError(f"{key} 長度必須等於 multiplier bins 長度 {expected_len}。")
    for idx, item in enumerate(value, start=1):
        if item is None:
            continue
        _require_number(f"{key}[{idx}]", item)


def _require_int_list(key: str, value: Any) -> None:
    if not isinstance(value, (list, tuple)):
        raise AnalysisConfigurationError(f"{key} 必須是 list。")
    for idx, item in enumerate(value, start=1):
        if isinstance(item, bool) or not isinstance(item, int):
            raise AnalysisConfigurationError(f"{key}[{idx}] 必須是整數。")


def _flatten_config_rules(node: Any, path: tuple[str, ...], rules: dict[str, Any]) -> None:
    if not isinstance(node, dict):
        raise AnalysisConfigurationError(f"{'.'.join(path)} 必須是 mapping。")
    for raw_key, value in node.items():
        if not isinstance(raw_key, str):
            raise AnalysisConfigurationError(f"{'.'.join(path)} 含有非字串 key: {raw_key!r}")
        cur_path = (*path, raw_key)
        if isinstance(value, dict):
            if raw_key in ALLOWED_RULE_KEYS:
                raise AnalysisConfigurationError(f"{'.'.join(cur_path)} 是 rule key，必須直接給值，不可再分層。")
            _flatten_config_rules(value, cur_path, rules)
            continue
        if raw_key not in ALLOWED_RULE_KEYS:
            raise AnalysisConfigurationError(f"未知 rule key: {'.'.join(cur_path)}")
        if raw_key in rules:
            raise AnalysisConfigurationError(f"重複 rule key: {raw_key}（位置 {'.'.join(cur_path)}）")
        rules[raw_key] = value

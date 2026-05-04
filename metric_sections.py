from __future__ import annotations

from .errors import AnalysisConfigurationError

SECTION_COMMON = "共同分析"
SECTION_FEATURE = "特色分析"
SUMMARY_SECTION_NAMES = (SECTION_COMMON, SECTION_FEATURE)

COMMON_ANALYSIS_METRICS = {
    "sample_quality.low_weight_filter",
    "sample_quality.coverage_buckets_bg",
    "sample_quality.coverage_buckets_fg",
    "payout.median",
    "judgement.boundary_check",
    "hit_behavior.bg_hit_rate",
}

FEATURE_ANALYSIS_METRICS = {
    "trigger.fg_trigger_rate",
    "trigger.fg_retrigger_rate",
    "hit_behavior.fg_aggregate_hit_round",
    "hit_behavior.fg_min_hit_rounds_first_n",
    "payout.fg_segment_win_share_rounds_8_15",
    "judgement.fg_min_win_x_by_scatter",
    "judgement.fg_acc_total_mult_by_scatter",
    "board_process.scatter_distribution",
    "board_process.drop_distribution",
    "board_process.drop_chain_pattern",
    "board_process.multiplier_effectiveness_bg",
    "board_process.multiplier_effectiveness_fg",
    "board_process.multiplier_discrete_bg",
    "board_process.multiplier_discrete_fg",
}


def metric_section_name(metric_id: str) -> str:
    if metric_id in COMMON_ANALYSIS_METRICS:
        return SECTION_COMMON
    if metric_id in FEATURE_ANALYSIS_METRICS or metric_id.startswith("special."):
        return SECTION_FEATURE
    raise AnalysisConfigurationError(f"metric_id 尚未分類到共同分析或特色分析: {metric_id}")

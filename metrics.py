from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from .errors import AnalysisDataError
from .types import CanonicalData, CanonicalSample, MetricResult

COUNT_BUCKETS = ("8~9", "10~11", "+12")
SCATTER_BUCKETS = ("0", "1", "2", "3(聽牌)", "4", "5", "6", "+7")
DROP_BUCKETS = ("0", "1", "2", "3", "4", "5", "6", "7", "+8")

class Metric(ABC):
    metric_id: str
    category: str

    @abstractmethod
    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        raise NotImplementedError


class PlaceholderSpecialMetric(Metric):
    def __init__(self, metric_id: str, category: str, reason: str) -> None:
        self.metric_id = metric_id
        self.category = category
        self.reason = reason

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        return MetricResult(
            metric_id=self.metric_id,
            category=self.category,
            status="not_supported",
            summary_text=self.reason,
            not_supported_reason=self.reason,
        )


class LowWeightFilterMetric(Metric):
    """過濾低權重樣本: 過濾掉權重小於 threshold 的樣本，保留權重大於等於 threshold 的樣本"""
    metric_id = "sample_quality.low_weight_filter" 
    category = "sample_quality" # 這是關於樣本的分析

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        threshold = float(rules["filter_threshold"])
        dropped = [sample for sample in data.samples if sample.seed_weight < threshold]
        kept = [sample for sample in data.samples if sample.seed_weight >= threshold]
        dropped_weight = sum(sample.seed_weight for sample in dropped)
        kept_weight = sum(sample.seed_weight for sample in kept)
        total_weight = sum(sample.seed_weight for sample in data.samples)
        dropped_weight_ratio = dropped_weight / total_weight if total_weight > 0 else 0.0
        value = {
            "threshold": threshold,
            "dropped_sample_n": len(dropped),
            "kept_sample_n": len(kept),
            "dropped_weight": dropped_weight,
            "kept_weight": kept_weight,
            "total_weight": total_weight,
            "dropped_weight_ratio": dropped_weight_ratio,
        }
        failures: list[str] = []
        warnings: list[str] = []
        min_kept = int(rules["min_kept_sample_n"])
        if len(kept) < min_kept:
            failures.append(f"kept sample count {len(kept)} is below {min_kept}")
        if dropped_weight_ratio > float(rules["max_dropped_weight_ratio_fail"]):
            failures.append(f"dropped weight ratio {dropped_weight_ratio:.6f} is too high")
        elif dropped_weight_ratio > float(rules["max_dropped_weight_ratio_warn"]):
            warnings.append(f"dropped weight ratio {dropped_weight_ratio:.6f} is high")

        return checked_result(
            self.metric_id, 
            self.category,
            f"kept {len(kept)} / {len(data.samples)} samples after threshold {threshold:.1e}",
            value=value,
            evidence_tables={"weights": [value]},
            failures=failures,
            warnings=warnings,
        )


class CoverageBucketMetric(Metric):
    category = "sample_quality"

    def __init__(self, scope: str) -> None:
        self.scope = scope
        self.metric_id = f"sample_quality.coverage_buckets_{scope}"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        samples = [sample for sample in kept_samples(data, rules) if sample.has_fg == (self.scope == "fg")]
        if not samples:
            return not_supported(self.metric_id, self.category, f"no {self.scope.upper()} samples after weight filtering")
        total_weight = sum(sample.seed_weight for sample in samples)
        ranges = rules[f"coverage_{self.scope}_ranges"]
        rows: list[dict[str, Any]] = []
        missing: list[str] = []
        for raw_range in ranges:
            label = coverage_range_label(raw_range)
            bucket_samples = [
                sample for sample in samples
                if coverage_range_contains(sample.win_x, raw_range)
            ]
            weight_sum = sum(sample.seed_weight for sample in bucket_samples)
            if not bucket_samples:
                missing.append(label)
            rows.append({
                "scope": self.scope,
                "range": label,
                "sample_n": len(bucket_samples),
                "weight_sum": weight_sum,
                "weight_ratio": weight_sum / total_weight if total_weight > 0 else 0.0,
            })
        warnings = [f"missing coverage buckets: {', '.join(missing)}"] if missing and rules["coverage_missing_warn"] else []
        return checked_result(
            self.metric_id,
            self.category,
            f"computed {self.scope.upper()} win-x coverage buckets",
            value={"scope": self.scope, "missing_bucket_n": len(missing), "missing_buckets": missing},
            evidence_tables={f"coverage_buckets_{self.scope}": rows},
            warnings=warnings,
        )


class MedianMetric(Metric):
    """計算 BG、FG 的中位數，其中 BG 中位數不含 0 倍"""
    metric_id = "payout.median" # 中位數
    category = "payout" # 這是關於贏分的分析

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        samples = kept_samples(data, rules)
        if not samples:
            return not_supported(self.metric_id, self.category, "no kept samples after weight filtering")
        rows: list[dict[str, Any]] = []
        bg_only = [sample for sample in samples if not sample.has_fg]
        if rules["median_bg_only_exclude_zero_wins"]:
            bg_only = [s for s in bg_only if (s.bg.win or 0) > 0]
        fg_only = [sample for sample in samples if sample.has_fg]
        if bg_only:
            rows.append({"scope": "bg_only", "median_x": weighted_median(bg_only)})
        if fg_only:
            rows.append({"scope": "fg_only", "median_x": weighted_median(fg_only)})
        if not rows:
            return not_supported(self.metric_id, self.category, "無僅-BG 或僅-FG 樣本可計算中位倍率")

        median_min = float(rules["median_min_fail"])
        failures = [f"median contains value below {median_min:g}"] if any(row["median_x"] < median_min for row in rows) else []
        per_scope_band = {
            "bg_only": ("median_bg_only_min_fail", "median_bg_only_max_fail"),
            "fg_only": ("median_fg_only_min_fail", "median_fg_only_max_fail"),
        }
        for row in rows:
            scope = row["scope"]
            if scope not in per_scope_band:
                continue
            min_k, max_k = per_scope_band[scope]
            failures.extend(
                band_failures(
                    float(row["median_x"]),
                    rules,
                    min_fail_key=min_k,
                    max_fail_key=max_k,
                    label=f"{scope} median_x",
                )
            )
        parts = [f"{row['scope']} median_x = {row['median_x']:.6f}" for row in rows]
        return checked_result(
            self.metric_id,
            self.category,
            "; ".join(parts),
            value={row["scope"]: row["median_x"] for row in rows},
            evidence_tables={"median": rows},
            failures=failures,
        )


class BoundaryCheckMetric(Metric):
    metric_id = "judgement.boundary_check"
    category = "judgement"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        samples = kept_samples(data, rules)
        bg_max = rules["bg_max_x"]
        fg_max = rules["fg_max_x"]
        violations: list[dict[str, Any]] = []
        for sample in samples:
            if not sample.has_fg and bg_max is not None and sample.win_x > float(bg_max):
                violations.append({"scope": "bg", "seed_index": sample.seed_index, "win_x": sample.win_x})
            if sample.has_fg and fg_max is not None and sample.win_x > float(fg_max):
                violations.append({"scope": "fg", "seed_index": sample.seed_index, "win_x": sample.win_x})
        failures = [f"found {len(violations)} boundary violations"] if violations else []
        summary = "no boundary violations" if not violations else "boundary violations detected"
        return checked_result(
            self.metric_id,
            self.category,
            summary,
            value={"violation_n": len(violations), "bg_max_x": bg_max, "fg_max_x": fg_max},
            evidence_tables={"violations": violations},
            failures=failures,
        )


class BGHitRateMetric(Metric):
    metric_id = "hit_behavior.bg_hit_rate"
    category = "hit_behavior"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        samples = [sample for sample in kept_samples(data, rules) if not sample.has_fg]
        if not samples:
            return not_supported(self.metric_id, self.category, "no BG-only samples after weight filtering")
        if any(sample.bg.win is None for sample in samples):
            raise AnalysisDataError("hit_behavior.bg_hit_rate: bg.win is not available for BG-only samples")
        total_weight = sum(sample.seed_weight for sample in samples)
        hit_weight = sum(sample.seed_weight for sample in samples if (sample.bg.win or 0) > 0)
        rate = hit_weight / total_weight if total_weight > 0 else 0.0
        failures, warnings = lower_bound_issues(
            rate,
            rules,
            fail_key="bg_hit_rate_min_fail",
            warn_key="bg_hit_rate_min_warn",
            label="BG hit rate",
        )
        upper_fail, upper_warn = upper_bound_issues(
            rate,
            rules,
            fail_key="bg_hit_rate_max_fail",
            warn_key="bg_hit_rate_max_warn",
            label="BG hit rate",
        )
        failures.extend(upper_fail)
        warnings.extend(upper_warn)
        return checked_result(
            self.metric_id,
            self.category,
            f"BG-only hit rate = {rate:.6f}",
            value=rate,
            evidence_tables={"bg_hit_rate": [{"sample_n": len(samples), "hit_weight": hit_weight, "total_weight": total_weight, "hit_rate": rate}]},
            failures=failures,
            warnings=warnings,
        )


class FGTriggerMetric(Metric):
    metric_id = "trigger.fg_trigger_rate"
    category = "trigger"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_fg:
            return not_supported(self.metric_id, self.category, "game metadata does not declare FG support")
        samples = kept_samples(data, rules)
        total_weight = sum(sample.seed_weight for sample in samples)
        if total_weight <= 0:
            return not_supported(self.metric_id, self.category, "no kept samples after weight filtering")
        fg_weight = sum(sample.seed_weight for sample in samples if sample.has_fg)
        rate = fg_weight / total_weight
        failures, warnings = lower_bound_issues(
            rate,
            rules,
            fail_key="fg_trigger_rate_min_fail",
            warn_key="fg_trigger_rate_min_warn",
            label="FG trigger rate",
        )
        upper_fail, upper_warn = upper_bound_issues(
            rate,
            rules,
            fail_key="fg_trigger_rate_max_fail",
            warn_key="fg_trigger_rate_max_warn",
            label="FG trigger rate",
        )
        failures.extend(upper_fail)
        warnings.extend(upper_warn)
        return checked_result(
            self.metric_id,
            self.category,
            f"FG trigger rate = {rate:.6f}",
            value=rate,
            evidence_tables={"fg_trigger_rate": [{"total_weight": total_weight, "fg_weight": fg_weight, "fg_trigger_rate": rate}]},
            failures=failures,
            warnings=warnings,
        )


class FGRetriggerMetric(Metric):
    metric_id = "trigger.fg_retrigger_rate"
    category = "trigger"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_retrigger:
            return not_supported(self.metric_id, self.category, "game metadata does not declare retrigger support")
        samples = [sample for sample in kept_samples(data, rules) if sample.has_fg]
        fg_weight = 0.0
        retrigger_event_weight = 0.0
        for sample in samples:
            actual_round_n = sample.fg.actual_round_n or len(sample.fg.wins)
            if actual_round_n <= 0:
                continue
            retrigger_round_n = sample.fg_retrigger_round_n
            if retrigger_round_n < 0:
                raise AnalysisDataError(
                    f"trigger.fg_retrigger_rate: seed_index {sample.seed_index} fg_retrigger_round_n must be >= 0"
                )
            if retrigger_round_n > actual_round_n:
                raise AnalysisDataError(
                    f"trigger.fg_retrigger_rate: seed_index {sample.seed_index} fg_retrigger_round_n "
                    f"{retrigger_round_n} exceeds actual_round_n {actual_round_n}"
                )
            fg_weight += sample.seed_weight
            retrigger_event_weight += sample.seed_weight * retrigger_round_n

        if fg_weight <= 0:
            return not_supported(self.metric_id, self.category, "no FG samples after weight filtering")
        rate = retrigger_event_weight / fg_weight
        failures, warnings = lower_bound_issues(
            rate,
            rules,
            fail_key="fg_retrigger_rate_min_fail",
            warn_key="fg_retrigger_rate_min_warn",
            label="FG retrigger rate",
        )
        upper_failures, upper_warnings = upper_bound_issues(
            rate,
            rules,
            fail_key="fg_retrigger_rate_max_fail",
            warn_key="fg_retrigger_rate_max_warn",
            label="FG retrigger rate",
        )
        failures.extend(upper_failures)
        warnings.extend(upper_warnings)
        return checked_result(
            self.metric_id,
            self.category,
            f"FG retrigger rate = {rate:.6f}",
            value=rate,
            evidence_tables={
                "fg_retrigger_rate": [{
                    "fg_weight": fg_weight,
                    "retrigger_event_weight": retrigger_event_weight,
                    "fg_retrigger_rate": rate,
                }],
            },
            failures=failures,
            warnings=warnings,
        )


@dataclass(frozen=True)
class FgRoundBreakdown:
    samples: list[CanonicalSample]
    max_r: int
    total_kept_weight: float
    total_fg_weight: float
    aggregate_hit_rate: float
    hit_round_buckets: dict[int, float]
    per_round: list[dict[str, Any]]


def _fg_round_breakdown(data: CanonicalData, rules: dict[str, Any]) -> FgRoundBreakdown | str:
    """把所有進入 FG 的樣本，統一換算成「整段命中率、每局表現」等可直接拿去判斷的數據包"""
    
    if not data.metadata.capabilities.has_fg:
        return "遊戲元資料未宣告 FG"
    kept = kept_samples(data, rules)
    total_kept_weight = sum(sample.seed_weight for sample in kept)
    if total_kept_weight <= 0:
        return "過濾後無樣本"
    samples = [sample for sample in kept if sample.has_fg]
    if not samples:
        return "過濾後無 FG 樣本"
    spin_weight = 0.0
    spin_hit_rate_weighted = 0.0
    buckets: dict[int, float] = {}
    for sample in samples:
        actual_round_n = sample.fg.actual_round_n or len(sample.fg.wins)
        if actual_round_n > len(sample.fg.wins):
            raise AnalysisDataError(
                f"FG sample seed_index {sample.seed_index} fg.wins 長度 {len(sample.fg.wins)} "
                f"小於 actual_round_n {actual_round_n}"
            )
        if actual_round_n <= 0:
            continue
        hit_round_n = sum(1 for win in sample.fg.wins[:actual_round_n] if win > 0)
        buckets[hit_round_n] = buckets.get(hit_round_n, 0.0) + sample.seed_weight
        # spin-weighted FG hit rate:
        # sum(weight * (hit_round_n / fg_round_n)) / sum(weight)
        spin_weight += sample.seed_weight
        spin_hit_rate_weighted += sample.seed_weight * (hit_round_n / actual_round_n)
    if spin_weight <= 0:
        return "無可用 FG 回合事實"
    rate = spin_hit_rate_weighted / spin_weight
    total_fg_weight = sum(sample.seed_weight for sample in samples)
    cap = int(data.metadata.base_fg_rounds or 0)
    max_r = max(sample.fg.actual_round_n or len(sample.fg.wins) for sample in samples)
    if cap > 0:
        max_r = min(max_r, cap)
    per_round: list[dict[str, Any]] = []
    for r in range(max_r):
        tw = 0.0
        rtp_num = 0.0
        hit_w = 0.0
        for sample in samples:
            wins = sample.fg.wins
            n = sample.fg.actual_round_n or len(wins)
            if r >= n:
                continue
            bet = sample.bet or 0
            if bet <= 0:
                continue
            w = sample.seed_weight
            tw += w
            rtp_num += (float(wins[r]) / float(bet)) * w
            if wins[r] > 0:
                hit_w += w
        if tw <= 1e-30:
            continue
        rtp_r = rtp_num / tw
        rtp_contribution = rtp_num / total_kept_weight
        hr_r = hit_w / tw
        per_round.append({
            "round": r + 1,
            "weight_sum": tw,
            "round_rtp": rtp_contribution,
            "rtp_contribution": rtp_contribution,
            "round_conditional_rtp": rtp_r,
            "round_hit_rate": hr_r,
        })
    if not per_round:
        return "FG 回合資料分母為 0，無法計算逐局 RTP/命中率"

    return FgRoundBreakdown(
        samples=samples,
        max_r=max_r,
        total_kept_weight=total_kept_weight,
        total_fg_weight=total_fg_weight,
        aggregate_hit_rate=rate,
        hit_round_buckets=buckets,
        per_round=per_round,
    )


class FGAggregateHitRoundMetric(Metric):
    """FG 期間中獎率（spin-weighted：每筆FG樣本先算局內命中率，再按樣本權重平均）"""
    metric_id = "hit_behavior.fg_aggregate_hit_round" # FG 期間中獎率
    category = "hit_behavior"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        # 1. 計算 FG 期間中獎率
        br = _fg_round_breakdown(data, rules) 
        # [檢查] 如果 FG 回合資料分拆結果是字串，則返回不支援
        if isinstance(br, str):
            return not_supported(self.metric_id, self.category, br)
        
        # 2. 排序整理資料(FG 中獎回合數, FG 權重總和, 權重比)
        rows = [
            {
                "hit_round_n": hit_round_n, # FG 中獎回合數
                "weight_sum": weight_sum, # FG 權重總和
                "weight_ratio": weight_sum / br.total_fg_weight if br.total_fg_weight > 0 else 0.0, # 權重比
            }
            for hit_round_n, weight_sum in sorted(br.hit_round_buckets.items())
        ]

        # 3. 判定是否達到設定門檻
        failures, warnings = lower_bound_issues(
            br.aggregate_hit_rate, # FG 期間中獎率
            rules, # 規則
            fail_key=None, # 失敗(無)
            warn_key="fg_hit_round_rate_min_warn", # 警告
            label="FG spin-weighted hit rate", # 標籤
        )

        # 4. 返回結果
        return checked_result(
            self.metric_id,
            self.category,
            f"FG spin-weighted hit rate = {br.aggregate_hit_rate:.6f}",
            value=br.aggregate_hit_rate,
            evidence_tables={"fg_hit_round_distribution": rows},
            failures=failures,
            warnings=warnings,
        )


class FGMinHitRoundsFirstNMetric(Metric):
    metric_id = "hit_behavior.fg_min_hit_rounds_first_n"
    category = "hit_behavior"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_fg:
            return not_supported(self.metric_id, self.category, "遊戲元資料未宣告 FG")
        samples = [sample for sample in kept_samples(data, rules) if sample.has_fg]
        if not samples:
            return not_supported(self.metric_id, self.category, "過濾後無 FG 樣本")

        window = int(rules["fg_min_hit_rounds_window"])
        threshold = int(rules["fg_min_hit_rounds_min_fail"])
        rows: list[dict[str, Any]] = []
        failures: list[str] = []
        failed_sample_n = 0
        failed_weight = 0.0
        min_hit_round_n: int | None = None
        failed_seed_preview: list[int] = []

        for sample in samples:
            wins = sample.fg.wins
            actual_round_n = sample.fg.actual_round_n or len(wins)
            if actual_round_n <= 0 or not wins:
                raise AnalysisDataError(
                    f"{self.metric_id}: FG sample seed_index {sample.seed_index} 缺少 fg.wins"
                )
            checked_round_n = min(window, actual_round_n)
            if len(wins) < checked_round_n:
                raise AnalysisDataError(
                    f"{self.metric_id}: FG sample seed_index {sample.seed_index} fg.wins 長度 {len(wins)} "
                    f"不足以檢查前 {checked_round_n} 局"
                )

            hit_round_n = sum(1 for win in wins[:checked_round_n] if win > 0)
            min_hit_round_n = hit_round_n if min_hit_round_n is None else min(min_hit_round_n, hit_round_n)
            passed = hit_round_n >= threshold
            if not passed:
                failed_sample_n += 1
                failed_weight += sample.seed_weight
                if len(failed_seed_preview) < 10:
                    failed_seed_preview.append(sample.seed_index)
            rows.append(
                {
                    "seed_index": sample.seed_index,
                    "actual_round_n": actual_round_n,
                    "checked_round_n": checked_round_n,
                    "hit_round_n": hit_round_n,
                    "threshold": threshold,
                    "passed": passed,
                    "weight": sample.seed_weight,
                }
            )

        if failed_sample_n:
            preview = ", ".join(str(seed) for seed in failed_seed_preview)
            failures.append(
                f"{failed_sample_n} 筆 FG 樣本前 {window} 局命中局數未達 {threshold}；"
                f"失敗權重 {failed_weight:.12g}；seed preview: {preview}"
            )

        return checked_result(
            self.metric_id,
            self.category,
            f"FG 前 {window} 局至少命中 {threshold} 局",
            value={
                "window": window,
                "threshold": threshold,
                "sample_n": len(samples),
                "failed_sample_n": failed_sample_n,
                "failed_weight": failed_weight,
                "min_hit_round_n": min_hit_round_n,
            },
            evidence_tables={"fg_min_hit_rounds_first_n": rows},
            failures=failures,
        )


class FGSegmentWinShare815Metric(Metric):
    """FG 第 8~15 局贏分加權加總占整段 FG 贏分加權加總的比例（原始贏分，非 RTP 貢獻）。"""

    metric_id = "payout.fg_segment_win_share_rounds_8_15"
    category = "payout"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_fg:
            return not_supported(self.metric_id, self.category, "遊戲元資料未宣告 FG")
        samples = [sample for sample in kept_samples(data, rules) if sample.has_fg]
        if not samples:
            return not_supported(self.metric_id, self.category, "過濾後無進 FG 樣本")

        weighted_seg = 0.0
        weighted_total = 0.0
        fg_sample_n = 0
        for sample in samples:
            wins = sample.fg.wins
            n = sample.fg.actual_round_n or len(wins)
            if n > len(wins):
                raise AnalysisDataError(
                    f"{self.metric_id}: seed_index {sample.seed_index} fg.wins 長度 {len(wins)} 小於 actual_round_n {n}"
                )
            if n <= 0:
                continue
            fg_sample_n += 1
            w = sample.seed_weight
            total_win = sum(float(wins[i]) for i in range(min(n, len(wins))))
            seg_win = sum(float(wins[i]) for i in range(7, min(15, n)) if i < len(wins))
            weighted_total += w * total_win
            weighted_seg += w * seg_win

        if weighted_total <= 1e-30:
            return not_supported(self.metric_id, self.category, "FG 總贏分加權為 0，無法計算 8~15 局占比")

        ratio = weighted_seg / weighted_total
        failures = band_failures(
            ratio,
            rules,
            min_fail_key="fg_segment_815_win_share_min_fail",
            max_fail_key="fg_segment_815_win_share_max_fail",
            label="FG 第 8~15 局贏分占總 FG 贏分比",
        )

        return checked_result(
            self.metric_id,
            self.category,
            f"FG 8~15 局贏分占比 = {ratio:.6f}",
            value=ratio,
            evidence_tables={
                "fg_segment_815_win_share": [
                    {
                        "rounds": "8-15",
                        "weighted_segment_win": weighted_seg,
                        "weighted_total_fg_win": weighted_total,
                        "win_share_ratio": ratio,
                        "fg_sample_n": fg_sample_n,
                    }
                ]
            },
            failures=failures,
        )


class ScatterDistributionMetric(Metric):
    metric_id = "board_process.scatter_distribution"
    category = "board_process"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_scatter_trigger:
            return not_supported(self.metric_id, self.category, "game metadata does not declare scatter trigger support")
        samples = kept_samples(data, rules)
        if any(sample.bg.scatter_count is None for sample in samples):
            raise AnalysisDataError("board_process.scatter_distribution: scatter_count is not available for all kept samples")
        total_weight = sum(sample.seed_weight for sample in samples)
        if total_weight <= 0:
            return not_supported(self.metric_id, self.category, "no kept samples after weight filtering")
        rows = []
        for bucket in SCATTER_BUCKETS:
            sample_n = 0
            weight_sum = 0.0
            for sample in samples:
                if scatter_bucket(sample.bg.scatter_count or 0) != bucket:
                    continue
                sample_n += 1
                weight_sum += sample.seed_weight
            rows.append({
                "scatter_bucket": bucket,
                "sample_n": sample_n,
                "weight_sum": weight_sum,
                "weight_ratio": weight_sum / total_weight,
            })

        failures: list[str] = []
        warnings: list[str] = []
        ratio_sum = sum(row["weight_ratio"] for row in rows)
        tolerance = float(rules.get("scatter_weight_sum_tolerance", 1e-6))
        if abs(ratio_sum - 1.0) > tolerance:
            failures.append(f"scatter distribution ratio sum {ratio_sum:.6f} is not 1")
        return checked_result(
            self.metric_id,
            self.category,
            "computed scatter distribution on kept samples",
            value={row["scatter_bucket"]: row["weight_ratio"] for row in rows},
            evidence_tables={"scatter_distribution": rows},
            failures=failures,
            warnings=warnings,
        )


class DropDistributionMetric(Metric):
    metric_id = "board_process.drop_distribution"
    category = "board_process"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_drop_chain:
            return not_supported(self.metric_id, self.category, "game metadata does not declare drop-chain support")
        samples = kept_samples(data, rules)
        if not samples:
            return not_supported(self.metric_id, self.category, "no kept samples after weight filtering")
        if any(sample.bg.drop_n is None for sample in samples):
            raise AnalysisDataError("board_process.drop_distribution: BG drop_n is not available for all kept samples")

        rows: list[dict[str, Any]] = []
        exact_rows: list[dict[str, Any]] = []
        failures: list[str] = []
        warnings: list[str] = []
        bg_total_weight = sum(sample.seed_weight for sample in samples)
        bg_bucket_weights = {bucket: 0.0 for bucket in DROP_BUCKETS}
        bg_exact_weights: dict[int, float] = {}
        fg_exact_weights: dict[int, float] = {}
        all_drop_ns: list[int] = []
        fg_round_weight = 0.0
        fg_bucket_weights = {bucket: 0.0 for bucket in DROP_BUCKETS}
        for sample in samples:
            bg_drop_n = sample.bg.drop_n or 0
            all_drop_ns.append(bg_drop_n)
            bg_bucket_weights[drop_bucket(bg_drop_n)] += sample.seed_weight
            bg_exact_weights[bg_drop_n] = bg_exact_weights.get(bg_drop_n, 0.0) + sample.seed_weight
            for drop_n in sample.fg.drop_ns:
                all_drop_ns.append(drop_n)
                fg_round_weight += sample.seed_weight
                fg_bucket_weights[drop_bucket(drop_n)] += sample.seed_weight
                fg_exact_weights[drop_n] = fg_exact_weights.get(drop_n, 0.0) + sample.seed_weight

        max_drop_global = max(all_drop_ns) if all_drop_ns else 0
        max_drop_bg = max(bg_exact_weights.keys()) if bg_exact_weights else 0
        max_drop_fg = max(fg_exact_weights.keys()) if fg_exact_weights else 0
        max_drop = max(max_drop_bg, max_drop_fg)
        for bucket in DROP_BUCKETS:
            weight_sum = bg_bucket_weights[bucket]
            rows.append({"scope": "bg", "drop_bucket": bucket, "weight_sum": weight_sum, "weight_ratio": weight_sum / bg_total_weight if bg_total_weight > 0 else 0.0})

        if fg_round_weight > 0:
            for bucket in DROP_BUCKETS:
                rows.append({"scope": "fg", "drop_bucket": bucket, "weight_sum": fg_bucket_weights[bucket], "weight_ratio": fg_bucket_weights[bucket] / fg_round_weight})
        for drop_n in range(max_drop_global + 1):
            if bg_total_weight > 0:
                weight_sum = bg_exact_weights.get(drop_n, 0.0)
                exact_rows.append({"scope": "bg", "drop_n": drop_n, "weight_sum": weight_sum, "weight_ratio": weight_sum / bg_total_weight})
            if fg_round_weight > 0:
                weight_sum = fg_exact_weights.get(drop_n, 0.0)
                exact_rows.append({"scope": "fg", "drop_n": drop_n, "weight_sum": weight_sum, "weight_ratio": weight_sum / fg_round_weight})

        warn_max = int(rules["drop_n_max_warn"])
        fail_max = int(rules["drop_n_max_fail"])
        max_drop_ratios: dict[str, float] = {}
        if bg_total_weight > 0:
            max_drop_ratios["bg"] = bg_exact_weights.get(max_drop_bg, 0.0) / bg_total_weight
        if fg_round_weight > 0:
            max_drop_ratios["fg"] = fg_exact_weights.get(max_drop_fg, 0.0) / fg_round_weight
        if max_drop > fail_max:
            failures.append(f"drop count {max_drop} exceeds fail max {fail_max}")
        elif max_drop > warn_max:
            warnings.append(f"drop count {max_drop} exceeds warn max {warn_max}")
        # BG：0/1/2/3/4/+5 機率需遞減
        bg_seq = [next((r["weight_ratio"] for r in rows if r["scope"] == "bg" and r["drop_bucket"] == b), 0.0) for b in ("0", "1", "2", "3", "4", "5", "6", "7", "+8")]
        for i in range(len(bg_seq) - 1):
            if bg_seq[i] + 1e-12 < bg_seq[i + 1]:
                failures.append(f"BG drop bucket ratio is not non-increasing at {i}->{i + 1}")
                break
        # FG：每局 0/1/2/3/4/+5 機率需遞減（僅檢查該局有樣本的回合）
        per_round: list[dict[str, float]] = []
        for r in range(max((sample.fg.actual_round_n or len(sample.fg.drop_ns)) for sample in samples)):
            den = 0.0
            bucket_w = {bucket: 0.0 for bucket in DROP_BUCKETS}
            for sample in samples:
                n = sample.fg.actual_round_n or len(sample.fg.drop_ns)
                if r >= n:
                    continue
                den += sample.seed_weight
                drop_n = sample.fg.drop_ns[r] if r < len(sample.fg.drop_ns) else 0
                bucket_w[drop_bucket(drop_n)] += sample.seed_weight
            if den <= 0:
                continue
            row = {"round": float(r + 1)}
            for bucket in DROP_BUCKETS:
                row[bucket] = bucket_w[bucket] / den
            per_round.append(row)
            seq = [row[b] for b in ("0", "1", "2", "3", "4", "5", "6", "7", "+8")]
            for i in range(len(seq) - 1):
                if seq[i] + 1e-12 < seq[i + 1]:
                    failures.append(f"FG round {r + 1} drop bucket ratio is not non-increasing at {i}->{i + 1}")
                    break
            if (sample_max := max((sample.fg.drop_ns[r] if r < len(sample.fg.drop_ns) else 0) for sample in samples if r < (sample.fg.actual_round_n or len(sample.fg.drop_ns)))) > fail_max:
                failures.append(f"FG round {r + 1} drop count {sample_max} exceeds fail max {fail_max}")
        return checked_result(
            self.metric_id,
            self.category,
            "computed BG/FG drop distribution",
            value={
                "max_drop_n": max_drop,
                "max_drop_n_bg": max_drop_bg,
                "max_drop_n_fg": max_drop_fg,
                "fg_round_n": len(per_round),
                "max_drop_ratios": max_drop_ratios,
            },
            evidence_tables={"drop_distribution": rows, "drop_distribution_exact": exact_rows, "fg_drop_matrix": per_round},
            failures=failures,
            warnings=warnings,
        )


class DropDistributionMetricAlias(DropDistributionMetric):
    """重用掉落分析邏輯，提供額外摘要列 ID（對應分析內容中的獨立檢查項）。"""

    def __init__(self, metric_id: str) -> None:
        self.metric_id = metric_id
        self.category = "board_process"


def _multiplier_effectiveness_bg_event_weights(sample: CanonicalSample) -> tuple[float, float]:
    """有效/無效權重：每個有倍符的 BG 回合各計一次 seed_weight；僅有整段 bg.win 時每段重複同判斷。"""
    mult = feature_dict(sample, "multiplier_symbol")
    bg = mult.get("bg") if isinstance(mult.get("bg"), dict) else {}
    raw_counts = bg.get("round_symbol_counts") or []
    if not isinstance(raw_counts, (list, tuple)) or not raw_counts:
        return (0.0, 0.0)
    win_ok = (sample.bg.win or 0) > 0
    w = float(sample.seed_weight)
    eff = 0.0
    wast = 0.0
    for c in raw_counts:
        if int(c) <= 0:
            continue
        if win_ok:
            eff += w
        else:
            wast += w
    return (eff, wast)


def _multiplier_effectiveness_fg_event_weights(sample: CanonicalSample) -> tuple[float, float]:
    """有效/無效權重：每個 round_symbol_counts[i]>0 的回合各計一次 seed_weight，對齊該局 fg.wins[i]。"""
    mult = feature_dict(sample, "multiplier_symbol")
    fg_m = mult.get("fg") if isinstance(mult.get("fg"), dict) else {}
    raw_counts = fg_m.get("round_symbol_counts") or []
    if not isinstance(raw_counts, (list, tuple)) or not raw_counts:
        return (0.0, 0.0)
    wins = sample.fg.wins
    w = float(sample.seed_weight)
    eff = 0.0
    wast = 0.0
    for i, c in enumerate(raw_counts):
        if int(c) <= 0:
            continue
        win_i = int(wins[i]) if i < len(wins) else 0
        if win_i > 0:
            eff += w
        else:
            wast += w
    return (eff, wast)


class MultiplierEffectivenessMetric(Metric):
    category = "board_process"

    def __init__(self, scope: str) -> None:
        self.scope = scope
        self.metric_id = f"board_process.multiplier_effectiveness_{scope}"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_multiplier_symbol:
            return not_supported(self.metric_id, self.category, "game metadata does not declare multiplier symbols")
        samples = kept_samples(data, rules)
        if self.scope == "bg":
            total_weight = sum(sample.seed_weight for sample in samples)
            effective_weight = 0.0
            wasted_weight = 0.0
            for sample in samples:
                eff, wast = _multiplier_effectiveness_bg_event_weights(sample)
                if eff <= 0 and wast <= 0:
                    continue
                effective_weight += eff
                wasted_weight += wast
        else:
            fg_samples = [sample for sample in samples if sample.has_fg]
            total_weight = sum(sample.seed_weight for sample in fg_samples)
            effective_weight = 0.0
            wasted_weight = 0.0
            for sample in fg_samples:
                eff, wast = _multiplier_effectiveness_fg_event_weights(sample)
                if eff <= 0 and wast <= 0:
                    continue
                effective_weight += eff
                wasted_weight += wast
        if total_weight <= 0:
            return not_supported(self.metric_id, self.category, f"no {self.scope.upper()} samples after weight filtering")
        active_weight = effective_weight + wasted_weight
        if active_weight <= 0:
            return not_supported(self.metric_id, self.category, f"no {self.scope.upper()} multiplier events after weight filtering")
        wasted_active_ratio = wasted_weight / active_weight if active_weight > 0 else 0.0
        effective_active_ratio = effective_weight / active_weight if active_weight > 0 else 0.0
        rows = [
            {"bucket": "effective", "weight_sum": effective_weight, "weight_ratio": effective_weight / total_weight},
            {"bucket": "wasted", "weight_sum": wasted_weight, "weight_ratio": wasted_weight / total_weight},
            {"bucket": "wasted_active_ratio", "weight_sum": wasted_weight, "weight_ratio": wasted_active_ratio},
            {"bucket": "effective_active_ratio", "weight_sum": effective_weight, "weight_ratio": effective_active_ratio},
        ]
        failures, warnings = upper_bound_issues(
            wasted_active_ratio,
            rules,
            fail_key="multiplier_wasted_ratio_fail",
            warn_key="multiplier_wasted_ratio_warn",
            label=f"{self.scope.upper()} multiplier wasted ratio",
        )
        if self.scope == "bg":
            failures.extend(
                band_failures(
                    effective_active_ratio,
                    rules,
                    min_fail_key="multiplier_effective_share_bg_min_fail",
                    max_fail_key="multiplier_effective_share_bg_max_fail",
                    label="BG multiplier effective share",
                )
            )
        else:
            failures.extend(
                band_failures(
                    effective_active_ratio,
                    rules,
                    min_fail_key="multiplier_effective_share_fg_min_fail",
                    max_fail_key="multiplier_effective_share_fg_max_fail",
                    label="FG multiplier effective share",
                )
            )
        summary = (
            f"computed {self.scope.upper()} multiplier effectiveness weights "
            "(per multiplier round event, each event weighted by seed_weight; "
            "effective/wasted weight_ratio vs total sample weight may exceed 1)"
        )
        return checked_result(
            self.metric_id,
            self.category,
            summary,
            value={row["bucket"]: row["weight_ratio"] for row in rows},
            evidence_tables={f"multiplier_effectiveness_{self.scope}": rows},
            failures=failures,
            warnings=warnings,
        )


def _weighted_multiplier_values_bg(sample: CanonicalSample) -> list[tuple[float, float]]:
    mult = feature_dict(sample, "multiplier_symbol")
    vals = (mult.get("bg") or {}).get("settle_values") if isinstance(mult.get("bg"), dict) else None
    if not vals or not isinstance(vals, (list, tuple)):
        return []
    flat: list[float] = []
    for x in vals:
        try:
            flat.append(float(x))
        except (TypeError, ValueError):
            continue
    if not flat:
        return []
    w = sample.seed_weight / len(flat)
    return [(v, w) for v in flat]


def _weighted_multiplier_values_fg(sample: CanonicalSample) -> list[tuple[float, float]]:
    mult = feature_dict(sample, "multiplier_symbol")
    fg = mult.get("fg") if isinstance(mult.get("fg"), dict) else {}
    round_values = fg.get("round_values") or []
    flat: list[float] = []
    if isinstance(round_values, (list, tuple)):
        for lst in round_values:
            if not isinstance(lst, (list, tuple)):
                continue
            for x in lst:
                try:
                    flat.append(float(x))
                except (TypeError, ValueError):
                    continue
    if not flat:
        return []
    w = sample.seed_weight / len(flat)
    return [(v, w) for v in flat]


class MultiplierDiscreteDistributionMetric(Metric):
    """依 rule 中的區間加權統計倍數符號結算值；可選每區間 min/max fail 比例。"""

    category = "board_process"

    def __init__(self, scope: str) -> None:
        self.scope = scope
        self.metric_id = f"board_process.multiplier_discrete_{scope}"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_multiplier_symbol:
            return not_supported(self.metric_id, self.category, "遊戲元資料未宣告倍數符號")
        bins_key = f"multiplier_discrete_{self.scope}_bins"
        raw_bins = rules[bins_key]
        pairs: list[tuple[float, float]] = []
        for item in raw_bins:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise AnalysisDataError(f"{self.metric_id}: {bins_key} 每項須為長度 2 的 [下限, 上限]")
            try:
                pairs.append((float(item[0]), float(item[1])))
            except (TypeError, ValueError):
                raise AnalysisDataError(f"{self.metric_id}: {bins_key} 上下限須為數字")
        samples = kept_samples(data, rules)
        weighted: list[tuple[float, float]] = []
        missing_required_values = False
        if self.scope == "bg":
            for sample in samples:
                bg = feature_dict(sample, "multiplier_symbol").get("bg")
                settle_values = bg.get("settle_values") if isinstance(bg, dict) else None
                if feature_bg_symbol_counts(sample) > 0 and not settle_values:
                    missing_required_values = True
                weighted.extend(_weighted_multiplier_values_bg(sample))
        else:
            for sample in samples:
                if not sample.has_fg:
                    continue
                fg = feature_dict(sample, "multiplier_symbol").get("fg")
                round_values = fg.get("round_values") if isinstance(fg, dict) else None
                if feature_fg_symbol_counts(sample) > 0 and not round_values:
                    missing_required_values = True
                weighted.extend(_weighted_multiplier_values_fg(sample))
        if missing_required_values:
            required = "bg.settle_values" if self.scope == "bg" else "fg.round_values"
            raise AnalysisDataError(
                f"{self.metric_id}: 倍數區間統計需要 features.multiplier_symbol.{required}；不使用 round_totals 近似結算值"
            )
        if not weighted:
            required = "bg.settle_values" if self.scope == "bg" else "fg.round_values"
            return not_supported(self.metric_id, self.category, f"過濾後樣本無可讀的 features.multiplier_symbol.{required}")

        bin_w = [0.0] * len(pairs)
        outside_w = 0.0
        for val, w in weighted:
            placed = False
            for i, (lo, hi) in enumerate(pairs):
                if lo <= val <= hi:
                    bin_w[i] += w
                    placed = True
                    break
            if not placed:
                outside_w += w
        total_w = sum(bin_w) + outside_w
        if total_w <= 0:
            return not_supported(self.metric_id, self.category, "倍數結算加權總和為 0")
        ratios = [b / total_w for b in bin_w]
        outside_r = outside_w / total_w

        failures: list[str] = []
        min_list = rules[f"multiplier_discrete_{self.scope}_bin_min_fail"]
        max_list = rules[f"multiplier_discrete_{self.scope}_bin_max_fail"]
        if isinstance(min_list, (list, tuple)) and len(min_list) == len(pairs):
            for i, m in enumerate(min_list):
                if m is None:
                    continue
                if ratios[i] < float(m) - 1e-12:
                    failures.append(f"區間 {i + 1} [{pairs[i][0]:g},{pairs[i][1]:g}] 加權比 {ratios[i]:.6f} 低於下限 {float(m):g}")
        if isinstance(max_list, (list, tuple)) and len(max_list) == len(pairs):
            for i, m in enumerate(max_list):
                if m is None:
                    continue
                if ratios[i] > float(m) + 1e-12:
                    failures.append(f"區間 {i + 1} [{pairs[i][0]:g},{pairs[i][1]:g}] 加權比 {ratios[i]:.6f} 高於上限 {float(m):g}")
        ouf = rules[f"multiplier_discrete_{self.scope}_outside_bins_max_fail"]
        if ouf is not None and outside_r > float(ouf) + 1e-12:
            failures.append(f"未落入任一區間的加權比 {outside_r:.6f} 高於上限 {float(ouf):g}")

        value: dict[str, Any] = {f"bin_{i + 1}": ratios[i] for i in range(len(pairs))}
        if outside_w > 0:
            value["outside_bins"] = outside_r
        ev_bins = [
            {"bin": i + 1, "lo": pairs[i][0], "hi": pairs[i][1], "weight_ratio": ratios[i]} for i in range(len(pairs))
        ]
        if outside_w > 0:
            ev_bins.append({"bin": "outside", "weight_ratio": outside_r})
        return checked_result(
            self.metric_id,
            self.category,
            f"{self.scope.upper()} 離散倍數區間加權比",
            value=value,
            evidence_tables={f"multiplier_discrete_{self.scope}": ev_bins},
            failures=failures,
        )


class MysteryBoxTriggerMetric(Metric):
    metric_id = "special.mystery_box_trigger"
    category = "trigger"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_mystery_feature:
            return not_supported(self.metric_id, self.category, "game metadata does not declare mystery box support")
        samples = kept_samples(data, rules)
        if not has_feature(samples, "mystery_box"):
            raise AnalysisDataError("special.mystery_box_trigger: mystery_box raw facts are not available in analyzer JSON")
        total_weight = sum(sample.seed_weight for sample in samples)
        if total_weight <= 0:
            return not_supported(self.metric_id, self.category, "no kept samples after weight filtering")
        trigger_weight = sum(sample.seed_weight for sample in samples if mystery_box_triggered(sample))
        rate = trigger_weight / total_weight
        warnings = zero_trigger_warnings(rate, rules, "mystery_box_zero_trigger_warn", "mystery box")
        return checked_result(
            self.metric_id,
            self.category,
            f"mystery box trigger rate = {rate:.6f}",
            value=rate,
            evidence_tables={"mystery_box_trigger": [{"total_weight": total_weight, "trigger_weight": trigger_weight, "trigger_rate": rate}]},
            warnings=warnings,
        )


class MysteryBoxMultiplierMetric(Metric):
    metric_id = "special.mystery_box_multiplier"
    category = "board_process"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_mystery_feature:
            return not_supported(self.metric_id, self.category, "game metadata does not declare mystery box support")
        samples = kept_samples(data, rules)
        if not has_feature(samples, "mystery_box"):
            raise AnalysisDataError("special.mystery_box_multiplier: mystery_box raw facts are not available in analyzer JSON")
        rows: list[dict[str, Any]] = []
        total_trigger_weight = 0.0
        weighted_multiplier = 0.0
        for sample in samples:
            if not mystery_box_triggered(sample):
                continue
            facts = feature_dict(sample, "mystery_box")
            multiplier = feature_number(facts, "multiplier_x", "multiplier", "MysteryBoxsMulti")
            win = feature_number(facts, "win", "MysteryBoxsWin")
            total_trigger_weight += sample.seed_weight
            weighted_multiplier += multiplier * sample.seed_weight
            rows.append({"seed_index": sample.seed_index, "weight": sample.seed_weight, "multiplier_x": multiplier, "win": win})
        warnings = zero_trigger_warnings(0.0, rules, "mystery_box_zero_trigger_warn", "mystery box") if total_trigger_weight <= 0 else []
        avg_multiplier = weighted_multiplier / total_trigger_weight if total_trigger_weight > 0 else 0.0
        return checked_result(
            self.metric_id,
            self.category,
            f"mystery box average multiplier = {avg_multiplier:.6f}",
            value={"trigger_weight": total_trigger_weight, "avg_multiplier_x": avg_multiplier},
            evidence_tables={"mystery_box_multiplier": rows},
            warnings=warnings,
        )


class SplitSymbolMetric(Metric):
    metric_id = "special.split_symbol"
    category = "board_process"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_split_feature:
            return not_supported(self.metric_id, self.category, "game metadata does not declare split-symbol support")
        return special_symbol_rate_result(
            metric_id=self.metric_id,
            category=self.category,
            samples=kept_samples(data, rules),
            rules=rules,
            trigger_key="split_triggered",
            count_key="split_new_count",
            warn_rule_key="split_symbol_zero_trigger_warn",
            label="split symbol",
        )


class StickySymbolMetric(Metric):
    metric_id = "special.sticky_symbol"
    category = "board_process"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_sticky_feature:
            return not_supported(self.metric_id, self.category, "game metadata does not declare sticky-symbol support")
        return special_symbol_rate_result(
            metric_id=self.metric_id,
            category=self.category,
            samples=kept_samples(data, rules),
            rules=rules,
            trigger_key="sticky_triggered",
            count_key="sticky_symbol_count",
            warn_rule_key="sticky_symbol_zero_trigger_warn",
            label="sticky symbol",
        )


class SuperScatterMetric(Metric):
    metric_id = "special.super_scatter"
    category = "trigger"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_super_scatter:
            return not_supported(self.metric_id, self.category, "game metadata does not declare super scatter support")
        samples = kept_samples(data, rules)
        if not has_feature(samples, "super_scatter"):
            raise AnalysisDataError("special.super_scatter: super_scatter raw facts are not available in analyzer JSON")
        total_weight = sum(sample.seed_weight for sample in samples)
        if total_weight <= 0:
            return not_supported(self.metric_id, self.category, "no kept samples after weight filtering")
        trigger_weight = sum(sample.seed_weight for sample in samples if feature_bool(feature_dict(sample, "super_scatter"), "triggered", "is_super_scatter"))
        retrigger_weight = sum(sample.seed_weight for sample in samples if feature_bool(feature_dict(sample, "super_scatter"), "retriggered"))
        rate = trigger_weight / total_weight
        warnings = zero_trigger_warnings(rate, rules, "super_scatter_zero_trigger_warn", "super scatter")
        return checked_result(
            self.metric_id,
            self.category,
            f"super scatter trigger rate = {rate:.6f}",
            value={"trigger_rate": rate, "retrigger_weight": retrigger_weight},
            evidence_tables={"super_scatter": [{"total_weight": total_weight, "trigger_weight": trigger_weight, "trigger_rate": rate, "retrigger_weight": retrigger_weight}]},
            warnings=warnings,
        )


class FgMinWinXByScatterMetric(Metric):
    metric_id = "judgement.fg_min_win_x_by_scatter"
    category = "judgement"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        keys = {4: "fg_scatter_min_win_x_gt_after_4", 5: "fg_scatter_min_win_x_gt_after_5", 6: "fg_scatter_min_win_x_gt_after_6"}
        thresholds: dict[int, float | None] = {n: rules[k] for n, k in keys.items()}
        samples = [s for s in kept_samples(data, rules) if s.has_fg]
        if not samples:
            return not_supported(self.metric_id, self.category, "過濾後無進 FG 樣本")
        failures: list[str] = []
        evidence: list[dict[str, Any]] = []
        for n, th in thresholds.items():
            if th is None:
                continue
            group = [s for s in samples if (s.bg.scatter_count or 0) == n]
            if not group:
                evidence.append({"scatter_n": n, "min_win_x": None, "threshold_gt": float(th), "note": "無樣本"})
                continue
            min_x = min(s.win_x for s in group)
            evidence.append({"scatter_n": n, "min_win_x": min_x, "threshold_gt": float(th), "sample_n": len(group)})
            if min_x <= float(th):
                failures.append(f"{n} 顆 scatter 進 FG 的樣本最低 win_x {min_x:g} 未大於 {float(th):g}")
        return checked_result(
            self.metric_id,
            self.category,
            "依進 FG 前 scatter 顆數分組檢查最低贏分倍數",
            value={str(k): v for k, v in thresholds.items() if v is not None},
            evidence_tables={"fg_min_win_x_by_scatter": evidence},
            failures=failures,
        )


class FgAccTotalMultByScatterMetric(Metric):
    metric_id = "judgement.fg_acc_total_mult_by_scatter"
    category = "judgement"

    def compute(self, data: CanonicalData, rules: dict[str, Any]) -> MetricResult:
        if not data.metadata.capabilities.has_fg:
            return not_supported(self.metric_id, self.category, "遊戲元資料未宣告 FG")
        if not data.metadata.capabilities.has_multiplier_symbol:
            return not_supported(self.metric_id, self.category, "遊戲元資料未宣告倍數符號")

        keys = {
            4: "fg_scatter_min_acc_total_mult_ge_after_4",
            5: "fg_scatter_min_acc_total_mult_ge_after_5",
            6: "fg_scatter_min_acc_total_mult_ge_after_6",
        }
        thresholds = {n: float(rules[key]) for n, key in keys.items()}
        samples = [sample for sample in kept_samples(data, rules) if sample.has_fg]
        if not samples:
            return not_supported(self.metric_id, self.category, "過濾後無進 FG 樣本")

        failures: list[str] = []
        evidence: list[dict[str, Any]] = []
        observed: dict[str, Any] = {}
        for n, threshold in thresholds.items():
            group = [sample for sample in samples if (sample.bg.scatter_count or 0) == n]
            if not group:
                evidence.append(
                    {
                        "scatter_n": n,
                        "min_acc_total_mult": None,
                        "threshold_ge": threshold,
                        "sample_n": 0,
                        "failed_sample_n": 0,
                        "failed_weight": 0.0,
                        "note": "無樣本",
                    }
                )
                observed[str(n)] = None
                continue

            acc_values: list[float] = []
            failed_sample_n = 0
            failed_weight = 0.0
            for sample in group:
                acc_total = fg_acc_total_mult(sample, self.metric_id)
                acc_values.append(acc_total)
                if acc_total < threshold:
                    failed_sample_n += 1
                    failed_weight += sample.seed_weight
            min_acc = min(acc_values)
            observed[str(n)] = min_acc
            evidence.append(
                {
                    "scatter_n": n,
                    "min_acc_total_mult": min_acc,
                    "threshold_ge": threshold,
                    "sample_n": len(group),
                    "failed_sample_n": failed_sample_n,
                    "failed_weight": failed_weight,
                }
            )
            if failed_sample_n:
                failures.append(
                    f"{n} 顆 scatter 進 FG 有 {failed_sample_n} 筆 acc_total 未達 {threshold:g}；"
                    f"最低 {min_acc:g}，失敗權重 {failed_weight:.12g}"
                )

        return checked_result(
            self.metric_id,
            self.category,
            "依進 FG 前 scatter 顆數檢查 FG 最終累積倍數",
            value={"thresholds": thresholds, "observed_min": observed},
            evidence_tables={"fg_acc_total_mult_by_scatter": evidence},
            failures=failures,
        )


def common_metrics() -> list[Metric]:
    return [
        LowWeightFilterMetric(), # 過濾低權重樣本
        CoverageBucketMetric("bg"), # 檢查過濾後 BG 倍數區間覆蓋程度
        CoverageBucketMetric("fg"), # 檢查過濾後 FG 倍數區間覆蓋程度
        MedianMetric(), # BG、FG 的中位數，其中 BG 中位數不含 0 倍
        BoundaryCheckMetric(), # 單次結果的贏分倍率有沒有超過 BG/FG 上限
        BGHitRateMetric(), # 沒進 FG 時，BG 的中獎率
        FGTriggerMetric(), # FG 的觸發率
        FGRetriggerMetric(), # 加局觸發率
        FGAggregateHitRoundMetric(), # FG 期間中獎率(有中的回合佔全部回合的加權比例)
        FGSegmentWinShare815Metric(), # FG 後段（第 8 ~ 15 局）贏分占整段 FG 贏分比
        FgMinWinXByScatterMetric(), # 用幾顆 scatter 進 FG 時，最低贏分倍率是否符合預期
        FGMinHitRoundsFirstNMetric(), # 若有觸發 FG，前 N 局至少中指定局數
        FgAccTotalMultByScatterMetric(), # 用幾顆 scatter 進 FG 時，FG 累積倍數是否符合預期
        ScatterDistributionMetric(), # BG scatter 出現 n 顆的機率
        DropDistributionMetric(), # BG/FG 消除掉落的分布
        DropDistributionMetricAlias("board_process.drop_chain_pattern"), # BG/FG 消除掉落次數是否遞減
        MultiplierEffectivenessMetric("bg"), # BG 倍數符號有效占比，有效/(有效+無效)
        MultiplierEffectivenessMetric("fg"), # FG 倍數符號有效占比，有效/(有效+無效)
        MultiplierDiscreteDistributionMetric("bg"), # BG 倍數分桶
        MultiplierDiscreteDistributionMetric("fg"), # FG 倍數分桶
    ]


def kept_samples(data: CanonicalData, rules: dict[str, Any]) -> list[CanonicalSample]:
    threshold = float(rules["filter_threshold"])
    return [sample for sample in data.samples if sample.seed_weight >= threshold]


def checked_result(
    metric_id: str,
    category: str,
    summary_text: str,
    *,
    value: Any = None,
    evidence_tables: dict[str, list[dict[str, Any]]] | None = None,
    failures: list[str] | None = None,
    warnings: list[str] | None = None,
) -> MetricResult:
    failures = failures or []
    warnings = warnings or []
    if failures:
        status = "fail"
        detail = "; ".join(failures)
    elif warnings:
        status = "warn"
        detail = "; ".join(warnings)
    else:
        status = "pass"
        detail = ""
    if detail:
        summary_text = f"{summary_text}; {status}: {detail}"
    return MetricResult(
        metric_id=metric_id,
        category=category,
        status=status,
        summary_text=summary_text,
        value=value,
        evidence_tables=evidence_tables or {},
    )


def band_failures(
    value: float,
    rules: dict[str, Any],
    *,
    min_fail_key: str | None,
    max_fail_key: str | None,
    label: str,
) -> list[str]:
    """規則鍵存在時，value 落在區間外視為 fail（通過帶上下界）。"""
    out: list[str] = []
    lo = rules.get(min_fail_key) if min_fail_key else None
    hi = rules.get(max_fail_key) if max_fail_key else None
    if lo is not None and value < float(lo):
        out.append(f"{label} {value:.6f} is below fail min {float(lo):g}")
    if hi is not None and value > float(hi):
        out.append(f"{label} {value:.6f} is above fail max {float(hi):g}")
    return out


def lower_bound_issues(
    value: float,
    rules: dict[str, Any],
    *,
    fail_key: str | None,
    warn_key: str | None,
    label: str,
) -> tuple[list[str], list[str]]:
    failures: list[str] = []
    warnings: list[str] = []
    fail_limit = rules.get(fail_key) if fail_key else None
    warn_limit = rules.get(warn_key) if warn_key else None
    if fail_limit is not None and value < float(fail_limit):
        failures.append(f"{label} {value:.6f} is below fail threshold {float(fail_limit):.6f}")
    elif warn_limit is not None and value < float(warn_limit):
        warnings.append(f"{label} {value:.6f} is below warn threshold {float(warn_limit):.6f}")
    return failures, warnings


def upper_bound_issues(
    value: float,
    rules: dict[str, Any],
    *,
    fail_key: str | None,
    warn_key: str | None,
    label: str,
) -> tuple[list[str], list[str]]:
    failures: list[str] = []
    warnings: list[str] = []
    fail_limit = rules.get(fail_key) if fail_key else None
    warn_limit = rules.get(warn_key) if warn_key else None
    if fail_limit is not None and value > float(fail_limit):
        failures.append(f"{label} {value:.6f} is above fail threshold {float(fail_limit):.6f}")
    elif warn_limit is not None and value > float(warn_limit):
        warnings.append(f"{label} {value:.6f} is above warn threshold {float(warn_limit):.6f}")
    return failures, warnings


def weighted_median(samples: list[CanonicalSample]) -> float:
    ordered = sorted(samples, key=lambda sample: sample.win_x)
    total_weight = sum(sample.seed_weight for sample in ordered)
    halfway = total_weight / 2.0
    acc = 0.0
    for sample in ordered:
        acc += sample.seed_weight
        if acc >= halfway:
            return sample.win_x
    return ordered[-1].win_x if ordered else 0.0


def scatter_bucket(count: int) -> str:
    if count >= 7:
        return "+7"
    if count == 3:
        return "3(聽牌)"
    if count <= 0:
        return "0"
    return str(count)


def drop_bucket(count: int) -> str:
    if count >= 8:
        return "+8"
    if count <= 0:
        return "0"
    return str(count)


def coverage_range_label(raw_range: Any) -> str:
    plus = coverage_plus_threshold(raw_range)
    if plus is not None:
        return f"+{plus:g}"
    lo = float(raw_range[0])
    hi = float(raw_range[1])
    if lo == 0.0 and hi == 0.0:
        return "0"
    return f"{lo:g}-{hi:g}"


def coverage_range_contains(value: float, raw_range: Any) -> bool:
    plus = coverage_plus_threshold(raw_range)
    if plus is not None:
        return value > plus
    lo = float(raw_range[0])
    hi = float(raw_range[1])
    if lo == 0.0 and hi == 0.0:
        return value == 0.0
    return value > lo and value <= hi


def coverage_plus_threshold(raw_range: Any) -> float | None:
    raw = raw_range
    if isinstance(raw, (list, tuple)) and len(raw) == 1:
        raw = raw[0]
    if isinstance(raw, str) and raw.startswith("+"):
        return float(raw[1:])
    return None


def feature_bg_symbol_counts(sample: CanonicalSample) -> int:
    mult = feature_dict(sample, "multiplier_symbol")
    bg = mult.get("bg") if isinstance(mult.get("bg"), dict) else {}
    return sum(int(v) for v in bg.get("round_symbol_counts", []) or [])



def feature_fg_symbol_counts(sample: CanonicalSample) -> int:
    mult = feature_dict(sample, "multiplier_symbol")
    fg = mult.get("fg") if isinstance(mult.get("fg"), dict) else {}
    return sum(int(v) for v in fg.get("round_symbol_counts", []) or [])


def fg_acc_total_mult(sample: CanonicalSample, metric_id: str) -> float:
    mult = feature_dict(sample, "multiplier_symbol")
    fg = mult.get("fg") if isinstance(mult.get("fg"), dict) else None
    if not isinstance(fg, dict) or "acc_total" not in fg or fg.get("acc_total") is None:
        raise AnalysisDataError(
            f"{metric_id}: FG sample seed_index {sample.seed_index} 缺少 features.multiplier_symbol.fg.acc_total"
        )
    try:
        return float(fg["acc_total"])
    except (TypeError, ValueError) as exc:
        raise AnalysisDataError(
            f"{metric_id}: FG sample seed_index {sample.seed_index} features.multiplier_symbol.fg.acc_total 必須是數字"
        ) from exc


def has_feature(samples: list[CanonicalSample], feature_name: str) -> bool:
    return any(isinstance(sample.features.get(feature_name), dict) for sample in samples)


def feature_dict(sample: CanonicalSample, feature_name: str) -> dict[str, Any]:
    raw = sample.features.get(feature_name) or {}
    return raw if isinstance(raw, dict) else {}


def feature_bool(facts: dict[str, Any], *keys: str) -> bool:
    for key in keys:
        if key not in facts:
            continue
        value = facts[key]
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        if isinstance(value, str):
            return value.lower() in {"1", "true", "yes"}
    return False


def feature_number(facts: dict[str, Any], *keys: str) -> float:
    for key in keys:
        if key not in facts:
            continue
        try:
            return float(facts[key])
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def mystery_box_triggered(sample: CanonicalSample) -> bool:
    facts = feature_dict(sample, "mystery_box")
    return feature_bool(facts, "triggered", "is_mystery_box", "IsMysteryBoxs") or feature_number(facts, "win", "MysteryBoxsWin") > 0


def zero_trigger_warnings(rate: float, rules: dict[str, Any], rule_key: str, label: str) -> list[str]:
    if rules[rule_key] and rate <= 0:
        return [f"{label} did not trigger in kept samples"]
    return []


def special_symbol_rate_result(
    *,
    metric_id: str,
    category: str,
    samples: list[CanonicalSample],
    rules: dict[str, Any],
    trigger_key: str,
    count_key: str,
    warn_rule_key: str,
    label: str,
) -> MetricResult:
    if not samples:
        return not_supported(metric_id, category, "no kept samples after weight filtering")
    if not has_feature(samples, "special_symbol"):
        raise AnalysisDataError(f"{metric_id}: special_symbol raw facts are not available in analyzer JSON")
    total_weight = sum(sample.seed_weight for sample in samples)
    trigger_weight = 0.0
    weighted_count = 0.0
    rows: list[dict[str, Any]] = []
    for sample in samples:
        facts = feature_dict(sample, "special_symbol")
        triggered = feature_bool(facts, trigger_key)
        count = feature_number(facts, count_key)
        if triggered:
            trigger_weight += sample.seed_weight
            weighted_count += count * sample.seed_weight
        rows.append({"seed_index": sample.seed_index, "triggered": triggered, count_key: count, "weight": sample.seed_weight})
    rate = trigger_weight / total_weight if total_weight > 0 else 0.0
    avg_count = weighted_count / trigger_weight if trigger_weight > 0 else 0.0
    warnings = zero_trigger_warnings(rate, rules, warn_rule_key, label)
    return checked_result(
        metric_id,
        category,
        f"{label} trigger rate = {rate:.6f}",
        value={"trigger_rate": rate, f"avg_{count_key}": avg_count},
        evidence_tables={metric_id.replace(".", "_"): rows},
        warnings=warnings,
    )


def not_supported(metric_id: str, category: str, reason: str) -> MetricResult:
    return MetricResult(
        metric_id=metric_id,
        category=category,
        status="not_supported",
        summary_text=reason,
        not_supported_reason=reason,
    )

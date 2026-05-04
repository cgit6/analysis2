"""
Human-readable summary rows for analysis reports.

Builds the four display columns: 描述 / 驗證標準 / 目前值 / 是否通過
from MetricResult + evaluation rules (no raw dict dumps in the main table).
"""

from __future__ import annotations

from typing import Any

from .types import MetricResult

# 主表欄位名稱（與 notebook / 文件一致）
COL_DESCRIPTION = "描述"
COL_CRITERIA = "驗證標準"
COL_VALUE = "目前值"
COL_STATUS = "是否通過"

SUMMARY_TABLE_COLUMNS: tuple[str, str, str, str] = (
    COL_DESCRIPTION,
    COL_CRITERIA,
    COL_VALUE,
    COL_STATUS,
)

STATUS_DISPLAY: dict[str, str] = {
    "pass": "通過",
    "warn": "警告",
    "fail": "未通過",
    "not_supported": "不支援",
}


def _status_zh(status: str) -> str:
    return STATUS_DISPLAY.get(status, status)


def metric_display_name(metric_id: str) -> str:
    """指標標題，供明細與日誌使用。"""
    return _METRIC_DESCRIPTIONS.get(metric_id, metric_id)


def _f(x: float) -> str:
    return f"{x:.6f}"


def format_detail_float(x: float) -> str:
    """Notebook detail-table float formatter: decimal notation, up to 9 places."""
    s = f"{float(x):.9f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _band_pass_criteria(lo: Any, hi: Any) -> str:
    if lo is not None and hi is not None:
        return f"{float(lo):g}~{float(hi):g}"
    if lo is not None:
        return f"≥{float(lo):g}"
    if hi is not None:
        return f"≤{float(hi):g}"
    return ""


def _pass_upper_threshold(*vals: Any) -> float | None:
    cands = [float(v) for v in vals if v is not None]
    return min(cands) if cands else None


def _pass_lower_threshold(*vals: Any) -> float | None:
    cands = [float(v) for v in vals if v is not None]
    return max(cands) if cands else None


def build_summary_table_row(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    """Single row for `AnalysisBundle.summary_rows()`. All values are display strings."""
    if result.status == "not_supported":
        return _row_not_supported(metric_id, result, rules)
    builder = _DISPATCH.get(metric_id, _row_generic)
    return builder(metric_id, result, rules)


# --- row builders by metric_id ---


def _row_not_supported(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    desc = _METRIC_DESCRIPTIONS.get(metric_id, "此檢查項目")
    reason = (result.not_supported_reason or "—").strip()
    return {
        COL_DESCRIPTION: desc,
        COL_CRITERIA: "見「目前值」說明；補齊資料或規則後可啟用。",
        COL_VALUE: reason,
        COL_STATUS: _status_zh("not_supported"),
    }


def _row_generic(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = _format_value_compact(metric_id, result.value, result)
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS.get(metric_id, metric_id),
        COL_CRITERIA: "見證據表與 summary_text。",
        COL_VALUE: v,
        COL_STATUS: _status_zh(result.status),
    }


def _row_low_weight(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    val = result.value or {}
    th = float(val.get("threshold", rules["filter_threshold"]))
    pass_r = _pass_upper_threshold(
        rules.get("max_dropped_weight_ratio_warn"),
        rules.get("max_dropped_weight_ratio_fail"),
    )
    dropped = val.get("dropped_sample_n")
    kept = val.get("kept_sample_n")
    if dropped is not None and kept is not None:
        total = int(dropped) + int(kept)
        vtxt = f"過濾門檻小於 {th:.1e}，原始 {total} 筆，保留 {kept} 筆"
    else:
        vtxt = f"最小權重門檻 {th:.1e}，丟棄權重比 {float(val.get('dropped_weight_ratio', 0.0)):.6f}"
    cr = f"低權重樣本 ≤ {pass_r:.4f}" if pass_r is not None else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_coverage(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    val = result.value or {}
    missing = val.get("missing_buckets") or []
    miss_n = int(val.get("missing_bucket_n", len(missing)))
    vtxt = f"缺 {miss_n} 桶" + (f"：{', '.join(missing)}" if missing else "")
    cr = "各倍數區間皆有樣本權重"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_fg_min_scatter(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = result.value or {}
    vtxt = "；".join(f"{k} 顆 > {float(v[k]):g}" for k in sorted(v.keys(), key=lambda x: int(x)))
    cr_bits = []
    for n in (4, 5, 6):
        th = rules.get(f"fg_scatter_min_win_x_gt_after_{n}")
        if th is not None:
            cr_bits.append(f"{n} 顆進 FG 時至少贏倍數 > {float(th):g}")
    cr = "；".join(cr_bits) if cr_bits else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt or "—",
        COL_STATUS: _status_zh(result.status),
    }


def _row_fg_acc_total_mult_by_scatter(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = result.value if isinstance(result.value, dict) else {}
    observed = v.get("observed_min") if isinstance(v.get("observed_min"), dict) else {}
    parts = []
    for n in (4, 5, 6):
        current = observed.get(str(n))
        parts.append(f"{n} 顆 scatter 至少 {'無樣本' if current is None else _f(float(current))}")
    th4 = rules.get("fg_scatter_min_acc_total_mult_ge_after_4")
    th5 = rules.get("fg_scatter_min_acc_total_mult_ge_after_5")
    th6 = rules.get("fg_scatter_min_acc_total_mult_ge_after_6")
    if th4 is not None and th5 is not None and th6 is not None:
        cr = f"4/5/6 顆觸發 FG 累積倍數至少 {float(th4):g}/{float(th5):g}/{float(th6):g}"
    else:
        cr = "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: "；".join(parts) if parts else "—",
        COL_STATUS: _status_zh(result.status),
    }


def _row_fg_segment_win_share_815(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    lo = rules.get("fg_segment_815_win_share_min_fail")
    cr = f"{float(lo)*100:.0f}%" if lo is not None else "—"
    vtxt = _f(float(result.value)) if isinstance(result.value, (int, float)) else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_median(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    mmin = float(rules["median_min_fail"])
    v = result.value
    if isinstance(v, dict):
        order = [("bg_only", "BG"), ("fg_only", "FG")]
        parts = [f"{zh} {_f(float(v[k]))}" for k, zh in order if k in v]
        vtxt = "；".join(parts) if parts else "—"
    else:
        vtxt = "—"
    ex0 = "" if rules["median_bg_only_exclude_zero_wins"] else ""
    band_txt: list[str] = []
    for zh, lo_k, hi_k in [
        ("BG", "median_bg_only_min_fail", "median_bg_only_max_fail"),
        ("FG", "median_fg_only_min_fail", "median_fg_only_max_fail"),
    ]:
        b = _band_pass_criteria(rules.get(lo_k), rules.get(hi_k))
        if b:
            band_txt.append(f"{zh} 中位數 ∈ [{b}]")
    cr = ""
    if mmin > 0:
        cr = f"各列中位數 ≥ {mmin:g}"
    if ex0:
        cr += ("；" if cr else "") + ex0
    if band_txt:
        cr += ("；" if cr else "") + "；".join(band_txt)
    if not cr:
        cr = "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_boundary(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = result.value or {}
    bg_m = v.get("bg_max_x")
    fg_m = v.get("fg_max_x")
    n = int(v.get("violation_n", 0))
    cr = f"BG：{bg_m}；FG：{fg_m}" if bg_m is not None and fg_m is not None else "—"
    vtxt = f"違規 {n} 筆"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_bg_hit(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    rate = result.value
    lo = rules.get("bg_hit_rate_min_fail")
    hi = rules.get("bg_hit_rate_max_fail")
    b = _band_pass_criteria(lo, hi)
    cr = f"BG 局命中率 ∈ [{b}]" if b else "—"
    vtxt = _f(float(rate)) if rate is not None else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_fg_trigger(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    rate = result.value
    b = _band_pass_criteria(rules.get("fg_trigger_rate_min_fail"), rules.get("fg_trigger_rate_max_fail"))
    cr = f"FG 觸發權重比 ∈ [{b}]" if b else "—"
    vtxt = _f(float(rate)) if rate is not None else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_fg_retrigger(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    rate = result.value
    b = _band_pass_criteria(rules.get("fg_retrigger_rate_min_fail"), rules.get("fg_retrigger_rate_max_fail"))
    cr = f"每次 FG 平均加局觸發次數 ∈ [{b}]" if b else "—"
    vtxt = _f(float(rate)) if rate is not None else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_fg_aggregate_hit(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    rate = result.value
    w = _pass_lower_threshold(rules.get("fg_hit_round_rate_min_warn"))
    cr = f"整段 FG 加權「每回合命中比」≥ {float(w):g}" if w is not None else "—"
    vtxt = _f(float(rate)) if rate is not None else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_fg_min_hit_rounds_first_n(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = result.value if isinstance(result.value, dict) else {}
    window = v.get("window", rules.get("fg_min_hit_rounds_window"))
    threshold = v.get("threshold", rules.get("fg_min_hit_rounds_min_fail"))
    min_hit = v.get("min_hit_round_n")
    failed_n = int(v.get("failed_sample_n", 0) or 0)
    sample_n = int(v.get("sample_n", 0) or 0)
    failed_w = float(v.get("failed_weight", 0.0) or 0.0)
    vtxt = (
        f"最低命中局數 {min_hit}"
        if min_hit is not None
        else "—"
    )
    cr = f"有觸發 FG：前 {int(window)} 局命中局數 ≥ {int(threshold)}" if window is not None and threshold is not None else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_scatter_dist(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = result.value
    tol = float(rules.get("scatter_weight_sum_tolerance", 1e-6))
    if isinstance(v, dict):
        bucket_order = ("0", "1", "2", "3(聽牌)", "4", "5", "6", "+7")
        vtxt = "；".join(f"{k}:{float(v.get(k, 0.0)):.4f}" for k in bucket_order if k in v)
    else:
        vtxt = "—"
    cr = f"各桶權重比加總與 1 的誤差 ≤ {tol:g}"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_drop_dist(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = result.value or {}
    ratios = v.get("max_drop_ratios") if isinstance(v.get("max_drop_ratios"), dict) else {}
    cap = _pass_upper_threshold(rules.get("drop_n_max_warn"), rules.get("drop_n_max_fail"))
    if metric_id == "board_process.drop_chain_pattern":
        max_d = v.get("max_drop_n_fg")
        if max_d is None:
            max_d = v.get("max_drop_n", "—")
        ratio_key = "fg"
        label = "FG"
    else:
        max_d = v.get("max_drop_n_bg")
        if max_d is None:
            max_d = v.get("max_drop_n", "—")
        ratio_key = "bg"
        label = "BG"
    vtxt = f"連消次數 {max_d}"
    ratio = ratios.get(ratio_key)
    if isinstance(ratio, (int, float)) and float(ratio) > 0.0:
        vtxt += f"（{label} 機率 {format_detail_float(float(ratio))}）"
    cr = f"連消次數 ≤ {int(cap)}" if cap is not None else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: str(vtxt),
        COL_STATUS: _status_zh(result.status),
    }


def _row_mult_eff(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    scope = "BG" if metric_id.endswith("_bg") else "FG"
    v = result.value
    if isinstance(v, dict):
        es = float(v.get("effective_active_ratio", 0.0)) if "effective_active_ratio" in v else 0.0
        vtxt = f"有效/(有效+無效) {_f(es)}"
    else:
        vtxt = "—"
    cr_parts = []
    if scope == "BG":
        b = _band_pass_criteria(rules.get("multiplier_effective_share_bg_min_fail"), rules.get("multiplier_effective_share_bg_max_fail"))
        if b:
            cr_parts.append(f"有效/(有效+無效) ∈ [{b}]")
    else:
        b = _band_pass_criteria(rules.get("multiplier_effective_share_fg_min_fail"), rules.get("multiplier_effective_share_fg_max_fail"))
        if b:
            cr_parts.append(f"有效/(有效+無效) ∈ [{b}]")
    cr = "；".join(cr_parts) if cr_parts else "—"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


_MULT_DISCRETE_BIN_LABELS_ZH: tuple[str, ...] = ("綠球", "藍球", "紫球", "紅球")


def _mult_discrete_value_label(raw_key: str) -> str:
    """摘要「目前值」欄：bin_x 改為球色／桶外等可讀標籤。"""
    if raw_key == "outside_bins":
        return "桶外"
    if raw_key.startswith("bin_"):
        try:
            idx = int(raw_key[4:])
        except ValueError:
            return raw_key
        if 1 <= idx <= len(_MULT_DISCRETE_BIN_LABELS_ZH):
            return _MULT_DISCRETE_BIN_LABELS_ZH[idx - 1]
        return f"第{idx}桶"
    return raw_key


def _row_mult_discrete(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    sk = "bg" if metric_id.endswith("_bg") else "fg"
    bins = rules.get(f"multiplier_discrete_{sk}_bins")
    v = result.value if isinstance(result.value, dict) else {}
    parts: list[str] = []
    def _k_ord(k: str) -> tuple[int, int | str]:
        if k.startswith("bin_"):
            try:
                return (0, int(k[4:]))
            except ValueError:
                return (0, 9999)
        return (1, k)

    for k in sorted(v.keys(), key=_k_ord):
        val = v[k]
        if isinstance(val, (int, float)):
            parts.append(f"{_mult_discrete_value_label(k)}={_f(float(val))}")
    vtxt = "；".join(parts) if parts else "—"
    cr = "—"
    if isinstance(bins, (list, tuple)) and bins:
        bits = []
        for i, pair in enumerate(bins):
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                bits.append(f"第{i + 1}桶 [{float(pair[0]):g},{float(pair[1]):g}]")
        if bits:
            cr = "各桶加權比：" + "；".join(bits)
        min_l = rules.get(f"multiplier_discrete_{sk}_bin_min_fail")
        max_l = rules.get(f"multiplier_discrete_{sk}_bin_max_fail")
        if isinstance(min_l, (list, tuple)) and len(min_l) == len(bins):
            cr += "；下限 " + " / ".join("—" if m is None else str(m) for m in min_l)
        if isinstance(max_l, (list, tuple)) and len(max_l) == len(bins):
            cr += "；上限 " + " / ".join("—" if m is None else str(m) for m in max_l)
        ouf = rules.get(f"multiplier_discrete_{sk}_outside_bins_max_fail")
        if ouf is not None:
            cr += f"；桶外加權比 ≤ {float(ouf):g}"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_mystery_trigger(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    rate = result.value
    z = bool(rules["mystery_box_zero_trigger_warn"])
    vtxt = _f(float(rate)) if rate is not None else "—"
    cr = "全程至少觸發一次（可關閉）" if z else "不強制"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_mystery_mult(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = result.value or {}
    tw = v.get("trigger_weight")
    avg = v.get("avg_multiplier_x")
    if tw is not None and isinstance(avg, (int, float)):
        vtxt = f"觸發權重 {tw}，均倍 {_f(float(avg))}"
    else:
        vtxt = "—"
    cr = "有觸發時之加權平均倍率"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _row_split_sticky_super(metric_id: str, result: MetricResult, rules: dict[str, Any]) -> dict[str, str]:
    v = result.value
    if metric_id == "special.super_scatter" and isinstance(v, dict):
        vtxt = f"觸發 {_f(float(v.get('trigger_rate', 0.0)))}，再觸發權重 {v.get('retrigger_weight', 0)}"
    elif isinstance(v, dict) and "trigger_rate" in v:
        tr = float(v["trigger_rate"])
        vtxt = _f(tr)
    else:
        vtxt = str(v) if v is not None else "—"
    key = "split_symbol_zero_trigger_warn" if "split" in metric_id else "sticky_symbol_zero_trigger_warn" if "sticky" in metric_id else "super_scatter_zero_trigger_warn"
    z = bool(rules[key])
    cr = "全程至少觸發一次（可關閉）" if z else "不強制"
    return {
        COL_DESCRIPTION: _METRIC_DESCRIPTIONS[metric_id],
        COL_CRITERIA: cr,
        COL_VALUE: vtxt,
        COL_STATUS: _status_zh(result.status),
    }


def _format_value_compact(metric_id: str, value: Any, result: MetricResult) -> str:
    if value is None:
        return (result.summary_text or "—")[:200]
    if isinstance(value, (int, float)):
        return _f(float(value))
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and len(str(value)) < 120:
        return str({k: (round(v, 6) if isinstance(v, float) else v) for k, v in list(value.items())[:8]})
    return (result.summary_text or "—")[:200]


# --- static descriptions ---

_METRIC_DESCRIPTIONS: dict[str, str] = {
    "sample_quality.low_weight_filter": "過濾低權重樣本",
    "sample_quality.coverage_buckets_bg": "檢查過濾後 BG 倍數區間覆蓋程度",
    "sample_quality.coverage_buckets_fg": "檢查過濾後 FG 倍數區間覆蓋程度",
    "payout.median": "BG、FG 的中位數",
    "payout.fg_segment_win_share_rounds_8_15": "FG 中 8~15 局的贏分需要占總 FG 贏分的 30%",
    "judgement.boundary_check": "贏分倍數上限",
    "judgement.fg_min_win_x_by_scatter": "FG 最低贏分倍數",
    "judgement.fg_acc_total_mult_by_scatter": "FG 的最低累積倍數",
    "hit_behavior.bg_hit_rate": "BG 的中獎率",
    "trigger.fg_trigger_rate": "FG 觸發率",
    "trigger.fg_retrigger_rate": "加局觸發率",
    "hit_behavior.fg_aggregate_hit_round": "FG 每回合中獎率",
    "hit_behavior.fg_min_hit_rounds_first_n": "FG 中獎局數",
    "board_process.scatter_distribution": "BG scatter 出現 n 顆的機率",
    "board_process.drop_distribution": "BG 最高連消次數",
    "board_process.drop_chain_pattern": "FG 最高連消次數",
    "board_process.multiplier_effectiveness_bg": "BG 有效倍符的機率",
    "board_process.multiplier_effectiveness_fg": " FG 有效倍符的機率",
    "board_process.multiplier_discrete_bg": " BG 各色球種出現機率",
    "board_process.multiplier_discrete_fg": " FG 各色球種出現機率",
    "special.mystery_box_trigger": "神秘箱是否照預期觸發",
    "special.mystery_box_multiplier": "神秘箱有開到時，倍率大約多少",
    "special.split_symbol": "分裂符號觸發與顆數",
    "special.sticky_symbol": "黏著符號觸發與顆數",
    "special.super_scatter": "超級 scatter 觸發與再加局",
    "special.cluster_extensions": "Cluster 遊戲專屬擴展檢查（佔位）",
    "special.special_settle": "特殊結算流程檢查（合約就緒、資料待補）",
    "special.special_symbol": "特殊符號行為檢查（合約就緒、資料待補）",
}

_DISPATCH: dict[str, Any] = {
    "sample_quality.low_weight_filter": _row_low_weight,
    "sample_quality.coverage_buckets_bg": _row_coverage,
    "sample_quality.coverage_buckets_fg": _row_coverage,
    "payout.median": _row_median,
    "payout.fg_segment_win_share_rounds_8_15": _row_fg_segment_win_share_815,
    "judgement.boundary_check": _row_boundary,
    "judgement.fg_min_win_x_by_scatter": _row_fg_min_scatter,
    "judgement.fg_acc_total_mult_by_scatter": _row_fg_acc_total_mult_by_scatter,
    "hit_behavior.bg_hit_rate": _row_bg_hit,
    "trigger.fg_trigger_rate": _row_fg_trigger,
    "trigger.fg_retrigger_rate": _row_fg_retrigger,
    "hit_behavior.fg_aggregate_hit_round": _row_fg_aggregate_hit,
    "hit_behavior.fg_min_hit_rounds_first_n": _row_fg_min_hit_rounds_first_n,
    "board_process.scatter_distribution": _row_scatter_dist,
    "board_process.drop_distribution": _row_drop_dist,
    "board_process.drop_chain_pattern": _row_drop_dist,
    "board_process.multiplier_effectiveness_bg": _row_mult_eff,
    "board_process.multiplier_effectiveness_fg": _row_mult_eff,
    "board_process.multiplier_discrete_bg": _row_mult_discrete,
    "board_process.multiplier_discrete_fg": _row_mult_discrete,
    "special.mystery_box_trigger": _row_mystery_trigger,
    "special.mystery_box_multiplier": _row_mystery_mult,
    "special.split_symbol": _row_split_sticky_super,
    "special.sticky_symbol": _row_split_sticky_super,
    "special.super_scatter": _row_split_sticky_super,
}

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# 遊戲特色
@dataclass(frozen=True)
class CapabilitySet:
    has_fg: bool = False
    has_retrigger: bool = False
    has_scatter_trigger: bool = False
    has_drop_chain: bool = False
    has_multiplier_symbol: bool = False
    has_symbol_frequency: bool = False
    has_mystery_feature: bool = False
    has_special_symbol: bool = False
    has_split_feature: bool = False
    has_sticky_feature: bool = False
    has_special_settle: bool = False
    has_super_scatter: bool = False
    win_model: str = "unknown"


@dataclass(frozen=True)
class BoundaryConfig:
    bg_max_x: float | None = None
    fg_max_x: float | None = None


@dataclass(frozen=True)
class GameMetadata:
    game_id: int
    name: str
    capabilities: CapabilitySet
    symbol_map: dict[int, str] = field(default_factory=dict)
    base_fg_rounds: int = 0
    boundaries: BoundaryConfig = field(default_factory=BoundaryConfig)
    coverage_bg_ranges: list[tuple[float, float]] = field(default_factory=list)
    coverage_fg_ranges: list[tuple[float, float]] = field(default_factory=list)
    notes: str = ""


@dataclass
class CanonicalBG:
    win: int | None = None
    scatter_count: int | None = None
    drop_n: int | None = None
    win_symbols: list[int] = field(default_factory=list)
    win_counts: list[int] = field(default_factory=list)


@dataclass
class CanonicalFG:
    wins: list[int] = field(default_factory=list)
    actual_round_n: int = 0
    drop_ns: list[int] = field(default_factory=list)
    win_symbols: list[list[int]] = field(default_factory=list)
    win_counts: list[list[int]] = field(default_factory=list)


@dataclass
class CanonicalSample:
    seed_index: int
    win_x: float
    seed_weight: float
    bet: int | None = None
    total_win: int | None = None
    has_fg: bool = False
    has_retrigger: bool = False
    fg_retrigger_round_n: int = 0
    bg: CanonicalBG = field(default_factory=CanonicalBG)
    fg: CanonicalFG = field(default_factory=CanonicalFG)
    features: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class CanonicalData:
    schema_version: int
    game_id: int
    bet_mode: int
    metadata: GameMetadata
    samples: list[CanonicalSample]
    raw_payload: dict[str, Any]


@dataclass
class MetricResult:
    metric_id: str
    category: str
    status: str
    summary_text: str
    value: Any = None
    evidence_tables: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    not_supported_reason: str | None = None


@dataclass
class AnalysisBundle:
    game_id: int
    schema_version: int
    filter_threshold: float
    capabilities: CapabilitySet
    metric_results: dict[str, MetricResult]
    summary_text: str
    # 與本次分析相同的規則快照，供 summary 表「標準是什麼」欄位使用
    evaluation_rules: dict[str, Any] = field(default_factory=dict)

    @property
    def not_supported_metrics(self) -> list[str]:
        return [metric_id for metric_id, result in self.metric_results.items() if result.status == "not_supported"]

    def summary_rows(self) -> list[dict[str, Any]]:
        """可讀摘要表：測試項目描述 / 標準是什麼 / 目前值多少 / 是否通過驗證。完整診斷見 `metric_results`。"""
        from .presentation import build_summary_table_row

        rules = self._summary_rules()
        return [
            build_summary_table_row(metric_id, self.metric_results[metric_id], rules)
            for metric_id in self.metric_results
        ]

    def summary_sections(self) -> dict[str, list[dict[str, Any]]]:
        """摘要表依業務分類切成「共同分析」與「特色分析」。"""
        from .metric_sections import SUMMARY_SECTION_NAMES, metric_section_name
        from .presentation import build_summary_table_row

        rules = self._summary_rules()
        sections: dict[str, list[dict[str, Any]]] = {name: [] for name in SUMMARY_SECTION_NAMES}
        for metric_id, result in self.metric_results.items():
            section_name = metric_section_name(metric_id)
            sections[section_name].append(build_summary_table_row(metric_id, result, rules))
        return sections

    def _summary_rules(self) -> dict[str, Any]:
        rules = self.evaluation_rules
        if not rules:
            from .errors import AnalysisConfigurationError

            raise AnalysisConfigurationError("AnalysisBundle 缺少 evaluation_rules；strict summary 不能回補預設規則。")
        return rules

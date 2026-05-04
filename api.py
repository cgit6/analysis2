from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .adapters import get_adapter
from .errors import AnalysisConfigurationError
from .metrics import common_metrics
from .rules import build_rules, load_rule_config
from .types import AnalysisBundle

# 執行分析任務
def analyze(
    game_id: int,
    json_path: str | Path,
    filter_threshold: float | None = None,
    rule_overrides: dict[str, Any] | None = None,
    *,
    config_path: str | Path | None = None,
    merge_rule_defaults: bool = False,
) -> AnalysisBundle:
    path = Path(json_path)

    # 1. 資料處理
    payload = json.loads(path.read_text()) # 讀檔
    adapter = get_adapter(game_id) # 選擇資料轉換器
    canonical = adapter.load(payload) # 執行標準化資料格式轉換

    # 2. 分析並進行評估
    if config_path is not None:
        if merge_rule_defaults:
            raise AnalysisConfigurationError("config_path 模式不可搭配 merge_rule_defaults=True。")
        if filter_threshold is not None or rule_overrides is not None:
            raise AnalysisConfigurationError("config_path 是唯一分析標準來源，不可同時傳 filter_threshold 或 rule_overrides。")
        rules = load_rule_config(game_id, config_path)
    else:
        rules = build_rules(
            game_id,
            filter_threshold=filter_threshold,
            rule_overrides=rule_overrides,
            merge_rule_defaults=merge_rule_defaults,
        )

    # 3. 共同分析&特色分析
    metric_results = {}
    for metric in [*common_metrics(), *adapter.special_metrics()]:
        if metric.metric_id in metric_results:
            continue
        metric_results[metric.metric_id] = metric.compute(canonical, rules)

    summary_text = f"game {game_id} analyzed with schema v{canonical.schema_version}; {len(metric_results)} metrics evaluated"
    
    # 4. 打包成分析結果傳給呼叫端
    return AnalysisBundle(
        game_id=game_id,
        schema_version=canonical.schema_version,
        filter_threshold=float(rules["filter_threshold"]),
        capabilities=canonical.metadata.capabilities,
        metric_results=metric_results,
        summary_text=summary_text,
        evaluation_rules=rules,
    )

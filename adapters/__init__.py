from __future__ import annotations

from .base import GameAdapter


class StormCountAdapter(GameAdapter):
    def special_metrics(self) -> list[object]:
        # 與 common_metrics() 內的倍符指標重複；api 以先出現的 metric 為準，此處僅保持介面、回傳空避免誤導。
        return []


class Storm1801Adapter(StormCountAdapter):
    def special_metrics(self) -> list[object]:
        return [*super().special_metrics()]


class MysteryCountAdapter(GameAdapter):
    def special_metrics(self) -> list[object]:
        from ..metrics import MysteryBoxMultiplierMetric, MysteryBoxTriggerMetric

        return [MysteryBoxTriggerMetric(), MysteryBoxMultiplierMetric()]


class StormFeatureAdapter(GameAdapter):
    def special_metrics(self) -> list[object]:
        from ..metrics import (
            MysteryBoxMultiplierMetric,
            MysteryBoxTriggerMetric,
            SplitSymbolMetric,
            StickySymbolMetric,
            SuperScatterMetric,
        )

        return [
            MysteryBoxTriggerMetric(),
            MysteryBoxMultiplierMetric(),
            SplitSymbolMetric(),
            StickySymbolMetric(),
            SuperScatterMetric(),
        ]


class ClusterAdapter(GameAdapter):
    def special_metrics(self) -> list[object]:
        from ..metrics import PlaceholderSpecialMetric

        return [PlaceholderSpecialMetric("special.cluster_extensions", "board_process", "cluster-specific special metrics are not configured yet")]


class ClusterSpecialSettleAdapter(GameAdapter):
    def special_metrics(self) -> list[object]:
        from ..metrics import PlaceholderSpecialMetric

        return [
            PlaceholderSpecialMetric("special.special_settle", "board_process", "1312 analyzer JSON contract is ready but live raw facts are pending"),
            PlaceholderSpecialMetric("special.special_symbol", "board_process", "1312 analyzer JSON contract is ready but live raw facts are pending"),
        ]


# 註冊清單
ADAPTER_TYPES: dict[int, type[GameAdapter]] = {
    1801: Storm1801Adapter,
    1802: StormCountAdapter,
    1803: MysteryCountAdapter,
    1804: StormFeatureAdapter,
    1310: ClusterAdapter,
    1312: ClusterSpecialSettleAdapter,
}


# 根據 game id 選擇對應的 GameAdapter
def get_adapter(game_id: int) -> GameAdapter:
    if game_id not in ADAPTER_TYPES:
        raise KeyError(f"unsupported game_id: {game_id}")
    return ADAPTER_TYPES[game_id](game_id)

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..metadata import get_game_metadata
from ..types import CanonicalBG, CanonicalData, CanonicalFG, CanonicalSample, GameMetadata


class GameAdapter(ABC):
    game_id: int

    def __init__(self, game_id: int) -> None:
        self.game_id = game_id
        self.metadata = get_game_metadata(game_id)

    # raw data 轉換成模組內標準格式
    def load(self, payload: dict[str, Any]) -> CanonicalData:
        schema_version = int(payload.get("schema_version", 1) or 1)
        bet_mode = int(payload.get("bet_mode", 0) or 0)
        samples = [self._load_sample(match) for match in payload.get("matches", [])]
        # 返回一組轉化後的標準資料
        return CanonicalData(
            schema_version=schema_version, # 
            game_id=self.game_id,
            bet_mode=bet_mode,
            metadata=self.metadata,
            samples=samples,
            raw_payload=payload,
        )

    def capabilities(self):
        return self.metadata.capabilities

    @abstractmethod
    def special_metrics(self) -> list[Any]:
        raise NotImplementedError

    def _load_sample(self, match: dict[str, Any]) -> CanonicalSample:
        common = match.get("common") or {}
        flags = common.get("flags") or {}
        bg_raw = match.get("bg") or {}
        fg_raw = match.get("fg") or {}
        features = match.get("features") or {}

        seed_index = int(common.get("seed_index", match.get("seed_index", match.get("index", 0))) or 0)
        win_x = float(common.get("win_x", match.get("win_x", match.get("multiplier_x", 0.0))) or 0.0)
        seed_weight = float(common.get("seed_weight", match.get("seed_weight", match.get("weight", 0.0))) or 0.0)
        bet = common.get("bet", match.get("bet"))
        total_win = common.get("total_win", match.get("total_win"))
        has_fg = bool(flags.get("has_fg", match.get("has_fg", match.get("has_free_game", False))))
        has_retrigger = bool(flags.get("has_retrigger", match.get("fg_retrigger", match.get("has_fg_retrigger", False))))
        retrigger_round_raw = flags.get("fg_retrigger_round_n")
        if retrigger_round_raw is None:
            # backward compatibility: 舊資料僅有 has_retrigger（是否至少觸發一次）
            fg_retrigger_round_n = 1 if has_retrigger else 0
        else:
            fg_retrigger_round_n = int(retrigger_round_raw or 0)

        bg = CanonicalBG(
            win=self._optional_int(bg_raw.get("win", match.get("bg_win"))),
            scatter_count=self._optional_int(bg_raw.get("scatter_count", match.get("bg_scatter_count"))),
            drop_n=self._optional_int(bg_raw.get("drop_n", match.get("bg_drop_n"))),
            win_symbols=self._int_list(bg_raw.get("win_symbols", match.get("bg_win_syms"))),
            win_counts=self._int_list(bg_raw.get("win_counts", match.get("bg_win_cnts"))),
        )
        fg_wins = self._int_list(fg_raw.get("wins", match.get("fg_wins")))
        fg = CanonicalFG(
            wins=fg_wins,
            actual_round_n=int(fg_raw.get("actual_round_n", len(fg_wins)) or len(fg_wins)),
            drop_ns=self._int_list(fg_raw.get("drop_ns", match.get("fg_drop_ns"))),
            win_symbols=self._int_2d_list(fg_raw.get("win_symbols", match.get("fg_win_syms"))),
            win_counts=self._int_2d_list(fg_raw.get("win_counts", match.get("fg_win_cnts"))),
        )

        if bet is not None:
            bet = int(bet)
        if total_win is not None:
            total_win = int(total_win)

        return CanonicalSample(
            seed_index=seed_index,
            win_x=win_x,
            seed_weight=seed_weight,
            bet=bet,
            total_win=total_win,
            has_fg=has_fg,
            has_retrigger=has_retrigger,
            fg_retrigger_round_n=fg_retrigger_round_n,
            bg=bg,
            fg=fg,
            features=features,
            raw=match,
        )

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        if value is None:
            return None
        return int(value)

    @staticmethod
    def _int_list(value: Any) -> list[int]:
        if not isinstance(value, list):
            return []
        return [int(v) for v in value]

    @staticmethod
    def _int_2d_list(value: Any) -> list[list[int]]:
        if not isinstance(value, list):
            return []
        out: list[list[int]] = []
        for row in value:
            if not isinstance(row, list):
                out.append([])
                continue
            out.append([int(v) for v in row])
        return out

from __future__ import annotations

from .types import BoundaryConfig, CapabilitySet, GameMetadata

COUNT_SYMBOL_MAP = {
    3: "H1",
    4: "H2",
    5: "H3",
    6: "H4",
    7: "L1",
    8: "L2",
    9: "L3",
    10: "L4",
    11: "L5",
}

GAME_METADATA: dict[int, GameMetadata] = {
    1801: GameMetadata(
        game_id=1801,
        name="storm_of_seth_1801",
        capabilities=CapabilitySet(
            has_fg=True,
            has_retrigger=True,
            has_scatter_trigger=True,
            has_drop_chain=True,
            has_multiplier_symbol=True,
            has_symbol_frequency=True,
            win_model="count",
        ),
        symbol_map=COUNT_SYMBOL_MAP,
        base_fg_rounds=15,
        boundaries=BoundaryConfig(bg_max_x=500, fg_max_x=10000),
        notes="Baseline uses normal v3 / bonus config.",
    ),
    1802: GameMetadata(
        game_id=1802,
        name="storm_of_seth2_1802",
        capabilities=CapabilitySet(
            has_fg=True,
            has_retrigger=True,
            has_scatter_trigger=True,
            has_drop_chain=True,
            has_multiplier_symbol=True,
            has_symbol_frequency=True,
            win_model="count",
        ),
        symbol_map=COUNT_SYMBOL_MAP,
        base_fg_rounds=15,
        boundaries=BoundaryConfig(bg_max_x=500, fg_max_x=10000),
    ),
    1803: GameMetadata(
        game_id=1803,
        name="storm_of_seth_1803",
        capabilities=CapabilitySet(
            has_fg=True,
            has_retrigger=True,
            has_scatter_trigger=True,
            has_drop_chain=True,
            has_symbol_frequency=True,
            has_mystery_feature=True,
            win_model="count",
        ),
        symbol_map=COUNT_SYMBOL_MAP,
        base_fg_rounds=15,
        boundaries=BoundaryConfig(bg_max_x=500, fg_max_x=10000),
    ),
    1804: GameMetadata(
        game_id=1804,
        name="storm_of_seth2_1804",
        capabilities=CapabilitySet(
            has_fg=True,
            has_retrigger=True,
            has_scatter_trigger=True,
            has_drop_chain=True,
            has_symbol_frequency=True,
            has_mystery_feature=True,
            has_special_symbol=True,
            has_split_feature=True,
            has_sticky_feature=True,
            has_super_scatter=True,
            win_model="count",
        ),
        symbol_map=COUNT_SYMBOL_MAP,
        base_fg_rounds=15,
        boundaries=BoundaryConfig(bg_max_x=500, fg_max_x=10000),
    ),
    1310: GameMetadata(
        game_id=1310,
        name="viking_age_1310",
        capabilities=CapabilitySet(
            has_fg=True,
            has_scatter_trigger=True,
            has_drop_chain=True,
            has_multiplier_symbol=True,
            has_symbol_frequency=True,
            win_model="cluster",
        ),
        base_fg_rounds=15,
        notes="Cluster/cascade game; special feature metrics can be extended later.",
    ),
    1312: GameMetadata(
        game_id=1312,
        name="game_1312_contract",
        capabilities=CapabilitySet(
            has_fg=True,
            has_scatter_trigger=True,
            has_drop_chain=True,
            has_symbol_frequency=True,
            has_special_symbol=True,
            has_special_settle=True,
            win_model="cluster",
        ),
        base_fg_rounds=15,
        notes="Contract-first metadata from 1312 planning document; live analyzer JSON pending.",
    ),
}

# 取得遊戲 metadata
def get_game_metadata(game_id: int) -> GameMetadata:
    if game_id not in GAME_METADATA:
        raise KeyError(f"unsupported game_id: {game_id}")
    return GAME_METADATA[game_id]

from dataclasses import dataclass, field
from collections.abc import Mapping
from typing import Literal

import numpy as np


ENTRY_FEE = 100_000
BID_STEP = 500_000
STARTING_BID = 600_000
BOARD_CAPACITY = 120
MAX_FINAL_BIDS = 5
FINAL_BID_BUFFER = 150_000
MAX_SNIPE_FEE = 150_000
SNIPE_MIN_PROFIT = 1_500_000


@dataclass(frozen=True)
class TierRules:
    """Per-arena bidding parameters, taken from ZZZAuctionAdvisor's tier_rules.

    The plugin used to hard-code 富豪场 values.  A match in 新贵场 has a
    different entry fee, starting bid and bid step, so bidding on the 富豪场
    grid there would submit illegal quotes.  ``set_active_tier`` switches the
    values every bidding helper reads.
    """
    key: str
    name: str
    entry_fee: int
    start_bid: int
    bid_step: int
    clue_hard_max: int
    rush_fees: Mapping[int, int]


TIER_RULES: dict[str, TierRules] = {
    'vip': TierRules('vip', '富豪场', 100_000, 600_000, 500_000, 32_000,
                     {2: 300_000, 3: 200_000, 4: 100_000}),
    'mid': TierRules('mid', '新贵场', 50_000, 250_000, 250_000, 18_000,
                     {2: 150_000, 3: 100_000, 4: 50_000}),
}
# ZZZ's tier_rules gives 大众场 the same numbers as 新贵场 and its
# infer_tier_from_state never returns it, so it shares the mid rules.
TIER_RULES['low'] = TIER_RULES['mid']

_ACTIVE: TierRules = TIER_RULES['vip']


def active_rules() -> TierRules:
    """Rules of the arena currently being played."""
    return _ACTIVE


def set_active_tier(key: str | None) -> TierRules:
    """Switch the active arena; unknown or missing keys keep 富豪场."""
    global _ACTIVE
    _ACTIVE = TIER_RULES.get(key or '', TIER_RULES['vip'])
    return _ACTIVE


def final_bid_window(remaining: int, target: int | None = None, cap: int | None = None) -> int:
    """Let rivals consume clock extensions when our remaining bids are scarce."""
    if remaining <= 0:
        return 0
    step = active_rules().bid_step
    if target is not None and cap is not None and target < cap:
        if remaining <= 3 or cap - target >= remaining * step:
            return 2
    return 3

Phase = Literal['buy', 'public', 'clue', 'final', 'settlement', 'unknown']


@dataclass(frozen=True)
class Clue:
    slot: int
    text: str
    price: int
    button: tuple[int, int]
    highest: int | None = None


@dataclass(frozen=True)
class Evidence:
    display_range: tuple[int, int] | None = None
    category_totals: dict[str, int] = field(default_factory=dict)
    grade_totals: dict[str, int] = field(default_factory=dict)
    largest_item: int = 0
    candidate_average: int | None = None
    board_low: int = 0
    board_prediction: int | None = None
    whole_total: int | None = None
    board_bid_value: int | None = None
    board_supported_prediction: int | None = None
    final_bid_buffer_allowed: bool = False
    board_cells: int | None = None
    # ZZZAuctionAdvisor bridge: when set, estimate()/bid_value() return these
    # directly instead of the tycoon board fields above.
    zzz_estimate: tuple[int, int] | None = None
    zzz_bid_value: int | None = None
    zzz_upper: int | None = None

    def display_guidance(self) -> tuple[int, float]:
        if self.display_range is None or self.board_supported_prediction is None:
            return 0, 0.0
        guide = max(self.board_supported_prediction, self.display_range[1])
        if self.board_cells is None or self.board_cells >= 70:
            return guide, 0.75
        if self.board_cells < 55:
            return guide, 0.62
        return guide, 0.62 + 0.13 * (self.board_cells - 55) / 15.0

    def estimate(self) -> tuple[int, int] | None:
        if self.zzz_estimate is not None:
            return self.zzz_estimate
        if self.whole_total is not None:
            return self.whole_total, self.whole_total
        # The grade and category groups overlap. Never add the two subtotals.
        proven = max(sum(self.category_totals.values()), sum(self.grade_totals.values()),
                     self.largest_item, self.board_low)
        if self.board_prediction is not None:
            low = max(proven, self.display_range[0] if self.display_range else 0)
            prediction = self.board_prediction
            guide, ratio = self.display_guidance()
            prediction -= round(max(0, prediction - guide) * ratio)
            return low, max(low, prediction)
        if self.display_range is None:
            return (proven, proven) if proven else None
        displayed_low, displayed_high = self.display_range
        low = max(proven, displayed_low)
        # Candidate average can contain the very same items as the displayed range.
        uncertainty = min((displayed_high - displayed_low) * 35 // 100,
                          max(active_rules().bid_step, displayed_low // 2))
        prediction = displayed_low + uncertainty
        return low, max(low, prediction)

    def bid_value(self) -> int | None:
        if self.zzz_bid_value is not None:
            return self.zzz_bid_value
        estimate = self.estimate()
        if estimate is None:
            return None
        low, prediction = estimate
        if self.board_bid_value is not None:
            basis = min(prediction, max(low, self.board_bid_value))
            if self.final_bid_buffer_allowed and self.board_supported_prediction is not None:
                supported = min(prediction, self.board_supported_prediction)
                basis += min(FINAL_BID_BUFFER, max(0, supported - basis))
            return basis
        return min(prediction, low + active_rules().bid_step)


@dataclass(frozen=True)
class Limits:
    auto_actions: bool = False
    clue_budget: int = 100_000
    bid_limit: int = 0
    profit: int = 500_000
    show_hud: bool = True
    auto_snipe: bool = True
    supplemental_bid: bool = False
    learned_clues: bool = False

    def cap(self, evidence: Evidence, spend: int | None, balance: int | None) -> int | None:
        usable = evidence.bid_value()
        if usable is None or spend is None or balance is None:
            return None
        cap = max(0, min(balance, usable - max(active_rules().entry_fee, spend) - self.profit))
        return min(cap, self.bid_limit) if self.bid_limit > 0 else cap


def should_trigger_snipe(
    *, round_no: int | None, board_cells: int, has_large_spread: bool, private_clue_wins: int,
    bid_value: int | None, ev_cap: int | None, balance: int | None, snipe_cost: int | None,
    spend: int | None, whole_total: int | None = None, exact_total: int = 0, auto_snipe: bool = True,
) -> bool:
    """Assess an early auction using fee-adjusted cap and independently supported value."""
    rules = active_rules()
    if (not auto_snipe or round_no not in (2, 3) or not 0 < board_cells < 65
            or has_large_spread or private_clue_wins < 1
            or snipe_cost is None or not 0 < snipe_cost <= rules.rush_fees.get(round_no or 0, MAX_SNIPE_FEE)
            or ev_cap is None or ev_cap < 5_500_000 or spend is None or spend < 0
            or balance is None or balance < ev_cap + snipe_cost + rules.entry_fee):
        return False
    supported = bid_value or 0
    if supported < 6_200_000 + snipe_cost and (whole_total or 0) < 8_500_000 and exact_total < 4_500_000:
        return False
    return (max(supported, whole_total or 0, exact_total) - spend - snipe_cost
            - rules.entry_fee - ev_cap >= SNIPE_MIN_PROFIT)


def clue_priority(text: str) -> int:
    total = any(word in text for word in ('总价值', '总价', '价值总和'))
    high_grade = any(word in text for word in ('z级', 's级', '最高品质', '最高稀有度'))
    if '最高价值' in text and any(word in text for word in ('完整', '信息', '揭示', '情报')):
        return 5
    if total:
        return 5 if high_grade else 4
    if '所有藏品' in text and any(word in text for word in ('均价', '平均单件价值')):
        return 4
    if high_grade and any(word in text for word in ('数量', '件数', '件藏品', '完整', '轮廓', '品类', '占格')):
        return 3
    if any(word in text for word in ('平均', '数量', '完整', '品质', '品类', '类型', '轮廓', '占格')):
        return 2
    return 0


def choose_clue(
    clues: tuple[Clue, ...], remaining: int, budget: int, tracked_slot: int | None = None,
    reserved: int = 0, *, priorities: Mapping[str, int] | None = None, price_limits: Mapping[str, int] | None = None,
    sort_keys: Mapping[int, tuple[int, ...]] | None = None,
) -> Clue | None:
    choices = []
    for clue in clues:
        priority = clue_priority(clue.text) if priorities is None else priorities[clue.text]
        limit = price_limits.get(clue.text) if price_limits is not None else None
        if clue_rejection(clue, priority, limit, remaining, budget, tracked_slot, reserved):
            continue
        key = sort_keys[clue.slot] if sort_keys is not None and clue.slot in sort_keys else clue_sort_key(clue, priority)
        choices.append((key, clue))
    return max(choices, key=lambda pair: pair[0])[1] if choices else None


def clue_reveal_count(text: str) -> int:
    return next((n for n in range(8, 0, -1) if f'显示{n}件' in text), 1)


def clue_sort_key(clue: Clue, priority: int) -> tuple[int, int, int, int]:
    return priority, clue_reveal_count(clue.text), -clue.price, -clue.slot


def clue_rejection(clue: Clue, priority: int, price_limit: int | None, remaining: int, budget: int,
                   tracked_slot: int | None, reserved: int) -> str | None:
    if priority == 0:
        return '当前证据下无需购买'
    if tracked_slot is not None and clue.slot != tracked_slot:
        return '本轮在跟另一张线索'
    if price_limit is not None and clue.price > price_limit:
        return '超过信息限价'
    if clue.price > budget * min(priority, 5) // 5 or clue.price > remaining + reserved:
        return '超过线索预算'
    if tracked_slot is not None:
        if clue.highest is None:
            return '等待读取最新最高价'
        if clue.highest <= reserved:
            return '尚未被超价'
        if clue.price <= clue.highest:
            return '等待游戏刷新下一口'
    return None


def next_bid_price(highest: int | None, starting: int | None = STARTING_BID,
                   own_highest: int | None = None) -> int | None:
    """Return the next executable quote. Zero means nobody has bid yet."""
    rules = active_rules()
    if starting is None:
        starting = rules.start_bid
    if highest is None or highest < 0:
        return None
    if highest == 0:
        return starting if starting is not None and starting > 0 else None
    if highest == own_highest:
        return None
    return highest + rules.bid_step


def scenario_rival_quotes(rival_bids: np.ndarray, *, rival_highest: int | None = None) -> np.ndarray:
    """Floor modeled rival ceilings to legal quotes and respect any observed quote."""
    rules = active_rules()
    anchor = rival_highest if rival_highest and rival_highest >= rules.start_bid else rules.start_bid
    bids = anchor + (rival_bids - anchor) // rules.bid_step * rules.bid_step
    return np.maximum(np.where(rival_bids >= anchor, bids, 0), rival_highest or 0)


def scenario_bid_prices(rival_bids: np.ndarray, *, rival_highest: int | None = None) -> np.ndarray:
    """Return the minimum winning quote for each modeled rival ceiling."""
    rules = active_rules()
    quotes = scenario_rival_quotes(rival_bids, rival_highest=rival_highest)
    return np.where(quotes > 0, quotes + rules.bid_step, rules.start_bid)


def next_bid(highest: int | None, starting: int | None, cap: int | None,
             remaining: int | None, own_highest: int | None) -> int | None:
    if cap is None or remaining is None or remaining <= 0:
        return None
    target = next_bid_price(highest, starting, own_highest)
    return target if target is not None and target <= cap else None


def supplemental_quote(frame, profit):
    """One legal step only when the normal automatic policy would pass."""
    rules = active_rules()
    quote = frame.get('highest')
    if (frame.get('base_cap', frame.get('cap')) != 0 or frame.get('leader_is_self') is not False
            or (frame.get('valuation') or {}).get('whole_total') is not None
            or not quote or quote < 4_100_000 or (quote - rules.start_bid) % rules.bid_step
            or quote != frame.get('rival_highest_seen') or not 1 <= (frame.get('seconds') or 0) <= 5
            or not 2 <= (frame.get('remaining') or 0) <= MAX_FINAL_BIDS
            or frame.get('spend') is None or frame['spend'] < rules.entry_fee):
        return None
    target = quote + rules.bid_step
    if (frame.get('balance') or 0) < target or (frame.get('own_offer') or 0) >= quote:
        return None
    trial = frame.get('terminal_shadow') or {}
    scenario = frame.get('scenario_summary') or {}
    hud = frame.get('hud') or {}
    cost = target + frame['spend']
    # Keep the user's profit reserve even in the lower tenth of projected
    # scenarios and discount half the contribution from unseen Z items.
    conservative = (scenario.get('p10') or 0) - .5 * (scenario.get('unseen_z_mean') or 0)
    if 'risk_prediction' in frame and (frame['risk_prediction'] or 0) < cost + profit:
        return None
    if min(conservative, hud.get('prediction') or 0) < cost + profit:
        return None
    if min(trial.get('aa60') or 0, trial.get('aa60_sim') or 0) < cost + max(profit, 2 * rules.bid_step):
        return None
    return target

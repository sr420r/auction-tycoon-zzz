# -*- coding: utf-8 -*-
"""Bridge between auction_tycoon's data model and the ZZZAuctionAdvisor engine.

Only valuation numbers change: the tycoon board, facts, scenario distribution,
VOI, OCR and state machine stay untouched.  The ZZZ engine returns:

    ev_total   expected box value
    p15        conservative tenth percentile
    p85        upper percentile
    max_bid    snapped bid ceiling (already minus entry fee / spent / reserve)
    raw_cap    unsnapped ceiling

These are mapped onto a ``BoardValue``:

    prediction            = ev_total
    low                   = p15
    upper                 = p85
    bid_value             = max_bid
    supported_prediction  = ev_total (keeps display guidance from cutting ev_total)

The board keeps tycoon's own bookkeeping fields (items, cells, priced,
grade_cells, category_means, premium ranges, whole_total) so the clue policy,
recorder and UI keep working.
"""
from __future__ import annotations

import logging
import re

from . import zzz_engine_client as zzz

log = logging.getLogger(__name__)

# ZZZ board coordinate system: 10 rows x 12 columns = 120 cells.
_ROWS, _COLS = 10, 12
# Same shape list the ZZZAuctionAdvisor vision module enumerates for dashed items.
_ALL_SHAPES = ((1, 1), (1, 2), (2, 1), (2, 2), (2, 3),
               (3, 2), (3, 3), (3, 4), (4, 3))

ZZZ_TIER = 'vip'
TIER_NAMES = {'low': '大众场', 'mid': '新贵场', 'vip': '富豪场'}

# ZZZ infers the tier from objective on-screen numbers only (see
# tier_rules.infer_tier_from_state): shop clue unit price and the final-bid
# step.  The same thresholds are reproduced here so the plugin can label the
# panel before the first evaluation arrives.
CLUE_PRICE_VIP = 5_500
CLUE_PRICE_MID = (1_500, 4_500)
BID_STEP_VIP = 500_000
BID_STEP_MID = 250_000

_FULLWIDTH_GROUPED = re.compile(r'\d{1,3}(?:，\d{3})+')


def _feasible_shapes(r0: int, c0: int, black: list[list[bool]]) -> list[list[int]]:
    """Mirror ZZZAuctionAdvisor's dashed-shape feasibility test.

    A shape fits when some window of that size can be placed so that it covers
    the dashed anchor cell plus only still-unknown cells (``w*h-1`` dark cells).
    """
    found: list[list[int]] = []
    for w, h in _ALL_SHAPES:
        ok = False
        for pr in range(max(0, r0 - h + 1), min(_ROWS - h, r0) + 1):
            for pc in range(max(0, c0 - w + 1), min(_COLS - w, c0) + 1):
                dark = sum(1 for r in range(pr, pr + h) for c in range(pc, pc + w) if black[r][c])
                if dark == w * h - 1:
                    ok = True
                    break
            if ok:
                break
        if ok:
            found.append([w, h])
    return found or [[1, 1]]


def board_state(board, *, round_num: int, spent: int, tier: str,
                stage: str = 'final_bid', bid_step: int | None = None,
                bids: list | None = None, est_low: int | None = None,
                est_high: int | None = None) -> dict:
    """Convert an auction_tycoon board tuple into a ZZZ evaluate_board state."""
    occupied: set[tuple[int, int]] = set()
    for item in board:
        cells = getattr(item, 'visible_cells', ()) or ()
        occupied.update((int(r), int(c)) for r, c in cells)
    black = [[(r, c) not in occupied for c in range(_COLS)] for r in range(_ROWS)]

    items = []
    for item in board:
        cells = getattr(item, 'visible_cells', ()) or ()
        dashed = not bool(getattr(item, 'outline_confirmed', False))
        if dashed:
            row = int(getattr(item, 'row', 0) or 0)
            col = int(getattr(item, 'col', 0) or 0)
            w, h, n_cells = 1, 1, 1
        else:
            row = int(getattr(item, 'row', 0) or 0)
            col = int(getattr(item, 'col', 0) or 0)
            w = int(getattr(item, 'width', None) or 1)
            h = int(getattr(item, 'height', None) or 1)
            n_cells = int(getattr(item, 'cells', None) or max(1, len(cells)))
        rec = {
            'r': row,
            'c': col,
            'w': w,
            'h': h,
            'cells': n_cells,
            'rarity': (getattr(item, 'grade', None) or 'U'),
            'dashed': dashed,
            'category': getattr(item, 'category', None),
        }
        if dashed:
            rec['feasible_shapes'] = _feasible_shapes(row, col, black)
        exact = getattr(item, 'exact_price', None)
        if exact is not None:
            rec['exact_value'] = int(exact)
            rec['full_info'] = True
        items.append(rec)
    known = len(occupied)
    zzz_board = {
        'items': items,
        'unknown_cells': max(0, _ROWS * _COLS - known),
        'revealed_cells': min(_ROWS * _COLS, known),
        'has_chat_sticker': False,
    }
    state = {
        'stage': stage,
        'board': zzz_board,
        'round_num': int(round_num or 0),
        'spent': int(spent or 0),
        'bid_step': int(bid_step if bid_step is not None else _tier_step(tier)),
        'board_occluded': False,
        'est_low': est_low,
        'est_high': est_high,
    }
    if bids:
        state['bids'] = list(bids)
    return state


def _tier_step(tier: str) -> int:
    return BID_STEP_VIP if tier == 'vip' else BID_STEP_MID


def tier_name(tier: str | None) -> str:
    """Chinese tier label used by ZZZ's panel."""
    return TIER_NAMES.get(tier or '', '未识别')


def infer_tier(*, clue_prices=(), bid_step: int | None = None, bids=(),
               lobby_text: str = '', stage: str = '') -> str | None:
    """Reproduce tier_rules.infer_tier_from_state from what the plugin reads.

    Lobby wording wins when present; otherwise the shop clue unit price and the
    final-bid step decide, exactly as ZZZ does.  Returns None when nothing on
    screen identifies the tier yet.

    ``stage`` matters: ZZZ reads the clue price only in the ``buy`` phase.  In
    ``clue_bid`` the visible number is the next bid, not a unit price, and 富豪场
    bids of 1,500-4,500 would otherwise be read as 新贵场.
    """
    if '富豪场' in lobby_text:
        return 'vip'
    if '新贵场' in lobby_text:
        return 'mid'
    if '大众场' in lobby_text:
        return 'low'
    if stage == 'buy':
        prices = [int(p) for p in clue_prices if p]
        if any(p >= CLUE_PRICE_VIP for p in prices):
            return 'vip'
        if prices and all(CLUE_PRICE_MID[0] <= p <= CLUE_PRICE_MID[1] for p in prices):
            return 'mid'
    if stage in ('', 'final_bid'):
        if bid_step == BID_STEP_VIP:
            return 'vip'
        quotes = [int(b) for b in bids if b and int(b) > 0]
        if any(b % BID_STEP_MID != 0 for b in quotes):
            return 'vip'
        if bid_step == BID_STEP_MID:
            return 'mid'
    return None


def evaluate_aero(state: dict, text_clues: list[str], *, agent_mode: str = 'general',
                  max_round: int = 4, tier: str = 'mid',
                  risk_mode: str = 'conservative') -> dict | None:
    """Call the ZZZ engine; returns None when unavailable."""
    return zzz.evaluate(state, text_clues, agent_mode, max_round, tier, risk_mode)


def fill_board_value(value, result: dict, *, tier: str = ZZZ_TIER):
    """Return a replacement BoardValue carrying the ZZZ valuation.

    ``value`` is tycoon's own BoardValue for bookkeeping fields (items, cells,
    priced, grade_cells, category_means, premium ranges, whole_total, ...).
    """
    from dataclasses import replace

    ev_total = int(result.get('ev_total') or 0)
    # The worker can hand back either the raw ZZZ keys or the compact
    # low/upper aliases used by the app cache.
    p15 = int(result.get('p15') or result.get('low') or 0)
    p85 = int(result.get('p85') or result.get('upper') or 0)
    max_bid = int(result.get('max_bid') or 0)
    return replace(
        value,
        prediction=ev_total,
        low=min(p15, ev_total) if p15 else ev_total,
        upper=p85 or ev_total,
        bid_value=max_bid,
        # Must be >= ev_total: Evidence.display_guidance otherwise cuts the
        # prediction back towards the displayed range on under-covered boards.
        supported_prediction=ev_total,
    )


def summarize(value, result: dict, *, tier: str = ZZZ_TIER):
    """Alias kept for readability at call sites."""
    return fill_board_value(value, result, tier=tier)


def _clean_source(text: str) -> str:
    text = (text or '').strip().replace('\r', '').replace('\n', '')
    for prefix in ('公共线索：', '公共线索:', '个人线索：', '个人线索:', '竞拍线索：', '竞拍线索:', '线索：', '线索:'):
        if text.startswith(prefix):
            text = text[len(prefix):]
    text = text.strip()
    # OCR sometimes emits a full-width comma inside a number ("129，350");
    # ZZZ's parser would read that as 129.  Normalise digit groups only.
    text = _FULLWIDTH_GROUPED.sub(lambda m: m.group(0).replace('，', ','), text)
    while text and text[-1] in '。.、,，':
        text = text[:-1]
    return text


_AMOUNT_TAIL = re.compile(r'价值为\s*([0-9][0-9,.]*万?)')


def _amount_token(source: str) -> str | None:
    """Return the displayed amount token from an OCR average/value sentence.

    Keeping the original decimals lets ZZZ apply its own rounding band instead
    of the already-rounded integer stored on the tycoon Fact.
    """
    text = _FULLWIDTH_GROUPED.sub(lambda m: m.group(0).replace('，', ','), source or '')
    text = text.replace('．', '.')
    match = _AMOUNT_TAIL.search(text)
    if match is None:
        return None
    token = match.group(1).rstrip(',.')
    return token or None


def _source_average(source: str, metric: str, group: str, scope: str) -> str | None:
    """Rebuild a canonical sentence carrying the OCR's exact displayed amount."""
    token = _amount_token(source)
    if token is None:
        return None
    if scope == 'category':
        return f'{group}类藏品的平均单件价值为{token}'
    if scope == 'grade':
        return f'所有{group}级藏品的平均单件价值为{token}'
    if scope == 'size':
        return f'所有占格恰好为{group}格的藏品，其平均单件价值为{token}'
    return None


def zzz_fact_texts(facts, *, precision: dict | None = None) -> list[str]:
    """Translate tycoon Facts into canonical clue texts understood by ZZZ.

    Returns only sentences whose meaning can be represented exactly; every
    unknown fact is dropped (ZZZ then simply does not use it).  For per-item
    averages the original OCR sentence is preferred when available so ZZZ sees
    the same decimal precision it would from its own capture.
    """
    texts: list[str] = []
    for fact in facts:
        scope, group, metric, value = fact.scope, fact.group, fact.metric, fact.value
        source = None
        if metric == 'per_item' and precision:
            key = '|'.join((scope, group, metric))
            records = (precision.get(key) or {}).get(str(value)) or []
            for row in records:
                source = _source_average(row.get('source_text') or '', metric, group, scope)
                if source:
                    break
        if source:
            texts.append(source)
            continue
        if scope == 'category':
            if metric == 'complete':
                texts.append(f'已揭示{group}品类下全部藏品的品质和轮廓')
            elif metric == 'attrs_revealed':
                texts.append(f'已揭示{group}品类下全部藏品的品质与品类信息')
            elif metric == 'total':
                texts.append(f'{group}类藏品的总价值为{value}')
            elif metric == 'per_item':
                texts.append(f'{group}类藏品的平均单件价值为{value}')
        elif scope == 'grade':
            if metric == 'highest_grade':
                texts.append(f'最高品质为{group}')
            elif metric == 'complete':
                # "已揭示S级藏品的品质和轮廓" is not parsed by ZZZ; the
                # equivalent outline-scope statement is.
                texts.append(f'显示所有{group}级藏品的轮廓')
            elif metric == 'count':
                texts.append(f'所有{group}级藏品的总数量为{value}件')
            elif metric == 'cells':
                texts.append(f'所有{group}级藏品的总占格数为{value}格')
            elif metric == 'total':
                texts.append(f'所有{group}级藏品的总价值为{value}')
            elif metric == 'per_item':
                texts.append(f'所有{group}级藏品的平均单件价值为{value}')
        elif scope == 'size' and metric == 'per_item':
            texts.append(f'占格恰好为{group}格的藏品，其平均单件价值为{value}')
        elif scope == 'all':
            if metric == 'known_item':
                # Tycoon merges "最高品质/占格最多/最高价值藏品的价值" into one
                # fact; 23 of 24 observed cards were the "占格最多" variant.
                texts.append(f'占格最多藏品的价值为{value}')
            elif metric == 'max_price':
                texts.append(f'最高价值藏品的价值为{value}')
            elif metric == 'count':
                texts.append(f'所有藏品的总数量为{value}件')
    return texts


def compute_state(board, facts, *, round_num: int, spent: int, tier: str,
                  final: bool = False, bids: list | None = None,
                  risk_mode: str = 'conservative', agent_mode: str = 'general',
                  max_round: int | None = None, display_range: tuple[int, int] | None = None,
                  precision: dict | None = None) -> dict | None:
    """One-shot evaluation: build state, send texts, return the ZZZ result."""
    est_low = est_high = None
    if display_range is not None:
        est_low, est_high = int(display_range[0]), int(display_range[1])
    state = board_state(
        board, round_num=round_num, spent=spent, tier=tier,
        stage='final_bid' if final else 'buy', bids=bids,
        est_low=est_low, est_high=est_high,
    )
    texts = zzz_fact_texts(facts, precision=precision)
    mr = round_num if max_round is None else max_round
    return evaluate_aero(state, texts, agent_mode=agent_mode, max_round=mr,
                         tier=tier, risk_mode=risk_mode)


def rush_advice(board, facts, result, *, round_num: int, spent: int, tier: str,
                display_range: tuple[int, int] | None = None,
                precision: dict | None = None, fee: int = 0,
                bids: list | None = None, is_leading: bool = False,
                bid_quota: int | None = None) -> dict | None:
    """Ask the ZZZ engine whether an early buy is worthwhile right now."""
    if not result:
        return None
    state = board_state(
        board, round_num=round_num, spent=spent, tier=tier, stage='rush',
        est_low=display_range[0] if display_range else None,
        est_high=display_range[1] if display_range else None,
        bids=bids,
    )
    if is_leading:
        state['is_leading'] = True
    if bid_quota is not None:
        state['bid_quota'] = int(bid_quota)
    prediction = {
        'ev_total': result.get('ev_total'), 'p15': result.get('p15'),
        'p85': result.get('p85'), 'box_std': result.get('box_std', 0),
        'max_bid': result.get('max_bid'), 'raw_cap': result.get('raw_cap'),
        'known_pct': result.get('known_pct', 0),
        'facts': result.get('facts') or {},
    }
    return zzz.rush(state, prediction, spent, tier, fee=fee)


_GRADE_LETTERS = {'z': 'Z', 's': 'S', 'a': 'A', 'b': 'B', 'c': 'C'}
_LOWER_GRADE = re.compile(r'(?<![A-Za-z])([zsabc])级')


def clue_text(text: str) -> str:
    """Normalise a tycoon clue title into the form ZZZ's parser expects.

    Tycoon's OCR keeps grade letters lower-case ("所有z级藏品...") and the
    question mark half-width; ZZZ's ``_info141`` only recognises the upper-case
    and full-width variants, so those two are rewritten.  Nothing else changes.
    """
    out = (text or '').strip()
    out = _LOWER_GRADE.sub(lambda m: _GRADE_LETTERS[m.group(1)] + '级', out)
    out = out.replace('?', '？')
    return out


def clue_scores(board, facts, result, clues, *, stage: str, round_num: int, spent: int,
                tier: str, agent_mode: str = 'general',
                display_range: tuple[int, int] | None = None,
                precision: dict | None = None, acquired: list[str] | None = None,
                leading_slots: tuple[int, ...] = (), bought_slots: tuple[int, ...] = ()) -> dict | None:
    """Score the visible clue cards with ZZZ's own clue engine.

    ``stage`` is ``'buy'`` (fixed price purchase) or ``'clue_bid'`` (auction).
    Returns ZZZ's row list; each row carries ``score`` / ``limit`` /
    ``importance`` / ``blocked`` / ``skip`` / ``reason`` for one card.
    ``None`` means the engine was unavailable.
    """
    if not result or not clues:
        return None
    state = board_state(
        board, round_num=round_num, spent=spent, tier=tier, stage=stage,
        est_low=display_range[0] if display_range else None,
        est_high=display_range[1] if display_range else None,
    )
    options = _clue_options(clues, stage=stage, leading_slots=leading_slots, bought_slots=bought_slots)
    state['clues' if stage == 'buy' else 'clue_bids'] = options
    if acquired:
        state['_lines141'] = list(acquired)
    rows = zzz.clue_scores(state, result, stage=stage, agent_mode=agent_mode, tier=tier)
    if not rows:
        return None
    # ZZZ numbers its rows by position (1-based) and drops cards whose title it
    # cannot parse, so the row order is not the card order.  Match each row
    # back to its card by title and carry the plugin's own slot on the row.
    pending = list(options)
    matched = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = re.sub(r'\s+', '', str(row.get('text') or ''))
        card_slot = None
        for index, option in enumerate(pending):
            if re.sub(r'\s+', '', option['text']) == title:
                card_slot = option['slot']
                pending.pop(index)
                break
        matched.append(dict(row, card_slot=card_slot))
    return matched or None


def _clue_options(clues, *, stage: str, leading_slots=(), bought_slots=()) -> list[dict]:
    """Clue cards in the option shape ZZZ's clue engine reads."""
    options = []
    for clue in clues:
        slot = int(getattr(clue, 'slot', 0) or 0)
        price = getattr(clue, 'price', None)
        highest = getattr(clue, 'highest', None)
        option = {'slot': slot, 'text': clue_text(getattr(clue, 'text', '')),
                  'btn_enabled': True, 'bought': slot in bought_slots}
        if stage == 'clue_bid':
            option['cur_bid'] = int(highest or 0)
            option['next_bid'] = int(price or 0)
            option['leading'] = slot in leading_slots
        else:
            option['price'] = int(price or 0)
        options.append(option)
    return options


def panel_advice(board, facts, *, stage: str, round_num: int, spent: int, tier: str,
                 agent_mode: str = 'general', risk_mode: str = 'conservative',
                 display_range: tuple[int, int] | None = None,
                 precision: dict | None = None, clues=(), bids=None,
                 leading_slots=(), bought_slots=()) -> dict | None:
    """Ask ZZZ for its own panel advice: headline / detail / color / ev / clue rows.

    The numbers come from the same engine call the decision path uses; this only
    adds ZZZ's wording and the per-card clue rows for display.
    """
    est_low = est_high = None
    if display_range is not None:
        est_low, est_high = int(display_range[0]), int(display_range[1])
    state = board_state(
        board, round_num=round_num, spent=spent, tier=tier, stage=stage,
        bids=bids, est_low=est_low, est_high=est_high,
    )
    options = _clue_options(clues, stage=stage, leading_slots=leading_slots,
                            bought_slots=bought_slots) if clues else []
    if options and stage in ('buy', 'clue_bid'):
        state['clues' if stage == 'buy' else 'clue_bids'] = options
    return zzz.panel(
        state, zzz_fact_texts(facts, precision=precision), agent_mode=agent_mode,
        max_round=int(round_num or 0), tier=tier, risk_mode=risk_mode, stage=stage,
    )

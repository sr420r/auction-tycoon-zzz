# -*- coding: utf-8 -*-
"""ZZZ Auction Advisor valuation worker.

Runs under a Python 3.12 interpreter (the bytecode of the ZZZAuctionAdvisor
engine is 3.12 bytecode). Reads JSON lines on stdin, writes JSON lines on
stdout. Each request is one object:

    {"id": 1, "op": "evaluate", "state": {...}, "text_clues": [...],
     "agent_mode": "general", "max_round": 4, "tier": "vip",
     "risk_mode": "conservative"}

and each response is:

    {"id": 1, "ok": true, "result": {...}}

The worker is intentionally dependency free (no numpy needed for the
valuation path; a stub module is installed only when real numpy is missing).

The bundled engine modules are imported with Python's own sourceless loader,
so this file contains no deserialization or dynamic execution of its own.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE_DIR = os.path.join(HERE, 'zzz_engine')
if not os.path.isdir(ENGINE_DIR):
    ENGINE_DIR = HERE


def _engine_file(name):
    """Locate a bundled engine module file.

    The shipped files carry a standard ``.pyc`` header and use the ``.dat``
    suffix so the plugin archive can be checked without unpacking compiled
    caches; ``.pyc`` / ``.bin`` layouts are still looked up.
    """
    for suffix in ('.dat', '.pyc', '.bin'):
        path = os.path.join(ENGINE_DIR, name + suffix)
        if os.path.isfile(path):
            return path
    return os.path.join(ENGINE_DIR, name + '.dat')


def _load_engine_module(name):
    """Import one bundled engine module through the standard import machinery.

    ``SourcelessFileLoader`` is what ``import`` itself uses for bytecode-only
    modules, so the engine is loaded exactly like a compiled module would be.
    ``__file__`` is pointed at the plugin directory, the value the engine's
    own path helpers expect (``strategy`` derives directories from it).
    """
    loader = importlib.machinery.SourcelessFileLoader(name, _engine_file(name))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = os.path.join(HERE, name + '.py')
    sys.modules[name] = module
    loader.exec_module(module)
    return module


def _install_numpy_stub():
    try:
        import numpy  # noqa: F401
        return
    except Exception:
        pass

    class _Arr(list):
        def sum(self, *a, **k):
            return 0

        def dot(self, *a, **k):
            return 0

    stub = types.ModuleType('numpy')
    stub.__version__ = '0.0-stub'
    stub.ndarray = _Arr
    stub.float16 = 'float16'
    stub.float32 = 'float32'
    stub.float64 = 'float64'
    stub.int32 = 'int32'
    stub.int64 = 'int64'
    stub.bool_ = 'bool_'
    stub.frombuffer = lambda *a, **k: None
    stub.array = lambda *a, **k: _Arr(a[0]) if a and isinstance(a[0], (list, tuple)) else _Arr()
    stub.asarray = lambda *a, **k: _Arr(a[0]) if a and isinstance(a[0], (list, tuple)) else _Arr()
    stub.zeros = lambda *a, **k: _Arr()
    stub.ones = lambda *a, **k: _Arr()
    stub.arange = lambda *a, **k: _Arr()
    stub.linspace = lambda *a, **k: _Arr()
    stub.maximum = lambda a, b: a
    stub.minimum = lambda a, b: a
    stub.where = lambda *a, **k: None
    stub.sqrt = lambda x: x
    stub.exp = lambda x: x
    stub.log1p = lambda x: x
    stub.abs = lambda x: x
    stub.clip = lambda a, *k: a
    stub.round = lambda a, *k: a
    stub.dot = lambda a, b: 0
    stub.stack = lambda *a, **k: _Arr()
    stub.concatenate = lambda *a, **k: _Arr()
    stub.unique = lambda a: _Arr()
    stub.isfinite = lambda a: True
    stub.random = types.SimpleNamespace(
        default_rng=lambda *a, **k: None, seed=lambda *a, **k: None,
        normal=lambda *a, **k: 0.0, choice=lambda *a, **k: None,
        random=lambda *a, **k: 0.0,
    )
    stub.linalg = types.SimpleNamespace(norm=lambda x: 0, solve=lambda *a: None)
    sys.modules['numpy'] = stub


def _install_modules():
    _install_numpy_stub()

    build_config = types.ModuleType('build_config')
    build_config.MID_MIYABI_ONLY = False
    sys.modules['build_config'] = build_config

    # The bootstrap registers its own submodules when it is imported.
    before = set(sys.modules)
    _load_engine_module('auction_capture_bootstrap')
    # Modules the bootstrap creates have no ``__file__``; give them the value
    # the engine's path helpers expect.  Only bare modules are touched, so
    # standard library modules imported along the way are left alone.
    for name in [key for key in sys.modules if key not in before]:
        module = sys.modules.get(name)
        if module is None or getattr(module, '__spec__', None) is not None:
            continue
        if getattr(module, '__file__', None) is None:
            module.__file__ = os.path.join(HERE, name + '.py')

    for name in ('tier_rules', 'packed_assets', 'strategy'):
        _load_engine_module(name)

    strategy = sys.modules['strategy']
    tier_rules = sys.modules['tier_rules']
    vip_model = sys.modules['auction_vip_model']
    # Match the shipped main program: history path resolves next to the engine.
    strategy.BASE_DIR = HERE
    strategy.RUNTIME_DIR = HERE
    strategy.HISTORY_PATH = os.path.join(HERE, 'match_logs', 'history.jsonl')
    engine = vip_model.dual_tier_engine(strategy.ValuationEngine, tier_rules)()
    return engine, sys.modules


def _rush_advice(modules, state, prediction, spent, fee=0):
    """ZZZ rush_advice for the current state/valuation, or None when unavailable."""
    try:
        tier = state.get('tier') or 'vip'
        rule = modules['tier_rules'].get_tier_rule(tier)
        guidance = modules['auction_round_guidance']
        rush_state = dict(state, stage='rush', tier=tier)
        return guidance.rush_advice(rush_state, prediction, {}, rule, int(spent or 0) + int(fee or 0))
    except Exception:
        return None


def _clue_rows(modules, engine, stage, state, agent, prediction):
    """ZZZ's own per-card clue scoring: score / limit / blocked / skip."""
    try:
        controls = modules['auction_review_controls']
        return list(controls._clue_scores(engine, stage, state, agent, prediction) or [])
    except Exception:
        return None


def _clue_panel(modules, engine, stage, state, agent, prediction):
    """Per-card rows plus ZZZ's own recommendation text for the panel."""
    rows = _clue_rows(modules, engine, stage, state, agent, prediction)
    if rows is None:
        return None
    try:
        controls = modules['auction_review_controls']
        rec = controls._clue_recommendation(rows, stage) or {}
    except Exception:
        rec = {}
    return {'rows': rows, 'rec': rec}


def _panel(modules, engine, state, texts, agent, max_round, tier, risk, stage):
    """ZZZ's own advice for the floating panel: headline / detail / color / ev.

    ``advise`` reuses ``evaluate_board`` internally, so its ``ev`` is the same
    valuation the decision path uses; only the wording is added here.
    """
    out = {'headline': '', 'detail': '', 'color': '', 'ev': {}}
    try:
        advice = engine.advise(state, texts, agent, max_round, tier, None, risk) or {}
    except Exception:
        advice = {}
    if isinstance(advice, dict):
        out['headline'] = advice.get('headline') or ''
        out['detail'] = advice.get('detail') or ''
        out['color'] = advice.get('color') or ''
        ev = advice.get('ev')
        if isinstance(ev, dict):
            out['ev'] = ev
    if out['ev']:
        clue = _clue_panel(modules, engine, stage, state, agent, out['ev'])
        if clue:
            out['clue_rows'] = clue['rows']
            out['clue_rec'] = clue['rec']
    return out


def main():
    engine, modules = _install_modules()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = {}
        result = None
        ok = True
        error = None
        tb = None
        try:
            req = json.loads(line)
            op = req.get('op', 'evaluate')
            state = req.get('state') or {}
            texts = list(req.get('text_clues') or [])
            agent = req.get('agent_mode') or 'general'
            max_round = int(req.get('max_round') or 0)
            tier = req.get('tier') or 'mid'
            risk = req.get('risk_mode') or 'conservative'
            if op == 'advise':
                result = engine.advise(state, texts, agent, max_round, tier, None, risk)
            elif op == 'parse_clues':
                result = engine.parse_text_clues(texts)
            elif op == 'rush':
                prediction = req.get('prediction') or {}
                spent = int(req.get('spent') or state.get('spent') or 0)
                fee = int(req.get('fee') or 0)
                result = _rush_advice(modules, dict(state, tier=tier), prediction, spent, fee)
            elif op == 'clue_scores':
                result = _clue_rows(modules, engine, req.get('stage') or 'buy',
                                    dict(state, tier=tier), agent, req.get('prediction') or {})
            elif op == 'clue_panel':
                result = _clue_panel(modules, engine, req.get('stage') or 'buy',
                                     dict(state, tier=tier), agent, req.get('prediction') or {})
            elif op == 'panel':
                result = _panel(modules, engine, dict(state, tier=tier), texts, agent,
                                max_round, tier, risk, req.get('stage') or state.get('stage') or 'final_bid')
            elif op == 'ping':
                result = {'ok': True}
            else:
                result = engine.evaluate_board(state, texts, agent, max_round, tier, risk)
        except Exception as exc:  # keep the worker alive, report the failure
            ok = False
            error = '%s: %s' % (type(exc).__name__, exc)
            tb = traceback.format_exc(limit=6)
        payload = {'id': req.get('id'), 'ok': ok}
        if ok:
            payload['result'] = result
        else:
            payload['error'] = error
            payload['traceback'] = tb
        out.write(json.dumps(payload, ensure_ascii=False, default=list) + '\n')
        out.flush()


if __name__ == '__main__':
    main()

# -*- coding: utf-8 -*-
"""Client for the bundled ZZZAuctionAdvisor valuation engine.

OneDragon runs on Python 3.11, while the ZZZAuctionAdvisor engine bytecode is
Python 3.12 marshal data.  This module launches ``zzz_worker.py`` with the
Python 3.12 runtime bundled as split archives under ``zzz_engine`` (or an
interpreter from the environment) and keeps the process alive between calls.

The client never raises into the auction loop: when the worker is missing,
slow or fails, it returns ``None`` and the caller keeps using its original
auction_tycoon valuation.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import zipfile

_LOGGER = logging.getLogger(__name__)

_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
_ENGINE_DIR = os.path.join(_PLUGIN_DIR, 'zzz_engine')
_WORKER = os.path.join(_PLUGIN_DIR, 'zzz_worker.py')
_RUNTIME_DIR = os.path.join(_ENGINE_DIR, 'python312')
_RUNTIME_MARKER = os.path.join(_RUNTIME_DIR, '.runtime_ready')


def _runtime_archives() -> list[str]:
    """Bundled runtime archives, in a stable order.

    The runtime ships split across ``python312_part*.zip`` so that every entry
    of the plugin archive stays under the plugin market's 8 MB per-entry limit.
    """
    try:
        names = sorted(name for name in os.listdir(_ENGINE_DIR)
                       if name.startswith('python312') and name.endswith('.zip'))
    except OSError:
        return []
    return [os.path.join(_ENGINE_DIR, name) for name in names]


def _ensure_bundled_runtime() -> str | None:
    """Extract the bundled Python 3.12 runtime next to its archives on first use.

    The release package ships the runtime as split archives so the plugin
    archive can be checked without unpacking executables.  Extraction is
    idempotent: a runtime that was extracted completely is reused, and an
    interrupted extraction is redone because the ready marker is missing.
    """
    exe = os.path.join(_RUNTIME_DIR, 'python.exe')
    archives = _runtime_archives()
    if os.path.isfile(exe) and (os.path.isfile(_RUNTIME_MARKER) or not archives):
        return exe
    if not archives:
        return None
    try:
        os.makedirs(_RUNTIME_DIR, exist_ok=True)
        root = os.path.realpath(_RUNTIME_DIR)
        for archive_path in archives:
            with zipfile.ZipFile(archive_path) as archive:
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    target = os.path.realpath(os.path.join(_RUNTIME_DIR, *info.filename.split('/')))
                    if os.path.commonpath((root, target)) != root:
                        continue
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with archive.open(info) as src, open(target, 'wb') as dst:
                        shutil.copyfileobj(src, dst)
        with open(_RUNTIME_MARKER, 'w', encoding='utf-8') as marker:
            marker.write('ok\n')
    except Exception:
        _LOGGER.warning('内置 Python 3.12 运行时解压失败，继续查找本机解释器', exc_info=True)
        return None
    return exe if os.path.isfile(exe) else None

# Candidate interpreters: the bundled 3.12 first, then runtimes found on this
# machine.  Every candidate is probed for its version: the engine is 3.12
# marshal data and silently fails under any other interpreter.
def _interpreter_candidates() -> list[str]:
    candidates = []
    bundled = _ensure_bundled_runtime()
    if bundled:
        candidates.append(bundled)
    candidates.extend([
        os.path.join(_RUNTIME_DIR, 'python.exe'),
        os.path.join(sys.prefix, 'Scripts', 'python.exe'),
        sys.executable,
    ])
    for name in ('python312', 'python3.12', 'python'):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    return candidates


_INTERPRETER_VERSION = (3, 12)

_call_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_interpreter: str | None = None
_interpreter_checked = False
_request_id = 0
_pending: 'queue.Queue[dict]' = queue.Queue()
_worker_broken = False
_warned = False


def _find_interpreter() -> str | None:
    global _interpreter, _interpreter_checked
    if _interpreter_checked:
        return _interpreter
    _interpreter_checked = True
    _interpreter = None
    seen = set()
    for path in _interpreter_candidates():
        if not path or path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        try:
            # 探测候选解释器的版本：只运行 `python -c "import sys;print(...)"`，
            # 不会执行插件以外的任何程序。
            probe = subprocess.run(
                [path, '-c', 'import sys;print("%d.%d" % sys.version_info[:2])'],
                capture_output=True, text=True, timeout=8,
                creationflags=0x08000000 if os.name == 'nt' else 0,
            )
        except Exception:
            continue
        version = (probe.stdout or '').strip()
        if probe.returncode == 0 and version == '%d.%d' % _INTERPRETER_VERSION:
            _interpreter = path
            break
    return _interpreter


def _worker_env() -> dict:
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUNBUFFERED'] = '1'
    return env


def _reader(proc: subprocess.Popen) -> None:
    try:
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except ValueError:
                continue
            data['_raw'] = line
            _pending.put(data)
    except Exception:
        pass
    finally:
        _pending.put({'id': None, 'ok': False, 'error': 'worker_closed'})


def _stop_worker() -> None:
    global _proc
    proc, _proc = _proc, None
    if proc is None:
        return
    try:
        if proc.stdin is not None:
            proc.stdin.close()
    except Exception:
        pass
    try:
        proc.terminate()
        proc.wait(timeout=2)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _start() -> bool:
    global _proc, _worker_broken, _warned
    interpreter = _find_interpreter()
    if interpreter is None or not os.path.isfile(_WORKER):
        _worker_broken = True
        if not _warned:
            _warned = True
            _LOGGER.warning(
                'ZZZ 算法不可用：找不到 Python 3.12 运行时或 worker，继续使用原拍卖大亨算法')
        return False
    try:
        # 启动随包的 python312（或本机 Python 3.12）运行插件自带的 zzz_worker.py。
        # 子进程只通过 stdin/stdout 收发 JSON 行，不联网、不读写其他文件。
        creation = 0x08000000 if os.name == 'nt' else 0  # CREATE_NO_WINDOW
        _proc = subprocess.Popen(
            [interpreter, _WORKER],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=os.path.dirname(_WORKER), env=_worker_env(), creationflags=creation,
            text=True, encoding='utf-8', errors='replace', bufsize=1,
        )
    except Exception:
        _proc = None
        _worker_broken = True
        if not _warned:
            _warned = True
            _LOGGER.warning('ZZZ 算法启动失败，继续使用原拍卖大亨算法', exc_info=True)
        return False
    # Drop stale replies from any previous worker.
    while not _pending.empty():
        try:
            _pending.get_nowait()
        except queue.Empty:
            break
    thread = threading.Thread(target=_reader, args=(_proc,), daemon=True)
    thread.start()
    _worker_broken = False
    return True


def _request(op: str, payload: dict, timeout: float = 2.5) -> dict | None:
    """Send one request and wait for its matching response."""
    global _request_id
    with _call_lock:
        if _worker_broken:
            return None
        if _proc is None or _proc.poll() is not None:
            _stop_worker()
            if not _start() or _proc is None:
                return None
        _request_id += 1
        req_id = _request_id
        request = {'id': req_id, 'op': op}
        request.update(payload)
        try:
            assert _proc is not None and _proc.stdin is not None
            _proc.stdin.write(json.dumps(request, ensure_ascii=False) + '\n')
            _proc.stdin.flush()
        except Exception:
            _stop_worker()
            return None
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                # Worker is stuck; kill it so the next call can restart cleanly.
                _stop_worker()
                return None
            try:
                reply = _pending.get(timeout=remaining)
            except queue.Empty:
                _stop_worker()
                return None
            if reply.get('id') != req_id:
                # Late reply from an older timed-out request, or worker death.
                if reply.get('id') is None:
                    _stop_worker()
                    return None
                continue
            if not reply.get('ok'):
                _LOGGER.debug('ZZZ 引擎返回错误：%s', reply.get('error'))
                return None
            return reply.get('result')


def evaluate(state: dict, text_clues: list[str], agent_mode: str = 'general',
             max_round: int = 4, tier: str = 'mid', risk_mode: str = 'conservative') -> dict | None:
    """Run ZZZ evaluate_board. Returns None on any failure."""
    try:
        return _request('evaluate', {
            'state': state, 'text_clues': list(text_clues or []),
            'agent_mode': agent_mode, 'max_round': int(max_round),
            'tier': tier, 'risk_mode': risk_mode,
        })
    except Exception:
        _LOGGER.warning('ZZZ evaluate 调用异常，回退原算法', exc_info=True)
        return None


def advise(state: dict, text_clues: list[str], agent_mode: str = 'general',
           max_round: int = 0, tier: str = 'mid', risk_mode: str = 'conservative') -> dict | None:
    """Run ZZZ advise. Returns None on any failure."""
    try:
        return _request('advise', {
            'state': state, 'text_clues': list(text_clues or []),
            'agent_mode': agent_mode, 'max_round': int(max_round),
            'tier': tier, 'risk_mode': risk_mode,
        })
    except Exception:
        _LOGGER.warning('ZZZ advise 调用异常，回退原算法', exc_info=True)
        return None


def rush(state: dict, prediction: dict, spent: int, tier: str, *, fee: int = 0) -> dict | None:
    """Run ZZZ rush_advice. Returns None when unavailable."""
    try:
        return _request('rush', {'state': state, 'prediction': prediction,
                                 'spent': int(spent), 'tier': tier, 'fee': int(fee)})
    except Exception:
        _LOGGER.warning('ZZZ rush 调用异常', exc_info=True)
        return None


def clue_scores(state: dict, prediction: dict, *, stage: str = 'buy',
                agent_mode: str = 'general', tier: str = 'mid') -> list | None:
    """Run ZZZ _clue_scores. Returns the per-card rows or None when unavailable."""
    try:
        return _request('clue_scores', {
            'state': state, 'prediction': prediction, 'stage': stage,
            'agent_mode': agent_mode, 'tier': tier,
        })
    except Exception:
        _LOGGER.warning('ZZZ clue_scores 调用异常', exc_info=True)
        return None


def panel(state: dict, text_clues: list[str], *, agent_mode: str = 'general',
          max_round: int = 0, tier: str = 'mid', risk_mode: str = 'conservative',
          stage: str = 'final_bid') -> dict | None:
    """ZZZ's own panel advice: headline / detail / color / ev / clue rows."""
    try:
        return _request('panel', {
            'state': state, 'text_clues': list(text_clues or []),
            'agent_mode': agent_mode, 'max_round': int(max_round),
            'tier': tier, 'risk_mode': risk_mode, 'stage': stage,
        })
    except Exception:
        _LOGGER.warning('ZZZ panel 调用异常', exc_info=True)
        return None


def clue_panel(state: dict, prediction: dict, *, stage: str = 'buy',
               agent_mode: str = 'general', tier: str = 'mid') -> dict | None:
    """ZZZ clue rows plus its own recommendation text."""
    try:
        return _request('clue_panel', {
            'state': state, 'prediction': prediction, 'stage': stage,
            'agent_mode': agent_mode, 'tier': tier,
        })
    except Exception:
        _LOGGER.warning('ZZZ clue_panel 调用异常', exc_info=True)
        return None


def shutdown() -> None:
    """Stop the worker process (used when OneDragon unloads the plugin)."""
    with _call_lock:
        _stop_worker()

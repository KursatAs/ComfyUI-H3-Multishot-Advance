# -*- coding: utf-8 -*-
"""Model loading and auto activation-reserve runtime for H3 Multishot Advance."""

import json
import re

try:
    from .h3_notify import h3_error as _h3_error
except Exception:
    try:
        from h3_notify import h3_error as _h3_error
    except Exception:
        def _h3_error(*_args, **_kwargs):
            return False


def _h3_fail(message, exc_type=RuntimeError,
             title="Multishot Advance Multi Model Loader", tag=None):
    msg = str(message)
    _h3_error(msg, title=title, tag=tag)
    return exc_type(msg)

# KursatAs 2026-08-23: AUTO reserves the random-access activation pool first
# and lets sequential weights stream when necessary. Estimates are keyed by
# GPU, model, shape and payload, then refined from measured allocator peaks.

_AUTO_FLOOR = 8 * 1024**3
# KursatAs 2026-08-23: Unseen shapes start conservatively because a small
# overestimate streams weights, while an underestimate can trigger WDDM paging.
_AUTO_FRACTION = 0.88
_AUTO_WEIGHT_NUCLEUS = 2 * 1024**3
_AUTO_MARGIN = 1.25
_AUTO_KEEPOUT = 1024 * 1024**2
_AUTO_MIN_POOL = 1536 * 1024**2
_auto_cache = None
_auto_last = {"key": None, "model": None, "device": None}
_auto_session = {}


def _auto_device(patcher=None):
    """Resolve the real DiT load device instead of assuming CUDA device 0."""
    device = getattr(patcher, "load_device", None)
    if device is None:
        base_model = getattr(patcher, "model", None)
        device = getattr(base_model, "load_device", None)
    if device is None:
        try:
            import comfy.model_management as model_management
            device = model_management.get_torch_device()
        except Exception:
            device = None
    return device


def _auto_device_name(device=None):
    """Return the cache namespace for a specific accelerator."""
    try:
        import torch
        if device is None:
            device = torch.cuda.current_device()
        return torch.cuda.get_device_name(device)
    except Exception:
        return str(device or "cpu")


def _auto_effective_keepout(model_management):
    """Honor ComfyUI's configured reserve when it exceeds our safe baseline."""
    try:
        configured = int(model_management.extra_reserved_memory())
    except Exception:
        configured = 0
    return max(_AUTO_KEEPOUT, configured)


# KursatAs 2026-08-23: Reserve modes must not share an active AUTO cache key.
def _auto_clear_active_plan():
    """Prevent a non-AUTO run from inheriting another run's cache key."""
    previous = _auto_last.get("key")
    _auto_last["key"] = None
    _auto_last["model"] = None
    _auto_last["device"] = None
    return previous


# KursatAs 2026-08-23: Preserve ComfyUI's callbacks before any H3 override.
def _auto_remember_stock_estimator(patcher):
    """Keep clone-safe handles to ComfyUI's estimator before overriding it."""
    base_model = getattr(patcher, "model", None)
    try:
        if not hasattr(base_model, "h3_stock_memory_required"):
            base_model.h3_stock_memory_required = base_model.memory_required
    except Exception:
        pass
    try:
        if not hasattr(patcher, "h3_stock_memory_required"):
            patcher.h3_stock_memory_required = patcher.memory_required
    except Exception:
        pass


# KursatAs 2026-08-23: Negative reserve mode must restore stock estimation.
def _auto_restore_stock_estimator(patcher):
    """Restore ComfyUI callbacks when activation_reserve_gb is negative."""
    base_model = getattr(patcher, "model", None)
    restored = False
    try:
        stock = getattr(base_model, "h3_stock_memory_required", None)
        if callable(stock):
            base_model.memory_required = stock
            restored = True
    except Exception:
        pass
    try:
        stock = getattr(patcher, "h3_stock_memory_required", None)
        if callable(stock):
            patcher.memory_required = stock
            restored = True
    except Exception:
        pass
    return restored


def _auto_cache_path():
    try:
        import folder_paths
        base = folder_paths.get_user_directory()
    except Exception:
        import os
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    import os
    return os.path.join(base, "h3_auto_reserve.json")


# KursatAs 2026-08-23: Bump when cached pool accounting changes meaning.
_AUTO_SCHEMA = 2


def _auto_cache_load():
    global _auto_cache
    if _auto_cache is None:
        import io as _io, os
        _auto_cache = {}
        p = _auto_cache_path()
        if os.path.isfile(p):
            try:
                _auto_cache = json.load(_io.open(p, encoding="utf-8"))
            except Exception:
                _auto_cache = {}
        # KursatAs 2026-08-23: Discard cache schemas whose measurements used
        # different residency accounting.
        if _auto_cache.pop("_schema", None) != _AUTO_SCHEMA:
            _stale = len(_auto_cache)
            if _stale:
                print("[Multishot-Advance] discarded %d cached reserve(s) written "
                      "before the partial-load measurement fix. Those numbers "
                      "could be inflated by the offloaded weight bytes and "
                      "never shrank. They re-measure on the next run."
                      % _stale, flush=True)
            _auto_cache = {}
    return _auto_cache


def _auto_cache_store(key, pool_bytes):
    """Record a pool measurement. Returns True if it raised the stored value."""
    cache = _auto_cache_load()
    prev = cache.get(key, 0)
    # KursatAs 2026-08-23: Keep the largest observed pool for each key.
    if pool_bytes <= prev:
        return False
    cache[key] = int(pool_bytes)
    try:
        import io as _io
        _out = dict(cache)
        _out["_schema"] = _AUTO_SCHEMA
        _io.open(_auto_cache_path(), "w", encoding="utf-8").write(
            json.dumps(_out, indent=1))
    except Exception as e:
        print(f"[Multishot-Advance] cache write failed ({e}) - measurements "
              f"will not persist across restarts", flush=True)
    return True


def _auto_cache_floor(key, pool_bytes):
    """Record a lower bound from a card-limited allocator peak."""
    return _auto_cache_store(key, pool_bytes)


_auto_payload = {"sig": ""}


def _auto_set_payload(sig):
    """Select the conditioning-payload namespace for reserve measurements."""
    _auto_payload["sig"] = str(sig or "")


def _payload_scheme(sig):
    """Return the legacy-keyframe or continuity payload namespace."""
    return "kf" if str(sig or "").startswith("kf") else "cont"


def _payload_mult(src_sig, dst_sig):
    """Return the reserve multiplier between compatible payload signatures."""
    if src_sig == dst_sig:
        return 1.0
    if _payload_scheme(src_sig) != _payload_scheme(dst_sig):
        return 1.0
    return 1.6


# KursatAs 2026-08-23: Payload overhead is bounded by a roughly fixed 4 GiB.
_PAYLOAD_ADD_BYTES = 4 * 1024**3


def _payload_need(bare, src_sig, dst_sig):
    """Estimate a payload pool as a bounded additive increase."""
    m = _payload_mult(src_sig, dst_sig)
    if m <= 1.0:
        return int(bare)
    return int(min(bare * 1.6, bare + _PAYLOAD_ADD_BYTES))


def _model_family(stem):
    """Group native-quant and GGUF models for reserve borrowing."""
    s = str(stem or "").lower()
    if re.search(r"q\d|gguf|curve|k_[msl]|_q[0-9]", s):
        return "gguf"
    return "native"


# KursatAs 2026-08-23: Conservative native/GGUF cross-family scale.
_CROSS_FAMILY_MULT = 1.8


def _auto_key(model_name, cells, sig=None, device=None):
    dev = _auto_device_name(device)
    import os
    stem = os.path.splitext(os.path.basename(model_name))[0]
    s = _auto_payload["sig"] if sig is None else sig
    return f"{dev}|{stem}|{cells}|{s}"


def _install_auto_reserve(patcher, model_name):
    """Shape-aware memory_required on the BaseModel (clone-safe)."""

    _auto_remember_stock_estimator(patcher)

    def memory_required(input_shape, *args, **kwargs):
        cells = 1
        try:
            for d in list(input_shape)[1:]:
                cells *= int(d)
        except Exception:
            cells = 0
        device = _auto_device(patcher)
        key = _auto_key(model_name, cells, device=device)
        _auto_last["key"] = key
        _auto_last["device"] = device
        # KursatAs 2026-08-23: Pin each plan because ComfyUI repeatedly calls
        # memory_required while free VRAM changes during the same shot.
        pinned = _auto_session.get(key)
        if pinned is not None:
            return pinned
        cache = _auto_cache_load()
        measured = cache.get(key) or 0
        _known_need = int(measured)
        if measured:
            # KursatAs 2026-08-23: Do not let the fallback floor override a
            # valid small-shape measurement.
            reserve = max(int(measured * _AUTO_MARGIN), 2 * 1024**3)
            how = f"measured pool {measured/2**30:.1f} GB x {_AUTO_MARGIN}"
        else:
            # KursatAs 2026-08-23: Derive unseen payload variants from the same
            # shape before falling back to free-VRAM estimation.
            sib = sib_sig = None
            prefix = key.rsplit("|", 1)[0] + "|"
            mysig = key.rsplit("|", 1)[1]
            for k2, v2 in cache.items():
                if k2.startswith(prefix) and v2 and (sib is None or v2 > sib):
                    sib, sib_sig = v2, k2.rsplit("|", 1)[1]
            if sib:
                _known_need = _payload_need(sib, sib_sig, mysig)
                reserve = max(int(_known_need * _AUTO_MARGIN), _AUTO_FLOOR)
                how = (f"payload variant of a measured shape: sibling pool "
                       f"{sib/2**30:.1f} GB -> need {_known_need/2**30:.1f} GB "
                       f"(payload +4 GB capped x1.6) x {_AUTO_MARGIN}")
            else:
                # KursatAs 2026-08-23: For unseen shapes, borrow the nearest
                # compatible geometry measurement before using a placeholder.
                borrowed = bfrom = None
                try:
                    mydev, _, _, mysig = key.split("|", 3)
                    # KursatAs 2026-08-23: Rank by quant family, shape distance,
                    # payload match and conservative estimate, in that order.
                    best = None
                    myfam = _model_family(key.split("|", 3)[1])
                    for k2, v2 in cache.items():
                        try:
                            d2, m2, c2, s2 = k2.split("|", 3)
                            c2 = int(c2)
                        except ValueError:
                            continue
                        if d2 != mydev or not v2 or not c2 or not cells:
                            continue
                        ratio = cells / c2
                        if not (0.4 <= ratio <= 2.5):
                            # KursatAs 2026-08-23: Reject distant extrapolation.
                            continue
                        fam_miss = 0 if _model_family(m2) == myfam else 1
                        est = int(_payload_need(v2 * ratio, s2, mysig)
                                  * (_CROSS_FAMILY_MULT if fam_miss else 1.0))
                        # KursatAs 2026-08-23: Prefer compatible, nearby evidence.
                        rank = (fam_miss, abs(ratio - 1.0),
                                0 if s2 == mysig else 1, -est)
                        if best is None or rank < best:
                            best, borrowed, bfrom = rank, est, (c2, v2)
                except Exception:
                    borrowed = None
                if borrowed:
                    _known_need = borrowed
                    reserve = max(int(borrowed * _AUTO_MARGIN), _AUTO_FLOOR)
                    how = ("borrowed pool: %.1f GB measured at cells=%d "
                           "scaled to %.1f GB (pool tracks geometry, not "
                           "the checkpoint)"
                           % (bfrom[1] / 2**30, bfrom[0], borrowed / 2**30))
                    print("[Multishot-Advance] first run with this model at this "
                          "shape - borrowing a measured pool from another "
                          "model/shape on this card: %.1f GB at cells=%d "
                          "scales to %.1f GB here. This shot still records "
                          "its own measurement."
                          % (bfrom[1] / 2**30, bfrom[0], borrowed / 2**30),
                          flush=True)
                else:
                    try:
                        import comfy.model_management as mm
                        free = mm.get_free_memory(device)
                    except Exception:
                        free = 24 * 1024**3
                    reserve = max(int(min(free * _AUTO_FRACTION,
                                          free - _AUTO_WEIGHT_NUCLEUS)),
                                  _AUTO_FLOOR)
                    how = (f"first run at this shape: "
                           f"{_AUTO_FRACTION:.0%} of free")
        # KursatAs 2026-08-23: Clamp reserve only above the known pool need;
        # below that boundary, streaming weights is safer than paging activations.
        try:
            import comfy.model_management as _cm
            _dev = device or _cm.get_torch_device()
            _free = _cm.get_free_memory(_dev)
            _w = int(patcher.model_size())
            _keepout = _auto_effective_keepout(_cm)
            _cap = int(_free - _w - _keepout)
            _headroom_pool = None
            if _cap <= 0:
                # KursatAs 2026-08-23: Clear same-device leftovers before
                # declaring a tight plan; remote text encoders remain resident.
                try:
                    _before_sweep = _free
                    _cm.free_memory(1e30, _dev)
                    _cm.soft_empty_cache()
                    _free = _cm.get_free_memory(_dev)
                    _cap = int(_free - _w - _keepout)
                    if _free - _before_sweep > 1024**3:
                        print("[Multishot-Advance] cleared %.1f GB of leftovers "
                              "on %s before activation-reserve planning "
                              "(%.1f -> %.1f GB free)."
                              % ((_free - _before_sweep) / 2**30, _dev,
                                 _before_sweep / 2**30, _free / 2**30),
                              flush=True)
                except Exception:
                    pass
            if _cap <= 0:
                # KursatAs 2026-08-23: When weights alone exceed free VRAM,
                # bound the reserve instead of forcing a fully offloaded DiT.
                _was = reserve
                # KursatAs 2026-08-23: Prefer the known bare need over a
                # compounded payload estimate or an activation-starving floor.
                reserve = (max(int(_known_need), _AUTO_MIN_POOL)
                           if _known_need else _AUTO_MIN_POOL)
                reserve = max(min(reserve, int(_free - _keepout)),
                              _AUTO_MIN_POOL)
                how += (" | TIGHT %.1f -> %.1f GB: weights %.1f GB vs "
                        "%.1f GB reported free"
                        % (_was / 2**30, reserve / 2**30, _w / 2**30,
                           _free / 2**30))
                print("[Multishot-Advance] TIGHT: %.1f GB of weights against "
                      "%.1f GB reported free, so this shot has no headroom. "
                      "Reserving %.1f GB (the measured pool) rather than the "
                      "payload estimate, which does not fit. Note the reported "
                      "figure understates what ComfyUI ends up with, so the "
                      "weights may still load completely - watch for a spill "
                      "instead: high GPU utilisation at low wattage. If the "
                      "render crawls, lower frames_per_shot or resolution, free "
                      "the other ComfyUI instance, or load a smaller DiT."
                      % (_w / 2**30, _free / 2**30, reserve / 2**30), flush=True)
                # KursatAs 2026-08-23: Tight plans use total-card headroom
                # because reported free VRAM already excludes resident weights.
                try:
                    _total_t = _cm.get_total_memory(_dev)
                except Exception:
                    _total_t = _free
                _bump = max(0, int(_total_t * 0.09) - _keepout)
                if _bump:
                    reserve += _bump
                    how += (" | +driver headroom (tight) +%.1f GB"
                            % (_bump / 2**30))
                    print("[Multishot-Advance] driver headroom (tight path): "
                          "raising the reserve by %.1f GB so extra weights "
                          "stream instead of the peak riding the last few "
                          "percent of VRAM (that zone measured 2-12x slower)."
                          % (_bump / 2**30), flush=True)
            elif reserve > _cap:
                _was = reserve
                _card_max = max(int(_free - _keepout), _AUTO_MIN_POOL)
                if _known_need and _cap < _known_need:
                    # KursatAs 2026-08-23: If the resident-weight clamp would
                    # undercut measured need, reserve the bare pool and stream
                    # weights without the normal pinned-weight margin.
                    reserve = min(max(int(_known_need), _AUTO_MIN_POOL),
                                  _card_max)
                    _resid = max(0, int(_free - _keepout) - reserve)
                    how += (" | NEED %.1f -> %.1f GB (bare need, margin "
                            "yielded to weights): ~%.1f GB of weights can stay "
                            "resident"
                            % (_was / 2**30, reserve / 2**30, _resid / 2**30))
                    print("[Multishot-Advance] pool need %.1f GB cannot fit "
                          "beside %.1f GB of weights in %.1f GB free. "
                          "Reserving %.1f GB for the pool and letting the "
                          "weights stream - clamping the pool here does not "
                          "keep the weights resident, it only adds a driver "
                          "spill on top of the offload."
                          % (_known_need / 2**30, _w / 2**30,
                             _free / 2**30, reserve / 2**30), flush=True)
                    if _card_max < _known_need:
                        print("[Multishot-Advance] WARNING: even with zero weights "
                              "resident the card has %.1f GB for a %.1f GB "
                              "pool. This can die inside a CUDA kernel. Lower "
                              "frames_per_shot or resolution."
                              % (_card_max / 2**30, _known_need / 2**30),
                              flush=True)
                else:
                    # KursatAs 2026-08-23: Keep weights fully resident only when
                    # the clamped pool retains normal driver headroom.
                    try:
                        _total_margin = _cm.get_total_memory(_dev)
                    except Exception:
                        _total_margin = _free
                    _full_bump = max(0, int(_total_margin * 0.09) - _keepout)
                    _clamp_res = max(_cap, _AUTO_MIN_POOL)
                    # KursatAs 2026-08-23: Never treat a first-run percentage as
                    # measured need when calculating clamp slack.
                    _bare = (int(_known_need) if _known_need else
                             min(int(_was / _AUTO_MARGIN), _clamp_res))
                    _slack = max(0, _clamp_res - _bare)
                    _headroom_pool = _bare
                    if _slack < _full_bump:
                        reserve = min(max(_bare + _full_bump,
                                          _AUTO_MIN_POOL), _card_max)
                        _clamped_resident = False
                        _streamed = max(
                            0, _w - max(0, _free - reserve - _keepout))
                        how += (" | resident clamp refused: %.1f GB slack < "
                                "%.1f GB driver headroom"
                                % (_slack / 2**30, _full_bump / 2**30))
                        print("[Multishot-Advance] keeping all %.1f GB of "
                              "weights resident would leave %.1f GB of "
                              "activation slack, below the %.1f GB driver "
                              "headroom. Reserving %.1f GB and streaming "
                              "about %.1f GB of weights instead."
                              % (_w / 2**30, _slack / 2**30,
                                 _full_bump / 2**30, reserve / 2**30,
                                 _streamed / 2**30), flush=True)
                    else:
                        reserve = _clamp_res
                        _clamped_resident = True
                        how += (" | CLAMPED %.1f -> %.1f GB to keep the "
                                "weights (%.1f GB) resident out of %.1f GB "
                                "free" % (_was / 2**30, reserve / 2**30,
                                          _w / 2**30, _free / 2**30))
                    # KursatAs 2026-08-23: Emit severe clamp warnings only when
                    # backed by a measurement, never by a first-run placeholder.
                    if (_clamped_resident and _was > reserve * 1.35
                            and _known_need):
                        print("[Multishot-Advance] WARNING: this shape previously "
                              "MEASURED a %.1f GB activation pool and only "
                              "%.1f GB is available after the %.1f GB of "
                              "weights. That is not a slow render - it usually "
                              "dies inside a CUDA kernel and takes the server "
                              "with it. Lower frames_per_shot or resolution, or "
                              "load a smaller quantisation of the DiT."
                              % (_known_need / 2**30, reserve / 2**30,
                                 _w / 2**30), flush=True)
                    elif _clamped_resident and _was > reserve * 1.35:
                        print("[Multishot-Advance] first run at this shape - the "
                              "%.1f GB figure is a placeholder (%.0f%% of "
                              "free), not a measurement, and has been clamped "
                              "to %.1f GB so the %.1f GB of weights stay "
                              "resident. The real pool gets measured during "
                              "this shot and used from the next one on."
                              % (_was / 2**30, _AUTO_FRACTION * 100,
                                 reserve / 2**30, _w / 2**30), flush=True)
                if measured and reserve < measured:
                    how += (" [tight: below the measured pool %.1f GB]"
                            % (measured / 2**30))
            # KursatAs 2026-08-23: Preserve WDDM headroom by raising reserve
            # enough to stream weights before the card reaches its final 9%.
            if _cap > 0:
                try:
                    _total = _cm.get_total_memory(_dev)
                except Exception:
                    _total = _free
                _wddm = int(_total * 0.09)
                _pool_real = (_headroom_pool if _headroom_pool is not None
                              else (int(_known_need) if _known_need else reserve))
                _target = _pool_real + max(0, _wddm - _keepout)
                if (_w + _pool_real + _keepout + _wddm > _free
                        and reserve < _target):
                    _target = min(_target,
                                  max(int(_free - _keepout),
                                      _AUTO_MIN_POOL))
                    how += (" | +driver headroom %.1f -> %.1f GB"
                            % (reserve / 2**30, _target / 2**30))
                    print("[Multishot-Advance] driver headroom: raising the "
                          "reserve %.1f -> %.1f GB so ~%.1f GB of weights "
                          "stream instead of riding the last few percent "
                          "of VRAM (that zone measured 2-12x slower)."
                          % (reserve / 2**30, _target / 2**30,
                              max(0.0, (_w + _pool_real + _keepout
                                        + _wddm - _free)) / 2**30),
                          flush=True)
                    reserve = _target
        except Exception:
            pass
        _auto_session[key] = reserve
        print(f"[Multishot-Advance] shape cells={cells}: reserving "
              f"{reserve/2**30:.1f} GB ({how})", flush=True)
        return reserve

    patcher.model.memory_required = memory_required
    patcher.memory_required = memory_required
    try:
        patcher.model.h3_auto_reserve_enabled = True
        patcher.model.h3_auto_reserve_model_name = str(model_name)
    except Exception:
        # KursatAs 2026-08-23: Restricted BaseModel variants lose only the
        # failed-shot pin reset; AUTO estimation itself remains available.
        pass
    _auto_last["model"] = model_name


def _auto_begin_sampling_run(patcher):
    """Reset stale plans while keeping one reserve stable within a shot."""
    base_model = getattr(patcher, "model", None)
    if not getattr(base_model, "h3_auto_reserve_enabled", False):
        _auto_clear_active_plan()
        return 0
    model_name = getattr(base_model, "h3_auto_reserve_model_name", None)
    if not model_name:
        _auto_clear_active_plan()
        return 0
    device = _auto_device(patcher)
    prefix = _auto_key(model_name, 0, sig="", device=device).rsplit("|", 2)[0] + "|"
    removed = 0
    for key in list(_auto_session):
        if not str(key).startswith("sit|") and str(key).startswith(prefix):
            _auto_session.pop(key, None)
            removed += 1
    _auto_last["key"] = None
    _auto_last["model"] = model_name
    _auto_last["device"] = device
    return removed


def _auto_measure_begin(patcher=None):
    """Call right before sampling: snapshot the allocator + clock."""
    import time as _t
    device = _auto_device(patcher)
    try:
        import torch
        torch.cuda.reset_peak_memory_stats(device)
        return {"res": torch.cuda.memory_reserved(device), "t0": _t.time(),
                "device": device}
    except Exception:
        return {"res": None, "t0": _t.time(), "device": device}


def _auto_measure_end(before, patcher=None, steps=None):
    """Call right after sampling: cache the real pool, and DETECT the two
    silent failure modes by name - a system-RAM spill (peak at the card's
    ceiling + step time collapsed) used to present as an unexplained 5-10x
    slowdown with nothing in the log."""
    import time as _t
    if not isinstance(before, dict):
        before = {"res": before, "t0": None}
    # KursatAs 2026-08-23: The active key belongs to this completed sampling
    # run only. Consume it before any early return so a later manual/stock run
    # can never publish a measurement under this AUTO identity.
    key = _auto_last["key"]
    _auto_clear_active_plan()
    if key is None:
        return
# KursatAs 2026-08-23: Track step time even without CUDA allocator statistics.
    sit = None
    if before.get("t0") and steps:
        sit = (_t.time() - before["t0"]) / max(1, int(steps))
        # KursatAs 2026-08-23: Compare payload variants of the same shape.
        base_key = "sit|" + key.rsplit("|", 1)[0]
        best = _auto_session.get(base_key)
        if best is None or sit < best:
            _auto_session[base_key] = sit
        elif best > 0 and sit > 2.5 * best:
            print(f"[Multishot-Advance] SLOWDOWN: {sit:.0f}s/step vs "
                  f"{best:.0f}s/step earlier this session ({sit/best:.1f}x). "
                  f"This is the VRAM-spill signature: the driver is paging "
                  f"to system RAM instead of erroring. Fix: raise the "
                  f"activation reserve, drop resolution/frames, or remove "
                  f"reference payload (audio refs / keyframes ride every "
                  f"step).", flush=True)
    if before.get("res") is None:
        return
    try:
        import torch
        device = before.get("device") or _auto_device(patcher)
        peak = torch.cuda.max_memory_reserved(device)
        total = torch.cuda.get_device_properties(device).total_memory
        if peak >= total * 0.97:
            print(f"[Multishot-Advance] WARNING: peak reserved "
                  f"{peak/2**30:.1f} GB of {total/2**30:.1f} GB - the "
                  f"allocator hit the card's ceiling; any overflow was "
                  f"paged to system RAM by the driver (silent, slow).",
                  flush=True)
        loaded = 0
        try:
            loaded = int(patcher.loaded_size()) if patcher is not None else 0
        except Exception:
            try:
                loaded = int(getattr(patcher.model,
                                     "model_loaded_weight_memory", 0))
            except Exception:
                loaded = 0
        full = 0
        try:
            full = int(patcher.model_size()) if patcher is not None else 0
        except Exception:
            full = 0
        # KursatAs 2026-08-23: Allocator peak contains only resident weights;
        # subtract loaded bytes so fully streamed runs still yield a valid pool.
        pool = peak - before["res"] - loaded
        _frac = (loaded / float(full)) if full else 1.0
        _partial = bool(full) and 0.02 < _frac < 0.98
        # KursatAs 2026-08-23: Partial residency invalidates a measurement only
        # when the allocator peak is card-limited; otherwise the pool is sound.
        _total = 0
        try:
            import torch as _t
            _total = int(_t.cuda.get_device_properties(device).total_memory)
        except Exception:
            _total = 0
        _ceiling_bound = bool(_total) and peak > _total * 0.94
        if _partial and _ceiling_bound:
            _floor = _auto_cache_floor(key, pool)
            print(f"[Multishot-Advance] measurement capped: only "
                  f"{loaded/2**30:.1f} of {full/2**30:.1f} GB of weights were "
                  f"resident AND peak {peak/2**30:.1f} GB pressed the "
                  f"{_total/2**30:.1f} GB card, so the pool was truncated. "
                  f"Keeping {pool/2**30:.1f} GB as a floor"
                  f"{' (raised)' if _floor else ''}; not treating it as the "
                  f"full need.", flush=True)
        elif _partial:
            # KursatAs 2026-08-23: Streaming weights do not invalidate a pool
            # that remained clear of the device ceiling.
            if pool > 512 * 1024**2:
                _auto_cache_store(key, pool)
                _auto_session.pop(key, None)
                print(f"[Multishot-Advance] measured pool {pool/2**30:.1f} GB with "
                      f"weights streaming ({loaded/2**30:.1f} of "
                      f"{full/2**30:.1f} GB resident). Peak {peak/2**30:.1f} GB "
                      f"stayed clear of the {_total/2**30:.1f} GB ceiling, so "
                      f"the activation figure is sound - recording it. This is "
                      f"the sample chained shots could never contribute before.",
                      flush=True)
        elif bool(full) and _frac <= 0.02 and pool > 512 * 1024**2:
            # KursatAs 2026-08-23: Reject fully streamed measurements that hug
            # their pinned reserve because they describe allocator caching.
            _pinned = _auto_session.get(key) or 0
            if _pinned and pool >= _pinned * 0.85:
                print(f"[Multishot-Advance] discarding this shot's pool figure "
                      f"({pool/2**30:.1f} GB): no weights were resident and "
                      f"it hugs the {_pinned/2**30:.1f} GB reserve, so it "
                      f"measures the reserve, not the need.", flush=True)
            else:
                _auto_cache_store(key, pool)
                _auto_session.pop(key, None)
                print(f"[Multishot-Advance] measured pool {pool/2**30:.1f} GB "
                      f"with all weights streaming - it sits well under the "
                      f"reserve, so the figure is real need.", flush=True)
        elif pool > 512 * 1024**2:          # KursatAs 2026-08-23: Ignore no-op runs.
            _auto_cache_store(key, pool)
            _auto_session.pop(key, None)     # KursatAs 2026-08-23: Re-pin measured data.
            print(f"[Multishot-Advance] measured pool {pool/2**30:.1f} GB for "
                  f"this shape+payload (peak {peak/2**30:.1f} - resident "
                  f"weights {loaded/2**30:.1f}) - next run reserves "
                  f"{max(pool*_AUTO_MARGIN, 2*1024**3)/2**30:.1f} GB",
                  flush=True)
    except Exception:
        pass


class _MultishotAdvanceModelLoaderSupport:
    """Internal model-loading support used by Multishot Advance loader."""

    @staticmethod
    def _list_names(folder="diffusion_models"):
        """List stock model entries plus recursively stored GGUF files."""
        import folder_paths
        import os
        try:
            files = list(folder_paths.get_filename_list(folder))
        except Exception:
            files = []
        gguf = []
        try:
            dirs = folder_paths.get_folder_paths(folder)
        except Exception:
            dirs = []
        for d in dirs:
            if not os.path.isdir(d):
                continue
            for root, _dirs, fs in os.walk(d):
                for f in fs:
                    if f.lower().endswith(".gguf"):
                        gguf.append(os.path.relpath(os.path.join(root, f), d))
        return sorted(set(files) | set(gguf))

    @classmethod
    def input_types(cls):
        names = cls._list_names("diffusion_models")
        return {"required": {"model_name": (names, {
            "tooltip": "safetensors or GGUF - loader routes automatically."})},
            # KursatAs 2026-08-21: keep stock, AUTO, and manual reserve modes
            # in one numeric control; ComfyUI stock is the new default.
            "optional": {"activation_reserve_gb": ("FLOAT", {
                "default": -1.0, "min": -1.0, "max": 128.0, "step": 0.5,
                "tooltip": "-1 (default; any negative value) = ComfyUI's "
                "stock memory estimator, with no H3 override. 0 = AUTO. "
                "The pack sizes the "
                "activation reserve for the actual render shape, measures the "
                "real peak each run, and tightens itself per machine - lower "
                "resolutions get faster automatically. Set a number only to "
                "pin the reserve by hand; that number is for ONE resolution "
                "and the wrong number is 5-10x slower, not a little slower."})}}

    @staticmethod
    def _resolve_name(model_name):
        """Resolve a moved model only when its basename remains unique."""
        import folder_paths
        import os
        want = os.path.basename(str(model_name)).lower()
        cands = []
        for folder in ("diffusion_models", "unet", "checkpoints"):
            try:
                for f in _MultishotAdvanceModelLoaderSupport._list_names(folder):
                    if os.path.basename(f).lower() == want:
                        cands.append((folder, f))
            except Exception:
                pass
        # KursatAs 2026-08-23: Preserve exact saved paths without a warning.
        for folder, f in cands:
            if f == model_name:
                return model_name
        uniq = sorted(set(f for _, f in cands))
        if len(uniq) == 1 and uniq[0] != model_name:
            print("[Multishot-Advance] %r is not at the saved path; resolved by "
                  "basename to %r (the model tree moved since this workflow "
                  "was saved)." % (model_name, uniq[0]), flush=True)
            return uniq[0]
        return model_name

    @staticmethod
    def _warn_quant_backend(model_name):
        """Warn when native quantization has only the eager backend."""
        n = str(model_name).lower()
        if n.endswith(".gguf"):
            return
        try:
            import comfy_kitchen as ck
            b = ck.list_backends()
        except Exception:
            return
        def live(name):
            info = b.get(name) if isinstance(b, dict) else None
            return bool(info) and info.get("available") and not info.get("disabled")
        if live("cuda") or live("triton"):
            return
        print("[Multishot-Advance] NOTE: only comfy-kitchen's 'eager' backend is "
              "live on this box (cuda needs torch cu130+; triton needs "
              "--enable-triton-backend). Comfy-native quantised checkpoints "
              "(w4a8/int8/nvfp4/fp8) dequantise to bf16 every step here - "
              "measured ~2x slower and ~1.6x the activation pool. Either add "
              "--enable-triton-backend to your launch line, or use the GGUF "
              "build of this model, which is unaffected.", flush=True)

    def load(self, model_name, activation_reserve_gb=0.0):
        model_name = self._resolve_name(model_name)
        self._warn_quant_backend(model_name)
        out = self._load_inner(model_name)
        patcher = out[0]
        # KursatAs 2026-08-23: Persist the checkpoint identity for sampler
        # compatibility checks after ModelPatcher cloning.
        try:
            patcher.model.h3_checkpoint_name = str(model_name)
            # KursatAs 2026-08-24: Cache validation uses inexpensive file
            # metadata; no checkpoint content is read or hashed per render.
            import folder_paths as _h3_folder_paths
            import os as _h3_os
            _checkpoint_path = _h3_folder_paths.get_full_path(
                "diffusion_models", model_name)
            if not _checkpoint_path:
                for _folder in _h3_folder_paths.get_folder_paths(
                        "diffusion_models"):
                    _candidate = _h3_os.path.join(_folder, model_name)
                    if _h3_os.path.isfile(_candidate):
                        _checkpoint_path = _candidate
                        break
            patcher.model.h3_checkpoint_path = (
                _h3_os.path.abspath(_checkpoint_path)
                if _checkpoint_path else "")
        except Exception:
            pass
        _auto_remember_stock_estimator(patcher)
        # KursatAs 2026-08-23: Loader nodes may switch modes without restarting
        # ComfyUI. No mode may inherit the previous active measurement identity.
        _auto_clear_active_plan()
        # KursatAs 2026-08-21: negative = untouched ComfyUI estimator,
        # zero = H3 AUTO, positive = a manually pinned reserve in GiB.
        reserve_gb = float(activation_reserve_gb or 0.0)
        if reserve_gb < 0:
            _auto_restore_stock_estimator(patcher)
            try:
                patcher.model.h3_auto_reserve_enabled = False
                patcher.model.h3_auto_reserve_model_name = None
            except Exception:
                pass
            print("[Multishot-Advance] activation reserve: ComfyUI stock "
                  "estimator (H3 override disabled)", flush=True)
        elif reserve_gb > 0:
            try:
                patcher.model.h3_auto_reserve_enabled = False
                patcher.model.h3_auto_reserve_model_name = None
            except Exception:
                pass
            _cap = int(reserve_gb * (1024 ** 3))
            # KursatAs 2026-08-23: Store the override on the shared BaseModel
            # so ModelPatcher clones retain the manual reserve.
            patcher.model.memory_required = lambda *a, _c=_cap, **k: _c
            patcher.memory_required = lambda *a, _c=_cap, **k: _c
            print(f"[Multishot-Advance] activation reserve PINNED at "
                  f"{reserve_gb:.1f} GB (manual - correct for one "
                  f"resolution only; 0 = auto adapts to any)", flush=True)
        else:
            _install_auto_reserve(patcher, model_name)
        return out

    def _load_inner(self, model_name):
        import folder_paths
        # KursatAs 2026-08-23: Report searched folders before loader-specific
        # code can replace a missing model with an opaque failure.
        try:
            _found = folder_paths.get_full_path("diffusion_models", model_name)
        except Exception:
            _found = None
        if not _found:
            import os as _os
            _roots = [d for d in folder_paths.get_folder_paths("diffusion_models")]
            _hit = None
            for _d in _roots:
                if _os.path.isfile(_os.path.join(_d, model_name)):
                    _hit = _os.path.join(_d, model_name)
                    break
            if not _hit:
                _msg = (
                    "[Multishot-Advance] model file not found: %r. Searched: %s. "
                    "Pick your model file in this node's dropdown (a workflow "
                    "saved on another machine remembers a name your models "
                    "folder does not have)." % (model_name, ", ".join(_roots)))
                raise _h3_fail(_msg, RuntimeError, "H3 model missing",
                               tag="MultishotAdvanceMultiModelLoader")
        if model_name.lower().endswith(".gguf"):
            # KursatAs 2026-08-23: Resolve GGUF through ComfyUI's registry;
            # custom-node module names are not stable.
            import nodes as core_nodes
            cls = core_nodes.NODE_CLASS_MAPPINGS.get("UnetLoaderGGUF")
            if cls is None:
                _msg = "ComfyUI-GGUF not loaded - install/enable it and restart."
                raise _h3_fail(_msg, RuntimeError, "H3 GGUF missing",
                               tag="MultishotAdvanceMultiModelLoader")
            # KursatAs 2026-08-23: Reassert MiniMax H3 registration for late
            # GGUF loads, with an inline fallback for loose-file installs.
            try:
                from .h3_gguf_arch import ensure_minimax_arch
                ensure_minimax_arch()
            except ImportError:
                import sys as _sys
                for _m in list(_sys.modules.values()):
                    try:
                        if (_m is not None
                                and isinstance(getattr(_m, "IMG_ARCH_LIST",
                                                       None), set)
                                and hasattr(_m, "TXT_ARCH_LIST")):
                            if "minimax_h3" not in _m.IMG_ARCH_LIST:
                                _m.IMG_ARCH_LIST.add("minimax_h3")
                                print("[Multishot-Advance] taught ComfyUI-GGUF "
                                      "the 'minimax_h3' architecture (in "
                                      "memory, loose-file fallback)",
                                      flush=True)
                            break
                    except Exception:
                        continue
            return cls().load_unet(model_name)
        import comfy.sd
        path = folder_paths.get_full_path_or_raise("diffusion_models", model_name)
        return (comfy.sd.load_diffusion_model(path),)

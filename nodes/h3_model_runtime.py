# -*- coding: utf-8 -*-
"""Model loading and auto activation-reserve runtime for H3 Multishot Advance."""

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

# KursatAs 2026-08-26: AUTO reserves the random-access activation pool first
# and lets sequential weights stream when necessary. Stage one deliberately has
# no persistent cache: the first real denoise step corrects the VBAR watermark
# for the remaining steps of that same sampling call.

_AUTO_FLOOR = 8 * 1024**3
# KursatAs 2026-08-23: Unseen shapes start conservatively because a small
# overestimate streams weights, while an underestimate can trigger WDDM paging.
_AUTO_FRACTION = 0.88
_AUTO_WEIGHT_NUCLEUS = 2 * 1024**3
_AUTO_MARGIN = 1.25
_AUTO_KEEPOUT = 1024 * 1024**2
_AUTO_MIN_POOL = 1536 * 1024**2
_AUTO_VBAR_PAGE = 32 * 1024**2
# AIMDO 0.4.11+ exposes this clamp through ModelVBAR.prioritize().  It limits
# only speculative pre-eviction for one cudaMallocAsync request; the allocator
# still performs its full OOM retry when the allocation genuinely needs it.
_AUTO_ASYNC_CLAMP = 512 * 1024**2
_AUTO_DYNAMIC_WRAPPER_KEY = "MultishotAdvance_dynamic_activation_reserve"
_auto_last = {"key": None, "model": None, "device": None}
_auto_session = {}
_auto_measure_active = {"current": None}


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


def _auto_is_dynamic(patcher):
    """Return whether this patcher is actually backed by DynamicVRAM."""
    try:
        return bool(patcher.is_dynamic())
    except Exception:
        return False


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


def _auto_cache_load():
    """Compatibility hook for the planner; stage-one AUTO has no cache."""
    return {}


def _auto_cache_store(key, pool_bytes):
    """Stage-one compatibility no-op: measurements never persist."""
    return False


def _auto_cache_floor(key, pool_bytes):
    """Stage-one compatibility no-op: measurements never persist."""
    return False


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


def _auto_shape_cells(input_shape):
    cells = 1
    try:
        for dim in list(input_shape)[1:]:
            cells *= int(dim)
    except Exception:
        return 0
    return cells


def _auto_remove_dynamic_wrapper(patcher):
    """Remove both AUTO controllers without touching another node's wrappers."""
    try:
        import comfy.patcher_extension as patcher_extension
        for wrapper_type in (
                patcher_extension.WrappersMP.PREPARE_SAMPLING,
                patcher_extension.WrappersMP.SAMPLER_SAMPLE):
            patcher.remove_wrappers_with_key(
                wrapper_type, _AUTO_DYNAMIC_WRAPPER_KEY)
        return True
    except Exception:
        return False


def _auto_install_dynamic_wrapper(patcher):
    """Install initial-cap and same-sample feedback on a Dynamic patcher."""
    if not _auto_is_dynamic(patcher):
        return False
    try:
        import comfy.patcher_extension as patcher_extension
        wrappers = (
            (patcher_extension.WrappersMP.PREPARE_SAMPLING,
             _auto_prepare_sampling_wrapper),
            (patcher_extension.WrappersMP.SAMPLER_SAMPLE,
             _auto_sampler_sample_wrapper),
        )
        for wrapper_type, wrapper in wrappers:
            patcher.remove_wrappers_with_key(
                wrapper_type, _AUTO_DYNAMIC_WRAPPER_KEY)
            patcher.add_wrapper_with_key(
                wrapper_type, _AUTO_DYNAMIC_WRAPPER_KEY, wrapper)
        return True
    except Exception as err:
        print("[Multishot-Advance] Dynamic AUTO could not install its "
              "sampling controllers (%s); leaving AIMDO untouched."
              % err, flush=True)
        return False


def _auto_bootstrap_reserve(patcher, input_shape):
    """Build a conservative, cache-free reserve for the first real step."""
    base_model = getattr(patcher, "model", None)
    stock = getattr(base_model, "h3_stock_memory_required", None)
    stock_need = 0
    try:
        shape = list(input_shape)
        if shape:
            # Match ComfyUI's normal maximum-memory preflight.
            shape[0] = int(shape[0]) * 2
        if callable(stock):
            stock_need = int(stock(shape))
    except Exception:
        stock_need = 0
    if stock_need > 0:
        reserve = max(int(stock_need * 1.30) + 1024**3, _AUTO_MIN_POOL)
        why = "stock H3 estimate %.1f GB x1.30 + 1.0 GB"
        return reserve, why % (stock_need / 2**30)

    try:
        import comfy.model_management as model_management
        device = _auto_device(patcher)
        free = max(0, int(model_management.get_free_memory(device)))
        keepout = _auto_effective_keepout(model_management)
    except Exception:
        free = 16 * 1024**3
        keepout = _AUTO_KEEPOUT
    reserve = max(_AUTO_FLOOR, int(free * 0.55))
    reserve = min(reserve, max(_AUTO_MIN_POOL, free - keepout))
    return reserve, "55% of current free VRAM (stock estimate unavailable)"


def _auto_cap_from_budget(staged, budget, reserve, keepout):
    """Convert one activation reserve into an aligned absolute VBAR cap."""
    cap = max(0, int(budget) - int(reserve) - int(keepout))
    cap = (cap // _AUTO_VBAR_PAGE) * _AUTO_VBAR_PAGE
    return min(max(0, int(staged)), cap)


def _auto_prepare_measurement(patcher, key, plan):
    """Reset peak accounting after the initial VBAR cap is in force."""
    active = _auto_measure_active.get("current")
    if not isinstance(active, dict):
        import time as _time
        active = {
            "res": None, "alloc": None, "t0": _time.time(),
            "device": _auto_device(patcher), "keys": [],
            "wrapper_owned": True,
        }
        _auto_measure_active["current"] = active
    keys = active.setdefault("keys", [])
    if key not in keys:
        keys.append(key)
    device = _auto_device(patcher)
    try:
        import torch
        torch.cuda.synchronize(device)
        torch.cuda.reset_peak_memory_stats(device)
        active["res"] = int(torch.cuda.memory_reserved(device))
        active["alloc"] = int(torch.cuda.memory_allocated(device))
        active["device"] = device
        active["dynamic_prepared"] = True
        active["feedback_done"] = False
        active["plan"] = plan
        active["feedback_error"] = None
    except Exception as err:
        active["feedback_error"] = str(err)
        print("[Multishot-Advance][AUTO] Measurement unavailable: %s; "
              "keeping the initial VBAR cap." % err, flush=True)


def _auto_apply_dynamic_vbar_plan(patcher, input_shape):
    """Turn an AUTO/manual activation reserve into a real AIMDO weight cap.

    DynamicVRAM ignores ``memory_required`` when every loaded model is dynamic.
    ModelVBAR's watermark is different: pages above it return the normal
    streamed-weight fallback, so lowering it places an actual upper bound on
    resident H3 weights while AIMDO continues reacting to WDDM pressure.
    """
    result = {
        "applied": False, "key": None, "reserve": 0, "cap": None,
        "staged": None, "free": None, "loaded": None, "budget": None,
        "keepout": None, "vbar": None, "patcher": patcher,
    }
    if not _auto_is_dynamic(patcher):
        return result
    base_model = getattr(patcher, "model", None)
    mode = getattr(base_model, "h3_activation_reserve_mode", "stock")
    if mode not in ("auto", "manual"):
        return result
    model_name = getattr(base_model, "h3_auto_reserve_model_name", None)
    if not model_name:
        return result
    device = _auto_device(patcher)
    cells = _auto_shape_cells(input_shape)
    key = _auto_key(model_name, cells, device=device)
    result["key"] = key
    if mode == "auto":
        _auto_last["key"] = key
        _auto_last["model"] = model_name
        _auto_last["device"] = device

    if mode == "manual":
        reserve = int(getattr(
            base_model, "h3_manual_activation_reserve_bytes", 0))
        why = "manual value"
    else:
        reserve, why = _auto_bootstrap_reserve(patcher, input_shape)
    result["reserve"] = reserve

    try:
        vbar = patcher._vbar_get()
        if vbar is None or not hasattr(vbar, "set_watermark"):
            raise RuntimeError("ModelVBAR watermark API is unavailable")
        staged = max(0, int(getattr(vbar, "offset", 0)))
        loaded = max(0, int(vbar.loaded_size()))
        if staged <= 0:
            raise RuntimeError("ModelVBAR contains no staged H3 weights")

        import comfy.model_management as model_management
        free = max(0, int(model_management.get_free_memory(device)))
        keepout = _auto_effective_keepout(model_management)
        # get_free_memory includes reusable PyTorch cache. Add current VBAR
        # residency because set_watermark can replace those pages with the
        # selected prefix. Preserve this pre-step budget: recalculation after
        # step one must not subtract the live activations a second time.
        budget = free + loaded
        cap = _auto_cap_from_budget(staged, budget, reserve, keepout)

        # prioritize(clamp) updates AIMDO's device-local async allocation
        # policy but also restores the full watermark; therefore cap second.
        try:
            vbar.prioritize(_AUTO_ASYNC_CLAMP)
        except TypeError:
            # Older AIMDO remains usable, but lacks the optional clamp.
            vbar.prioritize()
        vbar.set_watermark(cap)

        result.update({
            "applied": True, "cap": cap, "staged": staged,
            "free": free, "loaded": loaded, "budget": budget,
            "keepout": keepout, "vbar": vbar,
        })
        if mode == "auto":
            print("[Multishot-Advance][AUTO 1/4] Bootstrap reserve: "
                  "%.1f GB (%s)."
                  % (reserve / 2**30, why), flush=True)
            print("[Multishot-Advance][AUTO 2/4] Initial VBAR cap: "
                  "%.1f / %.1f GB staged; keepout %.1f GB; async clamp "
                  "%.0f MiB."
                  % (cap / 2**30, staged / 2**30, keepout / 2**30,
                     _AUTO_ASYNC_CLAMP / 2**20), flush=True)
            _auto_prepare_measurement(patcher, key, result)
        else:
            print("[Multishot-Advance] Dynamic MANUAL: AIMDO VBAR capped at "
                  "%.1f / %.1f GB staged; %.1f GB activation reserve + "
                  "%.1f GB driver keepout."
                  % (cap / 2**30, staged / 2**30, reserve / 2**30,
                     keepout / 2**30), flush=True)
    except Exception as err:
        print("[Multishot-Advance] Dynamic %s could not apply the AIMDO VBAR "
              "plan (%s); continuing with unmodified DynamicVRAM."
              % (mode.upper(), err), flush=True)
    return result


def _auto_prepare_sampling_wrapper(executor, model, noise_shape, conds,
                                   *args, **kwargs):
    """Run stock preparation first, then cap the now-created H3 VBAR."""
    prepared = executor(model, noise_shape, conds, *args, **kwargs)
    _auto_apply_dynamic_vbar_plan(model, noise_shape)
    return prepared


def _auto_recalibrate_after_first_step(patcher, active, step, total_steps):
    """Apply first-step feedback to the remaining steps of this same sample."""
    if active.get("feedback_done"):
        return
    active["feedback_done"] = True
    plan = active.get("plan") or {}
    if not plan.get("applied"):
        return
    try:
        import torch
        device = active.get("device") or _auto_device(patcher)
        torch.cuda.synchronize(device)
        peak_reserved = int(torch.cuda.max_memory_reserved(device))
        peak_allocated = int(torch.cuda.max_memory_allocated(device))
        base_reserved = int(active.get("res") or 0)
        base_allocated = int(active.get("alloc") or 0)
        reserved_growth = max(0, peak_reserved - base_reserved)
        allocated_growth = max(0, peak_allocated - base_allocated)
        pool = max(reserved_growth, allocated_growth)
        if pool <= 0:
            raise RuntimeError("first-step allocator growth was zero")

        measured_reserve = max(int(pool * _AUTO_MARGIN), _AUTO_MIN_POOL)
        old_cap = int(plan["cap"])
        new_cap = _auto_cap_from_budget(
            plan["staged"], plan["budget"], measured_reserve,
            plan["keepout"])
        # Do not call prioritize() here: it restores the full watermark. The
        # absolute set_watermark update is enough for later weight faults.
        plan["vbar"].set_watermark(new_cap)
        plan["measured_pool"] = pool
        plan["measured_reserve"] = measured_reserve
        plan["cap"] = new_cap
        remaining = max(0, int(total_steps) - int(step) - 1)
        direction = ("raised" if new_cap > old_cap else
                     "lowered" if new_cap < old_cap else "kept")
        print("[Multishot-Advance][AUTO 4/4] Calibration: pool %.1f GB "
              "(reserved +%.1f, allocated +%.1f); reserve %.1f -> %.1f GB; "
              "VBAR cap %s %.1f -> %.1f GB; %d step(s) remaining."
              % (pool / 2**30, reserved_growth / 2**30,
                 allocated_growth / 2**30, plan["reserve"] / 2**30,
                 measured_reserve / 2**30, direction, old_cap / 2**30,
                 new_cap / 2**30, remaining), flush=True)
    except Exception as err:
        active["feedback_error"] = str(err)
        print("[Multishot-Advance][AUTO 4/4] Calibration failed: %s; "
              "keeping the initial VBAR cap." % err, flush=True)


def _auto_sampler_sample_wrapper(executor, guider, sigmas, extra_args,
                                 callback, noise, *args, **kwargs):
    """Measure step one and retune VBAR without adding a render or step."""
    patcher = getattr(guider, "model_patcher", None)
    base_model = getattr(patcher, "model", None)
    if (not _auto_is_dynamic(patcher)
            or getattr(base_model, "h3_activation_reserve_mode", "stock")
            != "auto"):
        return executor(guider, sigmas, extra_args, callback, noise,
                        *args, **kwargs)
    active = _auto_measure_active.get("current")
    if not isinstance(active, dict) or not active.get("dynamic_prepared"):
        print("[Multishot-Advance][AUTO] First-step feedback was not armed; "
              "continuing with the initial VBAR cap.", flush=True)
        return executor(guider, sigmas, extra_args, callback, noise,
                        *args, **kwargs)

    print("[Multishot-Advance][AUTO 3/4] Measuring the first denoise step.",
          flush=True)

    def auto_callback(step, denoised, x, total_steps):
        if not active.get("feedback_done"):
            _auto_recalibrate_after_first_step(
                patcher, active, step, total_steps)
        if callback is not None:
            callback(step, denoised, x, total_steps)

    try:
        return executor(guider, sigmas, extra_args, auto_callback, noise,
                        *args, **kwargs)
    finally:
        if active.get("wrapper_owned"):
            if _auto_measure_active.get("current") is active:
                _auto_measure_active["current"] = None


def _install_auto_reserve(patcher, model_name):
    """Shape-aware memory_required on the BaseModel (clone-safe)."""

    _auto_remember_stock_estimator(patcher)

    if _auto_is_dynamic(patcher):
        # DynamicVRAM does not use memory_required to decide ModelVBAR
        # residency. Keep ComfyUI's estimator intact and let the two wrappers
        # implement AUTO through the real VBAR watermark instead.
        _auto_restore_stock_estimator(patcher)
        try:
            patcher.model.h3_auto_reserve_enabled = True
            patcher.model.h3_auto_reserve_model_name = str(model_name)
            patcher.model.h3_activation_reserve_mode = "auto"
            patcher.model.h3_manual_activation_reserve_bytes = 0
        except Exception:
            pass
        _auto_last["model"] = model_name
        if _auto_install_dynamic_wrapper(patcher):
            print("[Multishot-Advance][AUTO] Dynamic controller ready; the "
                  "first denoise step will calibrate the VBAR cap.",
                  flush=True)
        return

    def memory_required(input_shape, *args, **kwargs):
        cells = _auto_shape_cells(input_shape)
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
                    if _auto_is_dynamic(patcher):
                        # The stock H3 estimator is useful as a cold-start
                        # prior, but unlike -1 we actively turn this number
                        # into a VBAR cap and replace it with a measured pool.
                        stock_need = 0
                        try:
                            stock = getattr(
                                patcher.model,
                                "h3_stock_memory_required", None)
                            if callable(stock):
                                stock_need = int(stock(
                                    input_shape, *args, **kwargs))
                        except Exception:
                            stock_need = 0
                        if stock_need > 0:
                            reserve = max(
                                int(stock_need * 1.3) + 1024**3,
                                _AUTO_MIN_POOL)
                            how = ("first DynamicVRAM run: stock H3 pool "
                                   "%.1f GB used only as bootstrap x1.3 + "
                                   "1 GB; this run replaces it with a "
                                   "post-VBAR measurement"
                                   % (stock_need / 2**30))
                        else:
                            try:
                                import comfy.model_management as mm
                                free = int(mm.get_free_memory(device))
                            except Exception:
                                free = 16 * 1024**3
                            reserve = max(
                                _AUTO_FLOOR, int(free * 0.55))
                            reserve = min(
                                reserve,
                                max(_AUTO_MIN_POOL,
                                    free - _auto_effective_keepout(mm)
                                    if 'mm' in locals() else free - 1024**3))
                            how = ("first DynamicVRAM run: no stock estimate; "
                                   "conservative %.1f GB bootstrap"
                                   % (reserve / 2**30))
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
        if _auto_is_dynamic(patcher):
            # DynamicVRAM ignores memory_required for residency decisions. The
            # PREPARE_SAMPLING wrapper consumes this plan and applies it to the
            # actual ModelVBAR watermark after the model is prepared.
            _auto_session[key] = max(int(reserve), _AUTO_MIN_POOL)
            print("[Multishot-Advance] shape cells=%d: Dynamic AUTO plans "
                  "%.1f GB (%s); residency is enforced by AIMDO VBAR, not "
                  "memory_required."
                  % (cells, _auto_session[key] / 2**30, how), flush=True)
            return _auto_session[key]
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
        patcher.model.h3_activation_reserve_mode = "auto"
        patcher.model.h3_manual_activation_reserve_bytes = 0
    except Exception:
        # KursatAs 2026-08-23: Restricted BaseModel variants lose only the
        # failed-shot pin reset; AUTO estimation itself remains available.
        pass
    _auto_last["model"] = model_name
    if _auto_install_dynamic_wrapper(patcher):
        print("[Multishot-Advance][AUTO] Dynamic controller ready; VBAR will "
              "enforce the calculated activation reserve.", flush=True)


def _auto_begin_sampling_run(patcher):
    """Discard all prior transient AUTO state before one requested sample."""
    base_model = getattr(patcher, "model", None)
    if not getattr(base_model, "h3_auto_reserve_enabled", False):
        _auto_clear_active_plan()
        return 0
    model_name = getattr(base_model, "h3_auto_reserve_model_name", None)
    if not model_name:
        _auto_clear_active_plan()
        return 0
    device = _auto_device(patcher)
    removed = len(_auto_session)
    _auto_session.clear()
    _auto_measure_active["current"] = None
    _auto_last["key"] = None
    _auto_last["model"] = model_name
    _auto_last["device"] = device
    return removed


def _auto_measure_begin(patcher=None):
    """Open one sampling measurement.

    DynamicVRAM resets the allocator peak later, in PREPARE_SAMPLING after
    model/VBAR preparation. Legacy mode keeps the original pre-sample timing.
    """
    import time as _t
    device = _auto_device(patcher)
    before = {"res": None, "alloc": None, "t0": _t.time(),
              "device": device, "keys": []}
    dynamic_auto = (_auto_is_dynamic(patcher) and bool(getattr(
        getattr(patcher, "model", None), "h3_auto_reserve_enabled", False)))
    try:
        import torch
        if not dynamic_auto:
            torch.cuda.reset_peak_memory_stats(device)
            before["res"] = int(torch.cuda.memory_reserved(device))
            before["alloc"] = int(torch.cuda.memory_allocated(device))
    except Exception:
        pass
    _auto_measure_active["current"] = before
    return before


def _auto_measure_end(before, patcher=None, steps=None):
    """Close transient diagnostics; never publish or persist a measurement."""
    import time as _t
    if not isinstance(before, dict):
        before = {"res": before, "t0": None}
    elapsed = (_t.time() - before["t0"]) if before.get("t0") else None
    plan = before.get("plan") or {}
    _auto_clear_active_plan()
    if _auto_measure_active.get("current") is before:
        _auto_measure_active["current"] = None
    if before.get("dynamic_prepared"):
        if before.get("feedback_done") and plan.get("measured_pool"):
            timing = ("; %.1fs total, %.1fs/step"
                      % (elapsed, elapsed / max(1, int(steps)))
                      if elapsed is not None and steps else "")
            peak_text = ""
            try:
                import torch
                device = before.get("device") or _auto_device(patcher)
                peak_text = ("; peak reserved %.1f GB, allocated "
                             "%.1f GB"
                             % (int(torch.cuda.max_memory_reserved(device))
                                / 2**30,
                                int(torch.cuda.max_memory_allocated(device))
                                / 2**30))
            except Exception:
                pass
            print("[Multishot-Advance][AUTO] Sampling complete: VBAR cap "
                  "%.1f GB; reserve %.1f GB%s%s."
                  % (int(plan.get("cap", 0)) / 2**30,
                     int(plan.get("measured_reserve", 0)) / 2**30,
                     timing, peak_text), flush=True)
        return
    if before.get("res") is None:
        return
    try:
        import torch
        device = before.get("device") or _auto_device(patcher)
        peak = torch.cuda.max_memory_reserved(device)
        peak_allocated = torch.cuda.max_memory_allocated(device)
        total = torch.cuda.get_device_properties(device).total_memory
        mode = getattr(getattr(patcher, "model", None),
                       "h3_activation_reserve_mode", "stock").upper()
        timing = ("%.1fs total, %.1fs/step"
                  % (elapsed, elapsed / max(1, int(steps)))
                  if elapsed is not None and steps else "timing unavailable")
        print("[Multishot-Advance][VRAM] %s sampling finished: %s; torch "
              "peak reserved %.1f GB, allocated %.1f GB."
              % (mode, timing, peak / 2**30, peak_allocated / 2**30),
              flush=True)
        if peak >= total * 0.97:
            print(f"[Multishot-Advance] WARNING: peak reserved "
                  f"{peak/2**30:.1f} GB of {total/2**30:.1f} GB - the "
                  f"allocator hit the card's ceiling; any overflow was "
                  f"paged to system RAM by the driver (silent, slow).",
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
                "With DynamicVRAM, AUTO applies a real post-load AIMDO VBAR "
                "weight cap, measures the first normal denoise step, then "
                "retunes that cap for the remaining steps of the same sample. "
                "It adds no render or sampler step and currently reads/writes "
                "no cache. Set a positive number only to pin the reserve by "
                "hand; that number is valid for one resolution/payload "
                "combination."})}}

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

    def load(self, model_name, activation_reserve_gb=-1.0):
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
            _auto_remove_dynamic_wrapper(patcher)
            try:
                patcher.model.h3_auto_reserve_enabled = False
                patcher.model.h3_auto_reserve_model_name = None
                patcher.model.h3_activation_reserve_mode = "stock"
                patcher.model.h3_manual_activation_reserve_bytes = 0
            except Exception:
                pass
            print("[Multishot-Advance] activation reserve: ComfyUI stock "
                  "estimator (H3 override disabled)", flush=True)
        elif reserve_gb > 0:
            _cap = int(reserve_gb * (1024 ** 3))
            try:
                patcher.model.h3_auto_reserve_enabled = False
                patcher.model.h3_auto_reserve_model_name = str(model_name)
                patcher.model.h3_activation_reserve_mode = "manual"
                patcher.model.h3_manual_activation_reserve_bytes = _cap
            except Exception:
                pass
            # KursatAs 2026-08-23: Store the override on the shared BaseModel
            # so ModelPatcher clones retain the manual reserve.
            patcher.model.memory_required = lambda *a, _c=_cap, **k: _c
            patcher.memory_required = lambda *a, _c=_cap, **k: _c
            dynamic = _auto_install_dynamic_wrapper(patcher)
            print(f"[Multishot-Advance] activation reserve PINNED at "
                  f"{reserve_gb:.1f} GB (manual - correct for one "
                  f"resolution only; 0 = auto adapts to any)"
                  f"{' and enforced through AIMDO VBAR' if dynamic else ''}",
                  flush=True)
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

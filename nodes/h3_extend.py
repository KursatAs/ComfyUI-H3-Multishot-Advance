"""Plan H3 extend-take windows without performing sampling."""

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

# KursatAs 2026-08-23: Valid H3 lengths satisfy (frames - 5) % 17 == 0.
_GRID = (5, 17)
# KursatAs 2026-08-23: Prefer the largest fitting window to minimize joins.
_WINDOWS = (243, 226, 209, 192, 175, 158, 141, 124, 107, 90)
# KursatAs 2026-08-23: Reserve cells use 24 channels and the fitted H3 time grid.
# KursatAs 2026-08-23: Conservative family defaults came from local profiling.
_GGUF_RATE_GB_PER_MCELL = 2.4
_NATIVE_RATE_GB_PER_MCELL = 4.3
_KEEPOUT_GB = 1.0
_WDDM_FRAC = 0.09
_DEFAULT_WEIGHTS_GB = 15.0
_RESIDENT_TARGET = 0.6


def _snap_grid(frames):
    a, b = _GRID
    f = max(a + b, int(frames))
    return a + b * max(1, int(round((f - a) / float(b))))


def _cells(width, height, frames):
    t_lat = 0.2961 * frames + 0.35
    return 24.0 * t_lat * (height / 16.0) * (width / 16.0)


def _model_device(model, model_management):
    device = getattr(model, "load_device", None)
    return device if device is not None else model_management.get_torch_device()


def _card_total_gb(model=None):
    try:
        import comfy.model_management as mm
        return mm.get_total_memory(_model_device(model, mm)) / 2**30
    except Exception:
        return 24.0


def _card_keepout_gb():
    """Match AUTO reserve's baseline or a larger ComfyUI reserve_vram value."""
    try:
        import comfy.model_management as mm
        configured = float(mm.extra_reserved_memory()) / 2**30
    except Exception:
        configured = 0.0
    return max(_KEEPOUT_GB, configured)


def _weights_gb(model):
    if model is None:
        return _DEFAULT_WEIGHTS_GB, "assumed (wire the MODEL for a real figure)"
    try:
        return model.model_size() / 2**30, "from the wired model"
    except Exception:
        return _DEFAULT_WEIGHTS_GB, "assumed (model_size unavailable)"


def _rate_gb_per_mcell(model):
    """Pool per million latent cells from the model-family default.

    Stage-one Dynamic AUTO intentionally has no persistent measurement cache,
    so the planning-only node must not imply that it can reuse live feedback.
    """
    try:
        try:
            from .h3_model_runtime import _model_family
        except ImportError:
            from h3_model_runtime import _model_family
        checkpoint = getattr(getattr(model, "model", None),
                             "h3_checkpoint_name", "")
        family = _model_family(checkpoint) if checkpoint else "gguf"
        rate = (_NATIVE_RATE_GB_PER_MCELL if family == "native"
                else _GGUF_RATE_GB_PER_MCELL)
        return rate, "family default (AUTO cache disabled)"
    except Exception:
        pass
    return _GGUF_RATE_GB_PER_MCELL, "GGUF default (AUTO cache disabled)"


def plan_take(take_seconds, window, width, height, fps, pin_frames, model=None):
    """Used by Multishot Advance Controls when take_seconds > 0."""
    want = int(round(float(take_seconds) * int(fps)))
    why = ""
    if window == "auto":
        total = _card_total_gb(model)
        w_gb, w_src = _weights_gb(model)
        rate, r_src = _rate_gb_per_mcell(model)
        # KursatAs 2026-08-23: A window fits when its pool and target weight
        # residency fit; remaining weights may stream safely.
        margins = _card_keepout_gb() + total * _WDDM_FRAC
        budget = total - margins - _RESIDENT_TARGET * w_gb
        chosen = None
        for cand in _WINDOWS:
            pool = rate * _cells(width, height, cand) / 1e6
            if pool <= budget:
                chosen = cand
                break
        if chosen is None:
            chosen = _WINDOWS[-1]
            why = (" | WARNING: even %d frames estimates a %.1f GB pool "
                   "against %.1f GB of room - expect heavy streaming; "
                   "lower the resolution or load a smaller model"
                   % (chosen, rate * _cells(width, height, chosen) / 1e6,
                      budget))
        f = chosen
        est = rate * _cells(width, height, f) / 1e6
        stream = max(0.0, est + w_gb - (total - margins))
        why = (" | auto: %.0f GB card, weights %.1f GB (%s), pool rate %.2f "
               "GB/Mcell (%s) -> %d-frame window estimates a %.1f GB pool%s"
               % (total, w_gb, w_src, rate, r_src, f, est,
                  (", ~%.1f GB of weights will stream" % stream)
                  if stream > 0.3 else ", weights fully resident")) + why
    else:
        f = _snap_grid(int(window))
    step = max(1, f - int(pin_frames))
    n = 1
    while f + (n - 1) * step < want:
        n += 1
    total_frames = f + (n - 1) * step
    summary = ("EXTEND TAKE: %.1f s requested -> %d windows x %d frames "
               "(pin %d) = %d delivered frames = %.1f s%s"
               % (float(take_seconds), n, f, int(pin_frames), total_frames,
                  total_frames / float(fps), why))
    print("[Multishot-Advance] " + summary, flush=True)
    return (n, f, total_frames, summary)

# -*- coding: utf-8 -*-
"""Upscale and per-shot output helpers for H3 Multishot Advance."""

try:
    from .h3_console import h3_console_info as _h3_console_info
    from .h3_console import h3_console_warning as _h3_console_warning
except Exception:
    from h3_console import h3_console_info as _h3_console_info
    from h3_console import h3_console_warning as _h3_console_warning

try:
    from .h3_notify import (
        h3_error as _h3_error,
        h3_warning as _h3_warning,
    )
except Exception:
    try:
        from h3_notify import (
            h3_error as _h3_error,
            h3_warning as _h3_warning,
        )
    except Exception:
        def _h3_noop(*_args, **_kwargs):
            return False
        _h3_error = _h3_warning = _h3_noop


def _h3_fail(message, exc_type=RuntimeError,
             title="Multishot Advance Sampler", tag=None):
    msg = str(message)
    _h3_error(msg, title=title, tag=tag)
    return exc_type(msg)


def _up_model_list():
    try:
        import folder_paths
        return folder_paths.get_filename_list("upscale_models")
    except Exception:
        return []


def _load_up_model(name):
    """Load an upscale model through ComfyUI's current loader node."""
    from comfy_extras.nodes_upscale_model import UpscaleModelLoader
    out = UpscaleModelLoader().load_model(name)
    # KursatAs 2026-08-23: Accept both V3 NodeOutput and legacy tuple results.
    for attr in ("result", "results"):
        if hasattr(out, attr):
            out = getattr(out, attr)
            break
    while isinstance(out, (tuple, list)):
        out = out[0]
    if not hasattr(out, "patcher"):
        _msg = (
            "upscale_model_name=%r loaded, but the result has no .patcher - "
            "ComfyUI's upscale loader has changed shape again. Wire a Load "
            "Upscale Model node instead, or set upscale_model_name to "
            "(none)." % name)
        raise _h3_fail(_msg, RuntimeError, "H3 upscale model",
                       tag="MultishotAdvanceSampler")
    return out


def _write_shot_mp4(imgs, wav, sr, prefix, label, tag):
    """Save a decoded shot without allowing save failure to stop rendering."""
    try:
        import os
        from fractions import Fraction
        import folder_paths
        from comfy_api.latest import InputImpl, Types
        w = wav if wav.ndim == 3 else wav.unsqueeze(0)
        folder, fname, counter, _sub, _pfx = folder_paths.get_save_image_path(
            prefix, folder_paths.get_output_directory(),
            imgs.shape[2], imgs.shape[1])
        path = os.path.join(folder, f"{fname}_{counter:05}_.mp4")
        InputImpl.VideoFromComponents(Types.VideoComponents(
            images=imgs.detach().cpu(),
            audio={"waveform": w.detach().cpu(), "sample_rate": sr},
            frame_rate=Fraction(24))).save_to(path)
        # KursatAs 2026-08-24: Console presentation uses the shared product
        # prefix; `tag` remains an internal notification identity only.
        _h3_console_info("%s -> %s", label, path)
        return path
    except Exception as e:
        _h3_console_warning(
            "%s FAILED to save (render continues): %s", label, e)
        return None


def _up_model_factor(model, default=4.0):
    """Return a model's fixed enlargement factor for cost prediction."""
    for attr in ("scale", "scale_factor", "upscale_factor"):
        v = getattr(model, attr, None)
        if v is None:
            v = getattr(getattr(model, "model", None), attr, None)
        try:
            if v and float(v) > 0:
                return float(v)
        except (TypeError, ValueError):
            pass
    return default


def _upscale_frames(imgs, scale, model, tag):
    """Upscale decoded pixels one shot at a time."""
    if model is None and (not scale or abs(scale - 1.0) < 1e-6):
        return imgs
    import comfy.utils
    h, w = int(imgs.shape[1]), int(imgs.shape[2])
    if model is not None:
        from comfy_extras.nodes_upscale_model import ImageUpscaleWithModel
        import comfy.model_management as _mm
        import os as _os
        import torch as _t
        # KursatAs 2026-08-23: Preallocate output and process chunks to avoid a
        # second full fp32 shot allocation.
        _n = int(imgs.shape[0])
        _ch = max(1, int(_os.environ.get("H3_UPSCALE_CHUNK", "16")))
        if _n > _ch:
            _out = None
            for _s in range(0, _n, _ch):
                _p = ImageUpscaleWithModel().upscale(model, imgs[_s:_s + _ch])[0]
                if _out is None:
                    _out = _t.empty((_n,) + tuple(_p.shape[1:]), dtype=_p.dtype)
                _out[_s:_s + int(_p.shape[0])] = _p
                del _p
            imgs = _out
        else:
            imgs = ImageUpscaleWithModel().upscale(model, imgs)[0]
        # KursatAs 2026-08-23: Evict the upscaler before the next DiT load.
        try:
            _upscale_device = (getattr(model, "load_device", None)
                               or _mm.get_torch_device())
            # KursatAs 2026-08-23: Model management also releases DynamicVRAM arenas.
            _mm.free_memory(1e30, _upscale_device)
            _mm.soft_empty_cache()
        except Exception as _e:
            _h3_console_warning(
                "upscale: could not free the upscaler (%s) - the next shot "
                "may load the DiT partially and run far slower", _e)
        _h3_console_info(
            "upscale: model %dx%d -> %dx%d", w, h,
            int(imgs.shape[2]), int(imgs.shape[1]))
        if scale and abs(scale - 1.0) > 1e-6:
            # KursatAs 2026-08-23: Resize the fixed-factor result to requested size.
            th, tw = int(round(h * scale)), int(round(w * scale))
            x = imgs.movedim(-1, 1)
            x = comfy.utils.common_upscale(x, tw, th, "lanczos", "disabled")
            imgs = x.movedim(1, -1)
            _h3_console_info("upscale: resized to %dx%d", tw, th)
        return imgs
    th, tw = int(round(h * scale)), int(round(w * scale))
    x = imgs.movedim(-1, 1)
    x = comfy.utils.common_upscale(x, tw, th, "lanczos", "disabled")
    _h3_console_info("upscale: lanczos %dx%d -> %dx%d", w, h, tw, th)
    return x.movedim(1, -1)


def _upscale_frames_with_fallback(imgs, scale, model, tag, clip_number):
    """Use an optional model when possible, otherwise preserve the render."""
    try:
        return _upscale_frames(imgs, scale, model, tag), model
    except Exception as exc:
        msg = (
            "The optional upscale model failed on clip %d (%s). The model is "
            "disabled and this clip continues with Lanczos/original frames."
            % (int(clip_number), exc)
        )
        _h3_console_warning(msg)
        _h3_warning(msg, title="H3 upscale fallback",
                    tag="MultishotAdvanceSampler:upscale-runtime-fallback")
        return _upscale_frames(imgs, scale, None, tag), None


_UPSCALER_UTILS = None


def _load_upscaler_utils():
    """Load and cache the optional latent-upscaler utility module."""
    global _UPSCALER_UTILS
    if _UPSCALER_UTILS is not None:
        return _UPSCALER_UTILS
    import importlib.util
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    custom_nodes = os.path.dirname(root)
    candidates = [
        os.path.join(here, "ComfyUI-MiniMaxH3_LatentUpscaler", "utils.py"),
        os.path.join(root,
                     "ComfyUI-MiniMaxH3_LatentUpscaler", "utils.py"),
        os.path.join(custom_nodes,
                     "ComfyUI-MiniMaxH3_LatentUpscaler", "utils.py"),
    ]
    try:
        import folder_paths
        for d in folder_paths.get_folder_paths("custom_nodes"):
            candidates.append(
                os.path.join(d, "ComfyUI-MiniMaxH3_LatentUpscaler", "utils.py"))
    except Exception:
        pass
    for path in candidates:
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location(
                "h3_latent_upscaler_utils", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _UPSCALER_UTILS = mod
            return mod
    _msg = (
        "two_pass_upscale needs the ComfyUI-MiniMaxH3_LatentUpscaler pack "
        "(github.com/Tr1dae/ComfyUI-MiniMaxH3_LatentUpscaler) installed in "
        "custom_nodes - it provides the NestedTensor upscale/re-noise math.")
    raise _h3_fail(_msg, RuntimeError, "H3 two-pass upscaler",
                   tag="MultishotAdvanceSampler")


def _upscale_av_exact(tr, latent_dict, target_h, target_w):
    """Resize only the video member of an AV latent to exact grid dimensions."""
    import torch.nn.functional as F
    members, was_nested = tr.extract_tensor(latent_dict["samples"])
    v = members[0]
    orig = tuple(v.shape)
    x = v
    # KursatAs 2026-08-23: Flatten time for 2D spatial interpolation.
    if len(orig) > 4:
        x = x.reshape(orig[0], orig[1], -1, orig[-2], orig[-1])
        x = x.movedim(2, 1).reshape(-1, orig[1], orig[-2], orig[-1])
    x = F.interpolate(x, size=(target_h, target_w), mode="bilinear",
                      align_corners=False)
    if len(orig) > 4:
        x = x.reshape(orig[0], -1, orig[1], target_h, target_w).movedim(2, 1)
    out = latent_dict.copy()
    out["samples"] = tr.wrap_tensor([x, *members[1:]], was_nested=was_nested)
    return out

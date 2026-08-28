# -*- coding: utf-8 -*-
"""Sampler-specific shot-cache fingerprint construction."""

import functools as _functools
import hashlib as _hashlib
import importlib as _importlib
import os as _os

try:
    from .h3_cache import _H3_SHOT_CACHE_VERSION, _h3_cache_fingerprint
except Exception:
    from h3_cache import _H3_SHOT_CACHE_VERSION, _h3_cache_fingerprint

try:
    from .h3_prompt_contract import H3_PROMPT_CONTRACT_REVISION
except ImportError:
    from h3_prompt_contract import H3_PROMPT_CONTRACT_REVISION


# KursatAs 2026-08-24: Persistent projects intentionally ignore LoRA/model
# patch payloads so later shots can change LoRA without invalidating the prefix.
# Only execution settings that alter attention are normalized here.
def _h3_attention_value(value, depth=0):
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return repr(value)
    if depth >= 8:
        return {"type": "%s.%s" % (
            type(value).__module__, type(value).__qualname__)}
    if isinstance(value, dict):
        return {
            str(key): _h3_attention_value(item, depth + 1)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_h3_attention_value(item, depth + 1) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [_h3_attention_value(item, depth + 1) for item in value]
        return sorted(items, key=lambda item: repr(item))
    if callable(value):
        return _h3_attention_callable(value, depth + 1)
    return {"type": "%s.%s" % (
        type(value).__module__, type(value).__qualname__)}


def _h3_attention_callable(fn, depth=0):
    if depth >= 8:
        return {"kind": "callable", "type": "%s.%s" % (
            type(fn).__module__, type(fn).__qualname__)}
    if isinstance(fn, _functools.partial):
        return {
            "kind": "partial",
            "function": _h3_attention_callable(fn.func, depth + 1),
            "args": _h3_attention_value(fn.args, depth + 1),
            "keywords": _h3_attention_value(fn.keywords or {}, depth + 1),
        }

    function = getattr(fn, "__func__", fn)
    module_name = str(getattr(function, "__module__", "") or "")
    qualname = str(getattr(
        function, "__qualname__", getattr(function, "__name__", "")) or "")
    result = {
        "kind": "callable",
        "module": module_name,
        "name": qualname,
    }
    code = getattr(function, "__code__", None)
    if code is not None:
        result["code"] = _hashlib.sha256(code.co_code).hexdigest()[:20]
        closure = getattr(function, "__closure__", None) or ()
        values = {}
        for name, cell in zip(code.co_freevars, closure):
            try:
                values[str(name)] = _h3_attention_value(
                    cell.cell_contents, depth + 1)
            except ValueError:
                values[str(name)] = "<empty>"
        if values:
            result["closure"] = values

        source = str(getattr(code, "co_filename", "") or "")
        try:
            stat = _os.stat(source)
            result["source"] = {
                "name": _os.path.basename(source),
                "size": int(stat.st_size),
                "mtime_ns": int(stat.st_mtime_ns),
            }
        except OSError:
            pass
    else:
        state = getattr(fn, "__dict__", None)
        if isinstance(state, dict) and state:
            result["state"] = _h3_attention_value(state, depth + 1)
        call = getattr(type(fn), "__call__", None)
        call_code = getattr(call, "__code__", None)
        if call_code is not None:
            result["call_code"] = _hashlib.sha256(
                call_code.co_code).hexdigest()[:20]
        if not qualname and not state and call_code is None:
            result["runtime_guard"] = id(fn)

    container = getattr(fn, "container_function", None)
    if callable(container) and container is not fn:
        result["container"] = _h3_attention_callable(container, depth + 1)
    return result


def _h3_attention_patch_subset(value):
    if not isinstance(value, dict):
        return None
    selected = {}
    for key, item in value.items():
        name = str(key).lower()
        if "attn" in name or "attention" in name:
            selected[str(key)] = _h3_attention_value(item)
    return selected or None


def _h3_attention_identity(model):
    options = getattr(model, "model_options", None)
    transformer = options.get("transformer_options", {}) \
        if isinstance(options, dict) else {}
    selected = {}
    if isinstance(transformer, dict):
        for key, value in transformer.items():
            name = str(key).lower()
            if (name.startswith("sol_") or "attn" in name
                    or "attention" in name):
                selected[str(key)] = _h3_attention_value(value)
            elif name in ("patches", "patches_replace"):
                subset = _h3_attention_patch_subset(value)
                if subset:
                    selected[str(key)] = subset

    object_patches = {}
    for key, value in (getattr(model, "object_patches", {}) or {}).items():
        name = str(key).lower()
        if "attn" in name or "attention" in name:
            object_patches[str(key)] = _h3_attention_value(value)

    global_attention = {}
    try:
        attention_module = _importlib.import_module(
            "comfy.ldm.modules.attention")
        for name in ("optimized_attention", "optimized_attention_masked"):
            value = getattr(attention_module, name, None)
            if callable(value):
                global_attention[name] = _h3_attention_callable(value)
    except Exception:
        global_attention["runtime"] = "unavailable"

    return {
        "revision": 1,
        "transformer": selected,
        "object_patches": object_patches,
        "global": global_attention,
    }


def _h3_checkpoint_identity(model):
    base_model = getattr(model, "model", None)
    name = str(getattr(base_model, "h3_checkpoint_name", "") or "")
    path = str(getattr(base_model, "h3_checkpoint_path", "") or "")
    if not path and name:
        try:
            import folder_paths
            path = str(folder_paths.get_full_path(
                "diffusion_models", name) or "")
        except Exception:
            path = ""

    result = {"name": name}
    if path:
        normalized = _os.path.normcase(_os.path.abspath(path))
        result["path"] = normalized
        try:
            stat = _os.stat(normalized)
            result["size"] = int(stat.st_size)
            result["mtime_ns"] = int(stat.st_mtime_ns)
        except OSError:
            result["missing"] = True
    else:
        result["runtime_guard"] = id(base_model if base_model is not None
                                     else model)
    return result


def h3_build_sampler_cache_base(
        *, width, height, frames_per_shot, seed, steps, seed_per_shot,
        sampler_name, scheduler, sigmas, memory_frames, anchor_frames,
        bank_pinned, chain_gain_control, bank_clip_frames, continuity,
        color_level, join_anchor_noise, join_blend, handoff_release,
        bank_ref_noise, end_anchor, join_fx, audio_lock, handoff_taper,
        handoff_depth, self_anchor_voice, reference_image_size,
        preview_first_shot, save_every_shot, output_scale,
        upscale_model_name, pin_frames, pin_noise,
        pin_renorm, reference_subjects, audio_pin_frames, model, clip,
        video_vae, audio_vae, start_image, keyframe_images, first_frame,
        last_frame, reference_images, guide_audio, voice_ref, voice_ref_2,
        voice_ref_3, reference_video,
        reference_video_audio,
        reference_video_audio_role="voice_timbre_reference",
        project=None):
    project_mode = (
        isinstance(project, dict)
        and project.get("type") == "MULTISHOT_ADVANCE_PROJECT"
    )
    return {
        "version": _H3_SHOT_CACHE_VERSION,
        "prompt_contract_revision": H3_PROMPT_CONTRACT_REVISION,
        "node": "MultishotAdvanceSampler",
        # KursatAs 2026-08-23: Exclude volatile IDs from persistent projects.
        "project_cache": 1 if project_mode else 0,
        # KursatAs 2026-08-19: speech guard changes conditioning refs;
        # old prefix caches were built with voice/audio always riding along.
        "speech_guard": 2,
        # KursatAs 2026-08-18: Keep total shot_count out of the base key
        # so a 2-shot cache can resume when the user extends the same project
        # to 3+ shots. Prefix keys still include the exact prior prompts.
        "width": int(width),
        "height": int(height),
        "frames_per_shot": int(frames_per_shot),
        "seed": int(seed),
        "steps": int(steps),
        "seed_per_shot": bool(seed_per_shot),
        "sampler_name": str(sampler_name),
        "scheduler": str(scheduler),
        "sigmas": _h3_cache_fingerprint(sigmas),
        "memory_frames": int(memory_frames),
        "anchor_frames": int(anchor_frames),
        "bank_pinned": int(bank_pinned),
        "chain_gain_control": str(chain_gain_control),
        "bank_clip_frames": int(bank_clip_frames),
        "continuity": str(continuity),
        "color_level": str(color_level),
        "join_anchor_noise": float(join_anchor_noise),
        "join_blend": bool(join_blend),
        "handoff_release": float(handoff_release),
        "bank_ref_noise": float(bank_ref_noise),
        "end_anchor": bool(end_anchor),
        "join_fx": str(join_fx),
        "audio_lock": bool(audio_lock),
        "handoff_taper": int(handoff_taper),
        "handoff_depth": str(handoff_depth),
        "self_anchor_voice": bool(self_anchor_voice),
        "reference_image_size": str(reference_image_size),
        # KursatAs 2026-08-24: Master normalization is reversible final
        # assembly; cached frames stay pre-normalized across setting changes.
        "preview_first_shot": bool(preview_first_shot),
        "save_every_shot": bool(save_every_shot),
        "output_scale": float(output_scale),
        "upscale_model_name": str(upscale_model_name),
        "pin_frames": str(pin_frames),
        "pin_noise": float(pin_noise),
        "pin_renorm": bool(pin_renorm),
        "reference_subjects": str(reference_subjects),
        "audio_pin_frames": int(audio_pin_frames),
        "model": {
            "class": type(model).__name__,
            "patch_policy": "lora_ignored_v1",
            "checkpoint": _h3_checkpoint_identity(model),
            "attention": _h3_attention_identity(model),
            **({} if project_mode else {"id": id(model)}),
        },
        "clip": {"class": type(clip).__name__,
                 "name": str(getattr(clip, "h3_clip_name", "") or ""),
                 "type": str(getattr(clip, "h3_clip_type", "") or ""),
                 "mmproj": str(getattr(clip, "h3_mmproj_name", "") or ""),
                 **({} if project_mode else {"id": id(clip)})},
        "video_vae": {"class": type(video_vae).__name__,
                      "name": str(getattr(video_vae, "h3_vae_name", "") or ""),
                      "role": str(getattr(video_vae, "h3_vae_role", "") or ""),
                      **({} if project_mode else {"id": id(video_vae)})},
        "audio_vae": {"class": type(audio_vae).__name__,
                      "name": str(getattr(audio_vae, "h3_vae_name", "") or ""),
                      "role": str(getattr(audio_vae, "h3_vae_role", "") or ""),
                      **({} if project_mode else {"id": id(audio_vae)})},
        "inputs": {
            "start_image": _h3_cache_fingerprint(start_image),
            "keyframe_images": _h3_cache_fingerprint(keyframe_images),
            "first_frame": _h3_cache_fingerprint(first_frame),
            "last_frame": _h3_cache_fingerprint(last_frame),
            "reference_images": _h3_cache_fingerprint(reference_images),
            "guide_audio": _h3_cache_fingerprint(guide_audio),
            "voice_ref": _h3_cache_fingerprint(voice_ref),
            "voice_ref_2": _h3_cache_fingerprint(voice_ref_2),
            "voice_ref_3": _h3_cache_fingerprint(voice_ref_3),
            "reference_video": _h3_cache_fingerprint(reference_video),
            "reference_video_audio": _h3_cache_fingerprint(
                reference_video_audio),
            "reference_video_audio_role": str(reference_video_audio_role),
        },
    }

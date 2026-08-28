# -*- coding: utf-8 -*-
"""Pre-render setup helpers for the H3 Multishot memory sampler."""

try:
    from .h3_console import (
        h3_console_info as _h3_console_info,
        h3_console_warning as _h3_console_warning,
    )
except Exception:
    from h3_console import (
        h3_console_info as _h3_console_info,
        h3_console_warning as _h3_console_warning,
    )

try:
    from .h3_notify import (
        h3_error as _h3_error,
        h3_info as _h3_info,
        h3_warning as _h3_warning,
    )
except Exception:
    try:
        from h3_notify import (
            h3_error as _h3_error,
            h3_info as _h3_info,
            h3_warning as _h3_warning,
        )
    except Exception:
        def _h3_noop(*_args, **_kwargs):
            return False
        _h3_info = _h3_warning = _h3_error = _h3_noop

try:
    from .h3_upscale import (
        _load_up_model,
        _load_upscaler_utils,
        _up_model_factor,
    )
except Exception:
    from h3_upscale import (
        _load_up_model,
        _load_upscaler_utils,
        _up_model_factor,
    )


def _h3_fail(message, exc_type=RuntimeError,
             title="Multishot Advance Sampler", tag=None):
    msg = str(message)
    _h3_error(msg, title=title, tag=tag)
    return exc_type(msg)


def h3_apply_sampler_overrides(sampler_name, scheduler, sampler_override,
                               scheduler_override):
    if sampler_override and str(sampler_override).strip():
        sampler_name = str(sampler_override).strip()
    if scheduler_override and str(scheduler_override).strip():
        scheduler = str(scheduler_override).strip()
    return sampler_name, scheduler


def h3_prepare_shots(script, shot_count, parse_script):
    parsed_shots = list(parse_script(script))
    shots = list(parsed_shots)
    n = shot_count if shot_count > 0 else len(shots)
    if len(shots) > n:
        # KursatAs 2026-08-24: shot_count remains an intentional preview limit;
        # warn before rendering only the selected leading clips.
        msg = (
            "%d non-empty clip blocks were supplied while shot_count is %d. "
            "Only the first %d clips will render."
            % (len(shots), n, n))
        _h3_console_warning(msg)
        _h3_warning(
            msg, title="Multishot Advance shot count limit",
            tag="MultishotAdvanceSampler:shot-count-limit")
        shots = shots[:n]
    while len(shots) < n:
        shots.append(shots[-1])

    duplicate_pairs = []
    for idx in range(1, len(shots)):
        if str(shots[idx]).strip() == str(shots[idx - 1]).strip():
            duplicate_pairs.append("%d/%d" % (idx, idx + 1))
    if duplicate_pairs:
        msg = (
            "adjacent clip prompts are identical (%s); each remains a "
            "separate render and may repeat the previous action."
            % ", ".join(duplicate_pairs))
        _h3_console_warning(msg)
        _h3_warning(
            msg, title="Multishot Advance duplicate clips",
            tag="MultishotAdvanceSampler:adjacent-duplicate-clips")
    return shots, n


def h3_prepare_sigmas_and_sampler(model, scheduler, steps, sigmas,
                                  sampler_name, ncs):
    if sigmas is not None and len(sigmas) > 1:
    # KursatAs 2026-08-23: A supplied sigma schedule overrides derived settings.
        steps = int(len(sigmas)) - 1
        _h3_console_info(
            "custom sigmas supplied (%d steps): the steps and scheduler "
            "widgets are ignored for this run.", steps)
    else:
        sigmas = ncs.BasicScheduler().get_sigmas(model, scheduler,
                                                 steps, 1.0)[0]
    sampler = ncs.KSamplerSelect().get_sampler(sampler_name)[0]
    return steps, sigmas, sampler


def h3_prepare_two_pass(two_pass_upscale, continuity, width, height,
                        frames_per_shot, steps, sigmas, upscale_factor,
                        pass1_fraction, upscale_audio_denoise, mmh3):
    # KursatAs 2026-08-23: Reject two-pass latent handoff because its grids
    # cannot preserve a bit-identical pin.
    _tp_tr = _tp_w1 = _tp_h1 = _tp_sig_hi = _tp_sig_lo = None
    _tp_lat_th = _tp_lat_tw = None
    _tp_lat_h1 = _tp_lat_w1 = None
    if two_pass_upscale:
        if continuity == "latent_handoff":
            _msg = (
                "two_pass_upscale is not compatible with continuity="
                "'latent_handoff'. That mode renoises the previous tail "
                "into the CURRENT trajectory at every step, and a "
                "two-pass render is two trajectories - the handoff would "
                "be dropped halfway. Use continuity=context_pin, which "
                "does support two_pass_upscale (the pin is resampled "
                "onto the pass-1 grid), or turn two_pass_upscale off.")
            raise _h3_fail(_msg, ValueError, "H3 incompatible settings",
                           tag="MultishotAdvanceSampler")
        _tp_tr = _load_upscaler_utils()
        _f = max(1.0, float(upscale_factor))
        _tp_w1 = max(32, int(round(width / _f / 32)) * 32)
        _tp_h1 = max(32, int(round(height / _f / 32)) * 32)
        _k = int(round(steps * float(pass1_fraction)))
        _k = max(1, min(steps - 1, _k))
        _tp_sig_hi, _tp_sig_lo = sigmas[:_k + 1], sigmas[_k:]
        _probe, _ = mmh3._empty_av_latent(width, height, frames_per_shot)
        _pv = _probe["samples"]
        _pv = _pv.unbind()[0] if getattr(_pv, "is_nested", False) else _pv
        _tp_lat_th, _tp_lat_tw = int(_pv.shape[-2]), int(_pv.shape[-1])
        del _probe, _pv
        print(f"[Multishot-Advance] two-pass: {_tp_w1}x{_tp_h1} for {_k} steps -> "
              f"latent x{width / _tp_w1:.2f} -> {width}x{height} for "
              f"{steps - _k} steps (audio_denoise "
              f"{upscale_audio_denoise}).", flush=True)
    return (_tp_tr, _tp_w1, _tp_h1, _tp_sig_hi, _tp_sig_lo,
            _tp_lat_th, _tp_lat_tw, _tp_lat_h1, _tp_lat_w1)


def h3_reference_cap(bank_pinned, memory_frames):
    # KursatAs 2026-08-23: H3 accepts at most three video references.
    return max(1, min(3, int(bank_pinned) + int(memory_frames)))


def _has_batch(x):
    try:
        return x is not None and int(x.shape[0]) > 0
    except Exception:
        return x is not None


def h3_reference_rows_expected(n, cap, reference_images, reference_video,
                               voice_ref, start_image, self_anchor_voice,
                               full_reference_prompt=False,
                               rolling_bank_enabled=True):
    # KursatAs 2026-08-28: Checkpoint warnings follow rows that can actually
    # reach conditioning. FLF and first-frame may keep a bank for bookkeeping,
    # but their runtime paths never submit those rolling rows to the model.
    return (
        (rolling_bank_enabled and n > 1 and cap > 0)
        or _has_batch(reference_images)
        or _has_batch(reference_video)
        or voice_ref is not None
        or start_image is not None
        or (self_anchor_voice and n > 1)
        or bool(full_reference_prompt)
    )


def h3_describe_runtime_bank(continuity, bank):
    """Describe the bank that reaches conditioning, not stored bookkeeping."""
    if continuity in ("first_frame", "flf_chain"):
        return "bypassed"
    return bank.describe()


def h3_report_checkpoint_setup(model, continuity, ref_rows_expected,
                               start_image):
    # KursatAs 2026-08-23: Checkpoint capability must match continuity inputs.
    ckpt = str(getattr(getattr(model, "model", None),
                       "h3_checkpoint_name", "") or "").lower()
    is_fl = "fl2va" in ckpt
    is_ref = "ref2va" in ckpt
    if ckpt:
        if continuity == "first_frame" and is_fl:
            msg = ("fl2va quality path active: continuity=first_frame is "
                   "the intended hand-off mode for this checkpoint. "
                   "Reference-row features are not required for this path.")
            print("[Multishot-Advance] " + msg, flush=True)
            _h3_info(msg, topic="fl2va_quality",
                     tag="MultishotAdvanceSampler", timeout_ms=6000)
        elif continuity == "first_frame" and is_ref:
            msg = ("continuity=first_frame hands the previous last frame "
                   "over as the fl2va task, but a ref2va checkpoint is "
                   "loaded. The hand-off will be weak (soft keyframe "
                   "only). Load an fl2va checkpoint.")
            print("[Multishot-Advance] WARNING: " + msg, flush=True)
            _h3_warning(msg, topic="checkpoint", tag="MultishotAdvanceSampler")
        elif continuity != "first_frame" and is_fl and ref_rows_expected:
            msg = ("fl2va checkpoint loaded: this is the quality/first-"
                   "frame path, but the current workflow also enables "
                   "ref2va-only reference rows (memory bank, reference "
                   "images, start_image identity refs, or voice/video "
                   "refs). Those slots will be ignored by fl2va. Use "
                   "continuity=first_frame for the fl2va path, or load "
                   "ref2va when you want reference-row conditioning.")
            print("[Multishot-Advance] WARNING: " + msg, flush=True)
            _h3_warning(msg, topic="checkpoint", tag="MultishotAdvanceSampler")
        if start_image is not None and is_fl:
            # KursatAs 2026-08-23: start_image is a reference row, which FL2VA
            # cannot consume as a concrete first frame.
            msg = ("start_image on this node is an identity/reference "
                   "image, not a first-frame input. fl2va has no "
                   "reference rows, so this input has no effect on the "
                   "fl2va path and shot 1 will not open on it. To force "
                   "shot 1 to start on a specific picture in this Advance "
                   "pack, use continuity=flf_chain with keyframe_images "
                   "(N+1 stills for N shots). To use start_image as an "
                   "identity reference, load a ref2va checkpoint.")
            print("[Multishot-Advance] NOTE: " + msg, flush=True)
            _h3_info(msg, topic="start_image", tag="MultishotAdvanceSampler")
    return ckpt, is_fl, is_ref


def h3_project_video_prefix(project, project_active, purpose, filename=""):
    import re

    project_id = ""
    if project_active and isinstance(project, dict):
        project_id = str(project.get("name") or project.get("slug") or "")
    project_id = re.sub(r"[^A-Za-z0-9._-]+", "_", project_id).strip(" ._")
    if not project_id:
        project_id = "Multishot_Advance"
    purpose = str(purpose or "").strip().upper()
    if purpose not in {"FIRSTSHOT", "SHOTS", "STREAM"}:
        raise ValueError("unsupported Multishot Advance output purpose: %s"
                         % purpose)
    # KursatAs 2026-08-24: Isolate generated support videos by project while
    # direct workflows retain one stable package-specific namespace.
    prefix = "video/%s_%s" % (project_id[:120], purpose)
    return "%s/%s" % (prefix, filename) if filename else prefix


def h3_make_stream_assembler(low_ram_master, join_fx, color_level,
                             project=None, project_active=False):
    if not bool(low_ram_master):
        return None
    blockers = []
    # KursatAs 2026-08-23: Deferred staging keeps join_blend stream-compatible.
    if str(join_fx) not in ("off", "none", ""):
        blockers.append("join_fx")
    if str(color_level) == "scene":
        blockers.append("color_level=scene")
    if blockers:
        print("[Multishot-Advance] low_ram_master: falling back to the RAM path - "
              "%s read neighbouring shots and are not streamable in v1."
              % "+".join(blockers), flush=True)
        return None
    try:
        import os
        try:
            from .h3_stream_master import ShotStreamAssembler
        except ImportError:
            import importlib.util as _ilu
            _sp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "h3_stream_master.py")
            _spec = _ilu.spec_from_file_location("h3_stream_master", _sp)
            _mod = _ilu.module_from_spec(_spec)
            _spec.loader.exec_module(_mod)
            ShotStreamAssembler = _mod.ShotStreamAssembler
        import folder_paths as _fp
        _relative_output = h3_project_video_prefix(
            project, project_active, "STREAM")
        _output_dir = os.path.join(
            _fp.get_output_directory(), *_relative_output.split("/"))
        _tdir = os.path.join(
            _output_dir, ".staging", "process_%d" % os.getpid())
        stream_assembler = ShotStreamAssembler(
            _tdir, output_dir=_output_dir, fps=24)
        print("[Multishot-Advance] low_ram_master ON: shots stage to %s, peak host "
              "RAM = one shot." % _tdir, flush=True)
        return stream_assembler
    except Exception as e:  # noqa: BLE001
        msg = ("low_ram_master is unavailable (%s); using the normal RAM "
               "assembly path for this run." % e)
        print("[Multishot-Advance] WARNING: " + msg, flush=True)
        _h3_warning(msg, title="H3 low-RAM fallback",
                    tag="MultishotAdvanceSampler:low-ram-fallback")
        return None


def h3_load_upscale_model(upscale_model_name, output_scale, width, height,
                          frames_per_shot, shot_count):
    if upscale_model_name in ("(none)", "", None):
        return None
    # KursatAs 2026-08-23: Validate the upscaler before sampling begins.
    try:
        upscale_model = _load_up_model(upscale_model_name)
    except Exception as e:
        msg = (
            "upscale_model_name=%r could not be loaded: %s. The optional "
            "model upscale is disabled for this run; output_scale will use "
            "Lanczos resizing when requested." % (upscale_model_name, e))
        print("[Multishot-Advance] WARNING: " + msg, flush=True)
        _h3_warning(msg, title="H3 upscale fallback",
                    tag="MultishotAdvanceSampler:upscale-load-fallback")
        return None
    print("[Multishot-Advance] upscale model: %s (loaded and verified)"
          % upscale_model_name, flush=True)
    # KursatAs 2026-08-23: Predict accumulated host RAM before rendering.
    try:
        import psutil as _ps
        ram = _ps.virtual_memory().total / 2**30
    except Exception:
        ram = 0.0
    f = (float(output_scale) if output_scale
         and abs(float(output_scale) - 1.0) > 1e-6
         else _up_model_factor(upscale_model))
    ow, oh = int(round(width * f)), int(round(height * f))
    per = ow * oh * 3 * 2 / 2**30
    tot = per * frames_per_shot * max(1, shot_count)
    print("[Multishot-Advance] upscale will produce %dx%d (%.1fx): %.0f MB per "
          "frame, %.1f GB per shot, %.1f GB for %d shot(s)%s"
          % (ow, oh, f, per * 1024, per * frames_per_shot, tot,
             max(1, shot_count),
             (" against %.1f GB of RAM" % ram) if ram else ""),
          flush=True)
    if ram and tot > ram * 0.8:
        limit = max(
            1.0,
            (ram * 0.7 / (frames_per_shot * max(1, shot_count)
                          * width * height * 3 * 2 / 2**30)) ** 0.5)
        msg = ("that will not fit. Frames are held in system RAM until the "
               "master is joined, so this dies at the join after every shot "
               "has been paid for. Set output_scale to %.2f or lower, or "
               "turn the upscaler off." % limit)
        print("[Multishot-Advance] WARNING: " + msg, flush=True)
        _h3_warning(msg, topic="ram", tag="MultishotAdvanceSampler")
    return upscale_model


def h3_handoff_geometry(handoff_depth, continuity):
    tail_k = 2
    ov = 1 + 4 * tail_k
    # KursatAs 2026-08-23: Lock one full latent block after the five-frame
    # bootstrap, which is treated as trimmed warmup.
    ho_rows = 5 if handoff_depth == "block" else 2
    ho_r0 = 2 if handoff_depth == "block" else 0
    ho_acols = 37 if handoff_depth == "block" else 8
    ov_ho = 22 if handoff_depth == "block" else 5
    ho_guard = 16
    trim = {"cut": 0, "seamless": 1, "first_frame": 1, "flf_chain": 1,
            "seamless_tail": ov, "latent_handoff": ov_ho,
            "context_pin": 22}.get(continuity, 0)
    return {
        "tail_k": tail_k,
        "ov": ov,
        "ho_rows": ho_rows,
        "ho_r0": ho_r0,
        "ho_acols": ho_acols,
        "ov_ho": ov_ho,
        "ho_guard": ho_guard,
        "trim": trim,
    }


def h3_report_chain_setup(chain_gain_control, continuity, n, bank_pinned, cap,
                          is_fl, bank_clip_frames, jb_grid):
    if (chain_gain_control == "flatten_pin"
            and continuity == "context_pin" and n > 1):
        # KursatAs 2026-08-17: flatten_pin is useful for A/B tests, but
        # it touches the raw context_pin latent before sampling and can add to
        # the same VRAM peak we are trying to reduce.
        msg = ("chain_gain_control=flatten_pin is experimental and can raise "
               "VRAM because it high-pass filters the raw context_pin latent "
               "before sampling. Default remains off; switch to flatten or "
               "off if VRAM climbs.")
        print("[Multishot-Advance] WARNING: " + msg, flush=True)
        _h3_warning(msg, topic="experimental", tag="MultishotAdvanceSampler")

    if bank_pinned == 0 and n > 4:
        msg = ("bank_pinned=0 on a %d-shot chain. With no pinned slot the "
               "conditioning is pure recency - each shot hears only the one "
               "before it - and audio COLLAPSES: measured 84-92%% loss of "
               "4-10 kHz energy by shot 8 (five-arm A/B, 2026-08-11). Set "
               "bank_pinned=1, and keep chains short if the voice matters."
               % n)
        print("[Multishot-Advance] WARNING: " + msg, flush=True)
        _h3_warning(msg, topic="continuity", tag="MultishotAdvanceSampler")
    if continuity == "first_frame":
        print("[Multishot-Advance] first_frame mode: memory-bank reference rows are "
              "bypassed; continuity comes from the fl2va previous-frame "
              "handoff.", flush=True)
    elif continuity == "flf_chain":
        # KursatAs 2026-08-28: Keep the operator-facing setup report aligned
        # with the conditioning path; boundary plates, not bank rows, own FLF.
        print("[Multishot-Advance] flf_chain mode: rolling memory-bank "
              "references are bypassed; the N+1 boundary plates provide "
              "clip-to-clip continuity.", flush=True)
    else:
        bank_suffix = (
            "active ref2va reference-row path."
            if not is_fl else
            "configured, but fl2va ignores reference-row bank slots unless "
            "you switch to ref2va."
        )
        print(f"[Multishot-Advance] memory-bank mode: no keyframe, "
              f"{bank_pinned} pinned + {cap - min(bank_pinned, cap)} recent "
              f"slot(s), {jb_grid(bank_clip_frames)}f clips; {bank_suffix}",
              flush=True)

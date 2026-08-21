# -*- coding: utf-8 -*-
"""Sampler-specific shot-cache fingerprint construction."""

try:
    from .h3_cache import _H3_SHOT_CACHE_VERSION, _h3_cache_fingerprint
except Exception:
    from h3_cache import _H3_SHOT_CACHE_VERSION, _h3_cache_fingerprint

try:
    from .h3_prompt_contract import H3_PROMPT_CONTRACT_REVISION
except ImportError:
    from h3_prompt_contract import H3_PROMPT_CONTRACT_REVISION


def h3_build_sampler_cache_base(
        *, width, height, frames_per_shot, seed, steps, seed_per_shot,
        sampler_name, scheduler, sigmas, memory_frames, anchor_frames,
        bank_pinned, chain_gain_control, bank_clip_frames, continuity,
        color_level, join_anchor_noise, join_blend, handoff_release,
        bank_ref_noise, end_anchor, join_fx, audio_lock, handoff_taper,
        handoff_depth, self_anchor_voice, reference_image_size,
        preview_first_shot, save_every_shot, output_scale,
        upscale_model_name, master_normalize, pin_frames, pin_noise,
        pin_renorm, reference_subjects, audio_pin_frames, model, clip,
        video_vae, audio_vae, start_image, keyframe_images, first_frame,
         last_frame, reference_images, guide_audio, voice_ref, reference_video,
         reference_video_audio, reference_video_audio_role="voice_timbre_reference",
        project=None):
    project_mode = (
        isinstance(project, dict)
        and project.get("type") == "MULTISHOT_ADVANCE_PROJECT"
    )
    return {
        "version": _H3_SHOT_CACHE_VERSION,
        "prompt_contract_revision": H3_PROMPT_CONTRACT_REVISION,
        "node": "MultishotAdvanceSampler",
        # KursatAs 2026-08-19: project cache must survive a ComfyUI
        # restart, so volatile runtime object ids are excluded in project
        # mode. Compatibility is still guarded by checkpoint names, settings,
        # prompt-prefix keys, and input tensor fingerprints.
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
        "preview_first_shot": bool(preview_first_shot),
        "save_every_shot": bool(save_every_shot),
        "output_scale": float(output_scale),
        "upscale_model_name": str(upscale_model_name),
        "master_normalize": str(master_normalize),
        "pin_frames": str(pin_frames),
        "pin_noise": float(pin_noise),
        "pin_renorm": bool(pin_renorm),
        "reference_subjects": str(reference_subjects),
        "audio_pin_frames": int(audio_pin_frames),
        "model": {
            "class": type(model).__name__,
            "checkpoint": str(getattr(
                getattr(model, "model", None), "h3_checkpoint_name", "") or ""),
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
            "reference_video": _h3_cache_fingerprint(reference_video),
            "reference_video_audio": _h3_cache_fingerprint(
                reference_video_audio),
            "reference_video_audio_role": str(reference_video_audio_role),
        },
    }

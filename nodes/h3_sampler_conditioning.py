# -*- coding: utf-8 -*-
"""Conditioning payload construction for the H3 Multishot sampler."""

try:
    from .h3_prompt_contract import (
        H3PromptContractError,
        PromptContract,
        ReferenceKind,
        resolve_base_task_mode,
        validate_reference_transport,
    )
    from .h3_sampler_prompt_runtime import (
        h3_compile_effective_prompt,
        h3_validate_builder_intent,
    )
except ImportError:
    from h3_prompt_contract import (
        H3PromptContractError,
        PromptContract,
        ReferenceKind,
        resolve_base_task_mode,
        validate_reference_transport,
    )
    from h3_sampler_prompt_runtime import (
        h3_compile_effective_prompt,
        h3_validate_builder_intent,
    )

try:
    from .h3_notify import h3_warning as _h3_warning
except Exception:
    try:
        from h3_notify import h3_warning as _h3_warning
    except Exception:
        def _h3_warning(*_args, **_kwargs):
            return False


_H3_VISIBLE_PROMPT_WARNINGS = frozenset((
    "invalid_shot_range",
    "overlapping_shot_ranges",
    "shot_range_end_out_of_range",
    "normalized_shot_timeline_syntax",
    "shot_1_timestamp",
    "missing_cut_timestamp",
    "nonincreasing_cut_time",
    "cut_time_out_of_range",
    "undefined_subject_reference",
))


def _h3_encode_keyframes(mmh3, video_vae, keyframes, target_width,
                         target_height, join_anchor_noise, shot_seed):
    """Encode a keyframe list onto a target grid, in place."""
    for keyframe_index, keyframe in enumerate(keyframes):
        z = video_vae.encode(
            mmh3._resize(
                keyframe.pop("image"), target_width, target_height,
                "disabled"))
        if join_anchor_noise > 0:
            # KursatAs 2026-08-23: Seeded noise prevents self-reference from
            # compounding texture while preserving reproducible comparisons.
            import torch
            generator = torch.Generator(device=z.device).manual_seed(
                (shot_seed ^ 0x5EED) + keyframe_index)
            t_add = float(join_anchor_noise)
            z = ((1.0 - t_add) * z
                 + t_add * torch.randn(
                     z.shape, generator=generator, device=z.device,
                     dtype=z.dtype))
        keyframe["latent"] = z
    return keyframes


def h3_build_shot_conditioning(clip, node_helpers, mmh3, video_vae, prompt,
                               si, ref_items, ref_blocks, kf_vision,
                               keyframes, reference_registry,
                               reference_subjects,
                               two_pass_upscale, width, height, frame_count,
                               join_anchor_noise, shot_seed, pass1_width=None,
                               pass1_height=None, speech_active=True,
                               prompt_builder_state=None):
    if len(ref_items) != reference_registry.item_count:
        raise H3PromptContractError(
            "runtime_registry_count_mismatch",
            "Tokenizer reference items and registry bindings must have the same count.",
        )
    contract_keyframes = [
        item for item in keyframes if item.get("reference_role")
    ]
    has_first = any(
        item.get("reference_role") == "concrete_first_frame"
        for item in contract_keyframes
    )
    has_last = any(
        item.get("reference_role") == "concrete_last_frame"
        for item in contract_keyframes
    )
    base_mode = resolve_base_task_mode(has_first, has_last)
    effective = h3_compile_effective_prompt(
        prompt,
        reference_registry,
        base_mode=base_mode,
        duration_seconds=frame_count / 24.0,
        reference_subjects=reference_subjects,
        speech_active=speech_active,
    )
    builder_warnings = h3_validate_builder_intent(
        effective, prompt_builder_state, reference_registry)
    prompt = effective.text
    full_keyframe_count = sum(
        1 for item in contract_keyframes if item.get("reference_label")
    )
    validate_reference_transport(
        effective.contract,
        base_image_count=len(kf_vision),
        full_reference_item_count=len(ref_items),
        full_reference_picture_count=reference_registry.count(
            ReferenceKind.PICTURE),
        keyframe_latent_count=(
            full_keyframe_count
            if effective.contract == PromptContract.FULL_REFERENCE
            else len(kf_vision)
        ),
        task_mode=(
            effective.task_mode
            if effective.contract == PromptContract.BASE else None
        ),
    )
    mode_text = (
        effective.task_mode.value if effective.task_mode is not None
        else " + ".join(reference_registry.task_types())
    )
    # KursatAs 2026-08-22: log only contract metadata and validation warnings;
    # never expose the complete user prompt in the ComfyUI console.
    print(
        "[Multishot-Advance] effective prompt | clip %d | contract=%s | "
        "task=%s | registry=%s"
        % (si + 1, effective.contract.value, mode_text or "none",
           ", ".join(effective.registry_labels) or "none"),
        flush=True,
    )
    for warning in (*effective.warnings, *builder_warnings):
        print(
            "[Multishot-Advance] prompt warning %s: %s"
            % (warning.code, warning.message),
            flush=True,
        )
    visible_warnings = tuple(
        warning for warning in effective.warnings
        if ("runtime_autocorrected" in warning.code
            or warning.code.endswith("_runtime_ignored")
            or warning.code in _H3_VISIBLE_PROMPT_WARNINGS)
    ) + tuple(builder_warnings)
    for warning in visible_warnings:
        _h3_warning(
            "%s\n\nCode: %s" % (warning.message, warning.code),
            topic="prompt_builder",
            tag="MultishotAdvanceSampler:%s" % warning.code,
            timeout_ms=11000,
        )

    if effective.contract == PromptContract.FULL_REFERENCE:
        tokens = clip.tokenize(prompt, minimax_ref_items=ref_items)
    elif kf_vision:
        tokens = clip.tokenize(prompt, images=kf_vision)
    else:
        tokens = clip.tokenize(prompt)

    cond = clip.encode_from_tokens_scheduled(tokens)
    cond_hi = cond if two_pass_upscale else None

    if keyframes:
        # KursatAs 2026-08-23: Encode pins independently on each grid instead
        # of resampling latent values.
        keyframes_hi = (
            [dict(item) for item in keyframes]
            if two_pass_upscale else None)
        cond = node_helpers.conditioning_set_values(cond, {
            "minimax_keyframes": _h3_encode_keyframes(
                mmh3, video_vae, keyframes,
                pass1_width if two_pass_upscale else width,
                pass1_height if two_pass_upscale else height,
                join_anchor_noise, shot_seed),
            "minimax_frame_count": frame_count,
        })
        if keyframes_hi is not None:
            cond_hi = node_helpers.conditioning_set_values(cond_hi, {
                "minimax_keyframes": _h3_encode_keyframes(
                    mmh3, video_vae, keyframes_hi, width, height,
                    join_anchor_noise, shot_seed),
                "minimax_frame_count": frame_count,
            })

    for keyframe in keyframes:
        if not keyframe.get("reference_label"):
            continue
        latent = keyframe.get("latent")
        if latent is None:
            raise H3PromptContractError(
                "missing_full_reference_keyframe_latent",
                f"{keyframe['reference_label']} has no encoded keyframe latent.",
            )
        ref_blocks.append({
            "kind": "image",
            "latent_h": int(latent.shape[-2]),
            "latent_w": int(latent.shape[-1]),
            "latent": latent,
        })

    if ref_blocks:
        cond = node_helpers.conditioning_set_values(
            cond, {"minimax_refs": ref_blocks})
        if cond_hi is not None:
            cond_hi = node_helpers.conditioning_set_values(
                cond_hi, {"minimax_refs": ref_blocks})

    return prompt, cond, cond_hi

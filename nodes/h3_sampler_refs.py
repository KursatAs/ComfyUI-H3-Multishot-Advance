# -*- coding: utf-8 -*-
"""Per-shot reference and keyframe preparation for H3 Multishot."""

try:
    from .h3_audio import _encode_ref_audio_compat
except Exception:
    from h3_audio import _encode_ref_audio_compat

try:
    from .h3_join import _jb_grid
except Exception:
    from h3_join import _jb_grid

try:
    from .h3_prompt_contract import (
        ReferenceKind,
        ReferenceRegistry,
        ReferenceRole,
    )
except ImportError:
    from h3_prompt_contract import (
        ReferenceKind,
        ReferenceRegistry,
        ReferenceRole,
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


def _h3_fail(message, exc_type: type[Exception] = RuntimeError,
             title="Multishot Advance Sampler", tag=None):
    msg = str(message)
    _h3_error(msg, title=title, tag=tag)
    return exc_type(msg)


def _h3_runtime_reference_clips(continuity, explicit_clips, bank):
    """Combine operator clips with only the continuity modes that use bank rows."""
    clips = list(explicit_clips)
    if continuity in ("first_frame", "flf_chain"):
        return clips
    return clips + list(bank.frames())


def h3_build_shot_refs(mmh3, video_vae, audio_vae, si, width, height,
                       anchor_frames, start_image, ref_image_items,
                       ref_image_blocks, voice_anchors, reference_video,
                       reference_video_audio, continuity, bank,
                       speech_active=True, reference_image_role="off",
                       reference_video_role="video_structure_reference",
                       reference_video_audio_role="voice_timbre_reference"):
    ref_items, ref_blocks = [], []
    registry = ReferenceRegistry()
    operator_picture_role = (
        ReferenceRole.STORYBOARD_REFERENCE
        if str(reference_image_role) == "storyboard_reference"
        else ReferenceRole.IDENTITY_SOURCE
    )
    operator_video_role = {
        "appearance_reference": ReferenceRole.APPEARANCE_REFERENCE,
        "video_edit_source": ReferenceRole.VIDEO_EDIT_SOURCE,
        "video_continuation_source": ReferenceRole.VIDEO_CONTINUATION_SOURCE,
    }.get(str(reference_video_role), ReferenceRole.VIDEO_STRUCTURE_REFERENCE)
    operator_audio_role = {
        "voice_timbre_reference": ReferenceRole.VOICE_TIMBRE_REFERENCE,
        "ambience_reference": ReferenceRole.AMBIENCE_REFERENCE,
        "rhythm_reference": ReferenceRole.RHYTHM_REFERENCE,
        "audio_full_copy": ReferenceRole.AUDIO_FULL_COPY,
        "audio_partial_copy": ReferenceRole.AUDIO_PARTIAL_COPY,
    }.get(str(reference_video_audio_role))

    # KursatAs 2026-08-23: Keep operator references first so rolling-bank growth
    # cannot renumber prompt labels.
    for ref_index, (item, block) in enumerate(
            zip(ref_image_items, ref_image_blocks), 1):
        ref_items.append(item)
        ref_blocks.append(block)
        registry.register(
            ReferenceKind.PICTURE,
            operator_picture_role,
            f"reference_image:{ref_index}",
        )
    # KursatAs 2026-08-28: Audio numbering follows connected-input order, while
    # the registry keeps each timbre bound to its semantic Subject. Silent
    # shots still withhold every voice row through the existing speech guard.
    if speech_active:
        for anchor in tuple(voice_anchors or ()):
            ref_items.append({"type": "audio"})
            ref_blocks.append(anchor["block"])
            registry.register(
                ReferenceKind.AUDIO,
                ReferenceRole.VOICE_TIMBRE_REFERENCE,
                str(anchor["source_key"]),
                subject_index=int(anchor["subject_index"]),
            )

    # KursatAs 2026-08-23: Seed identity once, then let the bank carry it.
    if start_image is not None and anchor_frames > 0:
        img = start_image[:1]
        ih, iw = int(img.shape[1]), int(img.shape[2])
        import math as _math
        sc = min(1.0, _math.sqrt((width * height) / max(iw * ih, 1)))
        tw = max(32, round(iw * sc / 32) * 32)
        th = max(32, round(ih * sc / 32) * 32)
        rz = mmh3._resize(img, tw, th, "disabled")
        ref_items.append({"type": "image", "data": rz})
        ref_blocks.append({"kind": "image", "latent_h": th // 16,
                           "latent_w": tw // 16,
                           "latent": video_vae.encode(rz)})
        registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole.IDENTITY_SOURCE,
            "start_image",
        )

    # KursatAs 2026-08-23: Use core-compatible video_audio bank slots; explicit
    # reference video precedes the rolling bank.
    extra_clips = []
    if reference_video is not None and int(reference_video.shape[0]):
        rv_audio = reference_video_audio
        if operator_audio_role is None:
            rv_audio = None
        elif (operator_audio_role == ReferenceRole.VOICE_TIMBRE_REFERENCE
              and not speech_active):
            rv_audio = None
        rv_n = int(reference_video.shape[0])
        if rv_audio is not None and si == 1:
            print("[Multishot-Advance] reference_video: %d frame(s) + audio" % rv_n,
                  flush=True)
        elif (operator_audio_role == ReferenceRole.VOICE_TIMBRE_REFERENCE
              and not speech_active and reference_video_audio is not None
              and si == 1):
            print("[Multishot-Advance] reference_video: %d frame(s), audio withheld "
                  "by speech guard for this silent shot" % rv_n, flush=True)
        if si == 1 and rv_n > 64:
            print("[Multishot-Advance] reference_video is %d frames; it is "
                  "subsampled to 2 fps but that is still a lot of reference "
                  "tokens on EVERY step. Trim the clip before wiring it."
                  % rv_n, flush=True)
        extra_clips.append((reference_video, rv_audio))

    # KursatAs 2026-08-28: FLF boundary plates own both ends of every clip.
    # Feeding the rolling bank as an unbound Ref2VA clip lets an earlier plate
    # leak into later shots, so FLF bypasses bank rows just like first_frame.
    runtime_clips = _h3_runtime_reference_clips(
        continuity, extra_clips, bank)
    for clip_index, (clip_frames, clip_audio) in enumerate(runtime_clips):
        source_prefix = (
            "reference_video" if clip_index < len(extra_clips)
            else f"bank:{clip_index - len(extra_clips) + 1}"
        )
        vh, vw = int(clip_frames.shape[1]), int(clip_frames.shape[2])
        cw, ch = mmh3.adapt_canvas(vw, vh)
        if vw * vh < cw * ch:
            cw = max(32, round(vw / 32) * 32)
            ch = max(32, round(vh / 32) * 32)
        fr = mmh3._resize(clip_frames, cw, ch, "disabled")
        fr = fr[:_jb_grid(fr.shape[0])]
        z = video_vae.encode(fr)
        a_lat, a_t = (None, 0)
        clip_audio_role = (
            operator_audio_role if source_prefix == "reference_video"
            else ReferenceRole.AUDIO_REFERENCE
        )
        audio_enabled = clip_audio is not None and (
            source_prefix == "reference_video" or speech_active)
        if audio_enabled:
            # KursatAs 2026-08-15: route through ref-audio compat.
            a_lat, a_t = _encode_ref_audio_compat(mmh3, audio_vae, clip_audio)
            if a_t:
                ref_items.append({"type": "audio"})
                registry.register(
                    ReferenceKind.AUDIO,
                    clip_audio_role,
                    source_prefix + ":audio",
                )
        idx = list(range(0, fr.shape[0], mmh3.FPS // 2))
        ref_items.append({"type": "video", "data": fr[idx],
                          "timestamps": [i / 2.0 for i in range(len(idx))]})
        registry.register(
            ReferenceKind.VIDEO,
            (operator_video_role if source_prefix == "reference_video"
             else ReferenceRole.VIDEO_STRUCTURE_REFERENCE),
            source_prefix + ":video",
        )
        ref_blocks.append({"kind": "video_audio" if a_t else "video",
                           "latent_t": z.shape[2],
                           "latent_h": ch // 16, "latent_w": cw // 16,
                           "ref_audio_t": a_t, "latent": z,
                           "audio_latent": a_lat})

    return ref_items, ref_blocks, registry


def _load_interior_keyframe_support():
    try:
        from .h3_interior_patch import (_motion_context_status,
                                        ensure_interior_keyframes)
        return _motion_context_status, ensure_interior_keyframes
    except ImportError:
        try:
            from h3_interior_patch import (_motion_context_status,
                                           ensure_interior_keyframes)
            return _motion_context_status, ensure_interior_keyframes
        except ImportError:
            # KursatAs 2026-08-28: Keep loose installs on the same capability
            # path without assuming that ComfyUI was modified in-place.
            import importlib.util as _ilu
            import os as _os
            path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                 "h3_interior_patch.py")
            spec = _ilu.spec_from_file_location("h3_interior_patch", path)
            mod = _ilu.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod._motion_context_status, mod.ensure_interior_keyframes


def _h3_batch_count(value):
    if value is None:
        return 0
    try:
        return int(value.shape[0])
    except Exception:
        return 1


def h3_validate_keyframe_inputs(continuity, total_shots, keyframe_images,
                                first_frame, last_frame):
    """Warn for ignored inputs; reject only an unusable FLF boundary count."""
    if continuity == "flf_chain":
        if first_frame is not None or last_frame is not None:
            msg = (
                "continuity=flf_chain owns every first/last boundary. Disconnect "
                "first_frame/last_frame to silence this warning; the extra "
                "inputs are ignored for this run."
            )
            print("[Multishot-Advance] WARNING: " + msg, flush=True)
            _h3_warning(msg, title="H3 keyframe auto-correction",
                        tag="MultishotAdvanceSampler:flf-extra-anchors")
        expected = int(total_shots) + 1
        actual = _h3_batch_count(keyframe_images)
        if actual != expected:
            raise _h3_fail(
                f"continuity=flf_chain requires exactly N+1 boundary plates: "
                f"{total_shots} shots require {expected}, but received {actual}.",
                ValueError,
                "H3 FLF chain config",
                tag="MultishotAdvanceSampler",
            )
    elif keyframe_images is not None:
        msg = (
            "keyframe_images is connected but continuity is not flf_chain. "
            "The unused keyframe_images input is ignored for this run."
        )
        print("[Multishot-Advance] WARNING: " + msg, flush=True)
        _h3_warning(msg, title="H3 keyframe auto-correction",
                    tag="MultishotAdvanceSampler:unused-keyframe-images")


def _h3_contract_keyframe(frame_index, image, role, source_key):
    return {
        "resolved_frame_index": int(frame_index),
        "image": image,
        "reference_role": role.value,
        "reference_source": str(source_key),
    }


def h3_bind_full_reference_keyframes(ref_items, registry, keyframes):
    """Bind concrete keyframe Pictures to the existing full-reference registry."""
    bound = 0
    for keyframe in keyframes:
        role_value = keyframe.get("reference_role")
        if not role_value or keyframe.get("reference_label"):
            continue
        binding = registry.register(
            ReferenceKind.PICTURE,
            ReferenceRole(role_value),
            keyframe.get("reference_source") or f"keyframe:{bound + 1}",
        )
        keyframe["reference_label"] = binding.label
        ref_items.append({"type": "image", "data": keyframe["image"]})
        bound += 1
    return bound


def h3_build_shot_keyframes(mmh3, si, continuity, keyframe_images,
                            first_frame, last_frame, total_shots, last_tail,
                            width, height, frame_count, frames_per_shot, tail_k,
                            handoff_depth, end_anchor, house_frame, dbg_pins):
    kf_vision = []
    keyframes = []

    if continuity == "flf_chain":
        # KursatAs 2026-08-23: Each FLF shot shares its boundary image with the
        # neighboring shot, eliminating boundary drift.
        a = keyframe_images[si:si + 1]
        kf_a = mmh3._resize(a, width, height, "disabled")
        kf_vision.append(kf_a)
        keyframes.append(_h3_contract_keyframe(
            0,
            kf_a,
            ReferenceRole.CONCRETE_FIRST_FRAME,
            f"flf_boundary:{si}",
        ))
        b = keyframe_images[si + 1:si + 2]
        kf_b = mmh3._resize(b, width, height, "disabled")
        kf_vision.append(kf_b)
        keyframes.append(_h3_contract_keyframe(
            frame_count - 1,
            kf_b,
            ReferenceRole.CONCRETE_LAST_FRAME,
            f"flf_boundary:{si + 1}",
        ))
        print("[Multishot-Advance] FFLF shot %d: pinned between boundary keyframes %d "
              "and %d" % (si + 1, si, si + 1), flush=True)
    else:
        first_source = None
        first_key = None
        if si == 0 and first_frame is not None:
            first_source = first_frame[:1]
            first_key = "first_frame"
        elif last_tail is not None and continuity == "first_frame":
            first_source = last_tail[-1:]
            first_key = f"previous_tail:{si}"
        if first_source is not None:
            kf_img = mmh3._resize(
                first_source, width, height, "disabled")
            kf_vision.append(kf_img)
            keyframes.append(_h3_contract_keyframe(
                0,
                kf_img,
                ReferenceRole.CONCRETE_FIRST_FRAME,
                first_key,
            ))
        if si == int(total_shots) - 1 and last_frame is not None:
            kf_img = mmh3._resize(
                last_frame[-1:], width, height, "disabled")
            kf_vision.append(kf_img)
            keyframes.append(_h3_contract_keyframe(
                frame_count - 1,
                kf_img,
                ReferenceRole.CONCRETE_LAST_FRAME,
                "last_frame",
            ))

    if (continuity != "flf_chain" and last_tail is not None
            and continuity == "seamless"):
        kf_img = mmh3._resize(last_tail[-1:], width, height, "disabled")
        keyframes.append({"resolved_frame_index": 0, "image": kf_img})
    elif (continuity != "flf_chain" and last_tail is not None
          and continuity == "seamless_tail"):
        # KursatAs 2026-08-28: Bracket the previous -9/-5/-1 frames at 0/4/8.
        # A foreign owner may reserve the layout for its own nodes; otherwise
        # we verify the live ComfyUI capability before adding the anchors.
        motion_context_status, ensure_interior_keyframes = (
            _load_interior_keyframe_support())
        mc_status = motion_context_status()
        mc_owner = mc_status["layout"]
        fallback_reason = None
        if mc_owner:
            fallback_reason = (
                "continuity=seamless_tail needs interior keyframe anchors, "
                f"but {mc_owner} owns the active layout and only serves its own "
                "nodes. Falling back to a single previous-tail first-frame "
                "anchor for this shot.")
        if si == 1 and mc_status["registered"] and not mc_owner:
            # KursatAs 2026-08-28: Registration alone does not reserve the
            # layout. The live capability probe remains authoritative.
            msg = ("seamless_tail: Motion-Context node is registered but its "
                   "layout is not active; using the live ComfyUI "
                   "interior-anchor provider.")
            print("[Multishot-Advance] " + msg, flush=True)
            _h3_info(msg, topic="seamless_tail", tag="MultishotAdvanceSampler",
                     timeout_ms=7000)
        if fallback_reason is None:
            ik_ok, ik_msg = ensure_interior_keyframes(verbose=False)
        else:
            ik_ok, ik_msg = False, "interior-anchor layout owned elsewhere"
        if not ik_ok and fallback_reason is None:
            fallback_reason = (
                "continuity=seamless_tail needs interior keyframe anchors "
                f"but the capability check failed: {ik_msg}. Falling back to a "
                "single previous-tail first-frame anchor for this shot.")
        if fallback_reason is not None:
            print("[Multishot-Advance] WARNING: " + fallback_reason, flush=True)
            _h3_warning(
                fallback_reason,
                topic="seamless_tail_unavailable",
                tag="MultishotAdvanceSampler:seamless-tail-fallback",
            )
            kf_img = mmh3._resize(
                last_tail[-1:], width, height, "disabled")
            keyframes.append({"resolved_frame_index": 0, "image": kf_img})
        else:
            for j in range(tail_k + 1):
                pi = -(1 + 4 * (tail_k - j))
                src = last_tail[pi:pi + 1] if pi != -1 else last_tail[-1:]
                kf_img = mmh3._resize(src, width, height, "disabled")
                dbg_pins.append((4 * j, kf_img[0].detach().cpu().clone()))
                keyframes.append({"resolved_frame_index": 4 * j,
                                  "image": kf_img})

    if (last_tail is not None and continuity == "latent_handoff"
            and handoff_depth == "bootstrap"):
        # KursatAs 2026-08-23: Reinforce a shallow bootstrap lock at frame zero.
        kf_img = mmh3._resize(last_tail[-1:], width, height, "disabled")
        keyframes.append({"resolved_frame_index": 0, "image": kf_img})

    if (end_anchor and continuity == "first_frame" and si > 0
            and house_frame is not None):
        # KursatAs 2026-08-23: Avoid a last-frame pin that makes FL2VA invent
        # travel between two anchors.
        if si == 1:
            msg = ("end_anchor ignored in first_frame mode: a last-frame pin "
                   "makes fl2va plan a camera MOVE between the two frames. "
                   "Control drift with prompt wording instead.")
            print("[Multishot-Advance] " + msg, flush=True)
            _h3_info(msg, topic="end_anchor", tag="MultishotAdvanceSampler")
    elif (end_anchor and house_frame is not None and si > 0
          and not any(
              item.get("reference_role") == "concrete_last_frame"
              for item in keyframes)):
        # KursatAs 2026-08-23: Two tail pins provide a stronger return-to-house
        # bracket than a single final-frame anchor.
        kf_img = mmh3._resize(house_frame, width, height, "disabled")
        keyframes.append({"resolved_frame_index": frames_per_shot - 1,
                          "image": kf_img})
        if frames_per_shot > 21:
            keyframes.append({"resolved_frame_index": frames_per_shot - 13,
                              "image": kf_img})

    return kf_vision, keyframes

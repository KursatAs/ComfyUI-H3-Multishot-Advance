# -*- coding: utf-8 -*-
"""Reference preparation helpers for H3 Multishot Advance."""


def _h3_encode_voice_anchor(audio_vae, voice_ref):
    if voice_ref is None:
        return None

    waveform = voice_ref["waveform"]
    if waveform.ndim == 2:
        waveform = waveform.unsqueeze(0)
    waveform = waveform[:1]
    # KursatAs 2026-08-23: Packed reference audio requires stereo channels.
    if waveform.shape[1] == 1:
        waveform = waveform.repeat(1, 2, 1)
    elif waveform.shape[1] > 2:
        waveform = waveform[:, :2]

    sample_rate = int(voice_ref["sample_rate"])
    vae_sample_rate = getattr(audio_vae, "audio_sample_rate", 32000)
    if sample_rate != vae_sample_rate:
        import torchaudio
        waveform = torchaudio.functional.resample(
            waveform, sample_rate, vae_sample_rate)
        sample_rate = vae_sample_rate

    # KursatAs 2026-08-23: Cap reference rows that affect every sampling step.
    limit = 15 * sample_rate
    if waveform.shape[-1] > limit:
        waveform = waveform[..., :limit]

    audio_latent = audio_vae.encode(waveform.movedim(1, -1))
    return ({"kind": "audio", "ref_audio_t": audio_latent.shape[-1],
             "audio_latent": audio_latent},
            waveform.shape[-1] / sample_rate)


def _h3_build_voice_anchors(audio_vae, voice_refs):
    """Encode connected subject voices once and preserve their identity map."""
    anchors = []
    for subject_index, voice_ref in enumerate(tuple(voice_refs), 1):
        encoded = _h3_encode_voice_anchor(audio_vae, voice_ref)
        if encoded is None:
            continue
        block, seconds = encoded
        audio_index = len(anchors) + 1
        source_key = ("voice_ref" if subject_index == 1
                      else f"voice_ref_{subject_index}")
        anchors.append({
            "block": block,
            "subject_index": subject_index,
            "source_key": source_key,
        })
        print("[Multishot-Advance] voice anchor: %.1fs mapped "
              "<Audio %d> -> <Subject %d>; active on speaking shots."
              % (seconds, audio_index, subject_index), flush=True)
    return anchors


def _h3_build_voice_anchor(audio_vae, voice_ref):
    """Compatibility helper for callers that still expect one bare block."""
    encoded = _h3_encode_voice_anchor(audio_vae, voice_ref)
    return encoded[0] if encoded is not None else None


def _h3_build_reference_image_slots(mmh3, video_vae, reference_images,
                                    reference_image_size, width, height):
    items, blocks = [], []
    if reference_images is None:
        return items, blocks

    import math as _math_ri
    for idx in range(reference_images.shape[0]):
        img = reference_images[idx:idx + 1]
        img_h, img_w = img.shape[1], img.shape[2]
        if reference_image_size == "match":
            scale = min(1.0, _math_ri.sqrt((width * height) / (img_w * img_h)))
        else:
            scale = min(1.0, mmh3.REF_IMAGE_SHORT_EDGE / min(img_w, img_h))
        target_w = max(mmh3.CANVAS_MULTIPLE,
                       round(img_w * scale / mmh3.CANVAS_MULTIPLE)
                       * mmh3.CANVAS_MULTIPLE)
        target_h = max(mmh3.CANVAS_MULTIPLE,
                       round(img_h * scale / mmh3.CANVAS_MULTIPLE)
                       * mmh3.CANVAS_MULTIPLE)
        resized = mmh3._resize(img, target_w, target_h, "disabled")
        items.append({"type": "image", "data": resized})
        blocks.append({"kind": "image",
                       "latent_h": target_h // 16,
                       "latent_w": target_w // 16,
                       "latent": video_vae.encode(resized)})

    print(f"[Multishot-Advance] {len(blocks)} reference image(s) ride in every shot "
          f"as <Picture 1..{len(blocks)}>.", flush=True)
    return items, blocks

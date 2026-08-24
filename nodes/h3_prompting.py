# -*- coding: utf-8 -*-
"""Prompt/reference text helpers for H3 Multishot Advance."""

import re


def _parse_ref_groups(spec, n_image):
    """Expand subject group counts and tolerate a changed reference count."""
    if not spec or not str(spec).strip() or n_image <= 0:
        return None
    try:
        counts = [int(x) for x in re.split(r"[,\s]+", str(spec).strip()) if x]
    except ValueError:
        print("[Multishot-Advance] reference_subjects %r is not a comma list of counts - "
              "treating every reference as one subject." % spec, flush=True)
        return None
    counts = [c for c in counts if c > 0]
    if len(counts) < 2:
        return None
    out = []
    for si, c in enumerate(counts, 1):
        out.extend([si] * c)
    if len(out) < n_image:
        out.extend([out[-1]] * (n_image - len(out)))
    return out[:n_image]


def _ref2va_task_types(n_image, n_audio, n_video):
    task_types = []
    if n_image:
        task_types.append("reference generation")
    if n_video:
        task_types.append("video continuation")
    if n_audio:
        task_types.append("audio reference")
    return "[%s]" % " + ".join(task_types or ["reference generation"])


def _ref2va_summary(n_image, n_audio, n_video, n_sub, speaking=True):
    who = ("<Subject 1>" if n_sub <= 1 else
           ", ".join("<Subject %d>" % i for i in range(1, n_sub + 1)))
    parts = [
        _ref2va_task_types(n_image, n_audio, n_video),
        "The target video is one continuous H3 shot of %s." % who,
    ]
    if n_image:
        refs = ", ".join("<Picture %d>" % k for k in range(1, n_image + 1))
        parts.append("%s supplies the referenced appearance of %s." %
                     (refs, who))
    if n_video:
        refs = ", ".join("<Video %d>" % k for k in range(1, n_video + 1))
        parts.append("%s carries the place, framing, light and continuity "
                     "from an earlier moment." % refs)
    if n_audio:
        refs = ", ".join("<Audio %d>" % j for j in range(1, n_audio + 1))
        if speaking:
            parts.append("%s supplies <Subject 1>'s voice timbre and scene "
                         "ambience." % refs)
        else:
            parts.append("%s supplies environmental ambience only." % refs)
    return "summary:\n" + " ".join(parts)


def _compose_ref2va(subject_defs, summary, retention, body):
    clean_body = str(body or "").strip()
    has_description = bool(re.match(
        r"(?is)^\s*(?:detailed_description|integrated_multimodal_description)"
        r"\s*:", clean_body))
    has_music = bool(re.search(
        r"(?im)^\s*non_diegetic_music\s*:", clean_body))
    description = (clean_body if has_description
                   else "detailed_description:\n" + clean_body)
    parts = [subject_defs, summary, retention, description]
    if not has_music:
        parts.append("non_diegetic_music: N/A")
    return "\n\n".join(part for part in parts if str(part or "").strip())


def _subject_defs(n_image, n_audio, n_video, speaker="the person",
                  image_subjects=None, speaking=True, return_parts=False):
    """Build H3 subject definitions and retention text for runtime references."""
    import os as _os
    if _os.environ.get("H3_NO_SUBJECT_DEFS"):
        return ""
    if not (n_image or n_audio or n_video):
        return ""
    subs = list(image_subjects or [])
    n_sub = max(subs) if subs else 1
    # KursatAs 2026-08-19: silent shots must not receive a hidden
    # "Subject is speaking" instruction from auto subject_definitions.
    if speaking:
        subject_1 = "<Subject 1> is %s speaking in this scene." % speaker
    else:
        subject_1 = ("<Subject 1> is %s appearing in this scene without "
                     "speaking." % speaker)
    if n_sub <= 1:
        d = ["subject_definitions:", subject_1]
    else:
        # KursatAs 2026-08-23: Assign the single voice lane only to Subject 1.
        d = ["subject_definitions:", subject_1]
        for s in range(2, n_sub + 1):
            d.append("<Subject %d> is a different individual who also appears "
                     "in this scene." % s)
    # KursatAs 2026-08-23: Keep unconditional identity prose free of optional
    # accessories; cfg-1 has no negative branch to remove named concepts.
    r = ["retention_analysis:",
         "<Subject 1> (appears in [Shot 1]): fully_preserved - <Subject 1> "
         "retains the same face, skin and hair, and "
         "stays in the same room under the same lighting and colour "
         "temperature."]
    for s in range(2, n_sub + 1):
        # KursatAs 2026-08-23: Use affirmative retention on the cfg-1 path.
        r.append("<Subject %d> (appears in [Shot 1]): fully_preserved - "
                 "<Subject %d> retains their own distinct face, skin and hair."
                 % (s, s))
    for k in range(1, n_image + 1):
        s = subs[k - 1] if k <= len(subs) else 1
        d.append("<Picture %d> is a reference photograph of <Subject %d>."
                 % (k, s))
    for k in range(1, n_video + 1):
        d.append("<Video %d> is a clip from an earlier moment of this same "
                 "continuous scene, showing <Subject 1> in the same place "
                 "under the same light." % k)
        r.append("<Video %d>: reference - the target video keeps the "
                 "framing, camera distance, room contents and colour "
                 "temperature of <Video %d>." % (k, k))
    for j in range(1, n_audio + 1):
        # KursatAs 2026-08-19: audio ref text now follows speech guard.
        # Speaking shots describe voice timbre; silent shots describe ambience
        # only, so the prompt text does not reintroduce dialogue.
        if speaking:
            d.append("<Audio %d> is a reference audio track containing "
                     "<Subject 1>'s speaking voice and scene ambience." % j)
            r.append("<Audio %d>: reference - the target audio references "
                     "the voice timbre in <Audio %d> so <Subject 1> speaks "
                     "with the same voice." % (j, j))
        else:
            d.append("<Audio %d> is reference environmental audio, not "
                     "dialogue or voiceover." % j)
            r.append("<Audio %d>: reference - the target audio may preserve "
                     "ambient sound texture, but <Subject 1> remains "
                     "non-speaking." % j)
    if return_parts:
        return ("\n".join(d),
                _ref2va_summary(n_image, n_audio, n_video, n_sub, speaking),
                "\n".join(r))
    return "\n".join(d) + "\n" + "\n".join(r)

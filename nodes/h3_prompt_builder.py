# -*- coding: utf-8 -*-
"""Prompt builder node for H3 Multishot Advance."""

import json as _json
import os as _os
import re as _re
import time as _time
from datetime import datetime as _datetime

try:
    from comfy_execution.graph import ExecutionBlocker as _H3ExecutionBlocker
except Exception:
    _H3ExecutionBlocker = None

try:
    from .h3_prompt_importer import (
        external_prompt_fingerprint as _h3_pb_external_fingerprint,
        import_external_prompt as _h3_pb_import_external_prompt,
    )
except ImportError:
    from h3_prompt_importer import (
        external_prompt_fingerprint as _h3_pb_external_fingerprint,
        import_external_prompt as _h3_pb_import_external_prompt,
    )


def _h3_pb_clean_block(text):
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [line.rstrip() for line in lines]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    out = []
    blank = False
    for line in lines:
        if line.strip():
            out.append(line)
            blank = False
        elif not blank:
            out.append("")
            blank = True
    return "\n".join(out).strip()


def _h3_pb_one_line(text):
    return " ".join(str(text or "").split()).strip()


def _h3_pb_sentence(text):
    text = _h3_pb_one_line(text)
    if text and text[-1] not in ".!?":
        text += "."
    return text


def _h3_pb_int(value, fallback=0):
    try:
        return int(value)
    except Exception:
        return int(fallback)


def _h3_pb_clamp_int(value, lo, hi, fallback=0):
    return max(int(lo), min(int(hi), _h3_pb_int(value, fallback)))


def _h3_pb_project_picker_names():
    try:
        from .h3_project import _h3_project_picker_names
    except Exception:
        try:
            from h3_project import _h3_project_picker_names
        except Exception:
            return ["(manual / new project_name)"]
    return _h3_project_picker_names()


def _h3_pb_project_picker_value(value):
    try:
        from .h3_project import _h3_project_picker_value
    except Exception:
        try:
            from h3_project import _h3_project_picker_value
        except Exception:
            value = str(value or "").strip()
            return "" if value == "(manual / new project_name)" else value
    return _h3_project_picker_value(value)


_H3_PB_PRESET_SCHEMA = "multishot_advance_prompt_preset"
_H3_PB_PRESET_VERSION = "1.1.1"
_H3_PB_PRESET_UNCATEGORIZED = "Uncategorized"
_H3_PB_PRESET_STATE_FIELDS = [
    "subject_name",
    "identity_mode",
    "reference_images",
    "reference_image_groups",
    "reference_image_role",
    "reference_videos",
    "reference_audios",
    "global_placement",
    "style_preset",
    "shot_template",
    "camera_preset",
    "shot_count",
    "speech_policy",
    "subject_description",
    "retention_focus",
    "secondary_subjects",
    "global_prompt",
    "style_prompt",
    "soundscape_prompt",
    "music_prompt",
    "shot_script",
]


def _h3_pb_user_root():
    try:
        import folder_paths
        base = folder_paths.get_user_directory()
    except Exception:
        base = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    return _os.path.abspath(base)


def _h3_pb_preset_root():
    # KursatAs 2026-08-20: prompt presets are global user templates, not
    # project state. Keeping them outside project folders prevents project
    # prompt load/save from accidentally overwriting reusable prompt presets.
    root = _os.path.join(_h3_pb_user_root(),
                         "multishot_advance_prompt_presets")
    _os.makedirs(root, exist_ok=True)
    return root


def _h3_pb_preset_slug(text, fallback):
    value = str(text or "").strip()
    if not value:
        value = fallback
    value = _re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", value)
    value = _re.sub(r"\s+", "_", value).strip(" ._")
    return (value or fallback)[:80]


def _h3_pb_preset_category(category):
    return str(category or "").strip() or _H3_PB_PRESET_UNCATEGORIZED


def _h3_pb_preset_paths(category, name):
    category_name = _h3_pb_preset_category(category)
    preset_name = str(name or "").strip()
    if not preset_name:
        return category_name, "", "", ""
    category_slug = _h3_pb_preset_slug(
        category_name, _H3_PB_PRESET_UNCATEGORIZED)
    preset_slug = _h3_pb_preset_slug(preset_name, "Untitled_Preset")
    root = _h3_pb_preset_root()
    category_dir = _os.path.abspath(_os.path.join(root, category_slug))
    if _os.path.commonpath([root, category_dir]) != root:
        return category_name, "", "", ""
    return (
        category_name,
        preset_name,
        category_dir,
        _os.path.join(category_dir, preset_slug + ".json"),
    )


def _h3_pb_preset_state(state):
    if not isinstance(state, dict):
        return {}
    out = {}
    for key in _H3_PB_PRESET_STATE_FIELDS:
        if key not in state:
            continue
        value = state[key]
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = value
        else:
            out[key] = str(value)
    return out


def _h3_pb_read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = _json.load(handle)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _h3_pb_preset_summary(path, category_fallback):
    data = _h3_pb_read_json(path)
    if not data:
        return None
    state = _h3_pb_preset_state(data.get("builder_state") or {})
    category = str(data.get("category") or category_fallback
                   or _H3_PB_PRESET_UNCATEGORIZED)
    name = str(data.get("name") or _os.path.splitext(_os.path.basename(path))[0])
    preview = _h3_pb_one_line(
        state.get("shot_script")
        or state.get("global_prompt")
        or state.get("subject_description")
        or "")
    category_slug = _h3_pb_preset_slug(category, _H3_PB_PRESET_UNCATEGORIZED)
    preset_slug = _os.path.splitext(_os.path.basename(path))[0]
    return {
        "id": category_slug + "/" + preset_slug,
        "category": category,
        "category_slug": category_slug,
        "name": name,
        "preset_slug": preset_slug,
        "updated_at": data.get("updated_at") or "",
        "updated_ts": float(data.get("updated_ts") or 0),
        "preview": preview[:160],
    }


def _h3_pb_list_presets():
    root = _h3_pb_preset_root()
    presets = []
    categories = set()
    try:
        entries = sorted(_os.listdir(root), key=lambda item: item.casefold())
    except Exception:
        entries = []
    for entry in entries:
        category_dir = _os.path.join(root, entry)
        if not _os.path.isdir(category_dir):
            continue
        try:
            files = sorted(_os.listdir(category_dir),
                           key=lambda item: item.casefold())
        except Exception:
            files = []
        for filename in files:
            if not filename.lower().endswith(".json"):
                continue
            item = _h3_pb_preset_summary(
                _os.path.join(category_dir, filename), entry)
            if item:
                presets.append(item)
                categories.add(item["category"])
    presets.sort(key=lambda item: (
        item.get("category", "").casefold(),
        item.get("name", "").casefold()))
    return presets, sorted(categories, key=lambda item: item.casefold())


_H3_PB_OFF = "Off"

_H3_PB_STYLE_PRESETS = {
    _H3_PB_OFF: "",
    "Cinematic realistic": (
        "Live-action cinematic realism, natural human motion, physically "
        "plausible lighting, grounded colour, subtle film contrast, no "
        "overly stylized rendering."
    ),
    "Documentary handheld": (
        "Documentary handheld realism, available-light look, small natural "
        "camera imperfections, observational framing, believable location "
        "sound and unforced performances."
    ),
    "Anime": (
        "High-quality anime film style, clean character shapes, expressive "
        "faces, controlled linework, cinematic compositing, consistent "
        "costume colours and readable motion."
    ),
    "Product commercial": (
        "Premium product-commercial look, clean composition, precise highlight "
        "control, polished materials, elegant camera movement, crisp details "
        "and advertising-grade finish."
    ),
    "Music video": (
        "Music-video visual language, rhythmic camera changes, expressive "
        "lighting, stylized colour, performance-aware blocking and dynamic "
        "editing energy."
    ),
    "Horror": (
        "Atmospheric horror cinematography, restrained low-key lighting, "
        "unsettling shadows, slow tension-building camera movement and "
        "controlled contrast."
    ),
    "Fashion editorial": (
        "Fashion editorial film style, elegant poses, refined wardrobe focus, "
        "soft but sculpted light, premium lens rendering and composed movement."
    ),
}

_H3_PB_CAMERA_PRESETS = {
    _H3_PB_OFF: "",
    "Static locked shot": (
        "The camera holds a static locked-off composition unless the shot text "
        "explicitly states a movement."
    ),
    "Slow push-in": (
        "The camera slowly pushes in with small amplitude toward the main "
        "subject."
    ),
    "Handheld follow": (
        "The camera follows the subject with gentle handheld movement and "
        "small natural shake."
    ),
    "Tracking shot": (
        "The camera tracks alongside or behind the moving subject with smooth "
        "continuous motion."
    ),
    "Close-up portrait": (
        "The shot uses a close-up portrait framing that prioritizes the "
        "subject's face, expression and eye line."
    ),
    "Wide establishing": (
        "The shot begins with a wide establishing composition that clearly "
        "shows the subject in the surrounding environment."
    ),
    "Drone / aerial": (
        "The camera uses a smooth aerial viewpoint with stable gliding motion "
        "over the scene."
    ),
    "Arc / orbit": (
        "The camera moves in a controlled arc around the subject while keeping "
        "the subject readable in frame."
    ),
}

_H3_PB_SHOT_TEMPLATES = [
    _H3_PB_OFF,
    "Director card",
    "H3 base sections",
    "H3 reference sections",
]

_H3_PB_REFERENCE_IMAGE_ROLES = [
    "off",
    "identity_reference",
    "first_frame_anchor",
    "storyboard_reference",
    "identity + first_frame_anchor",
]


def _h3_pb_choice(value, options, default):
    value = str(value or "").strip()
    if value in options:
        return value
    lowered = value.lower()
    for item in options:
        if lowered == item.lower():
            return item
    return default


def _h3_pb_preset_text(presets, value):
    value = _h3_pb_choice(value, list(presets.keys()), _H3_PB_OFF)
    return presets.get(value, "")


def _h3_pb_join_blocks(*blocks):
    cleaned = [_h3_pb_clean_block(block) for block in blocks]
    return "\n\n".join(block for block in cleaned if block).strip()


def _h3_pb_parse_shots(script):
    try:
        from .h3_multishot_sampler import _parse_script
    except Exception:
        try:
            from h3_multishot_sampler import _parse_script
        except Exception:
            _parse_script = None

    if _parse_script is not None:
        return [str(x) for x in _parse_script(script)]

    text = str(script or "").strip()
    if not text:
        return [""]
    if text.startswith("{") or text.startswith("["):
        data = _json.loads(text)
        if isinstance(data, dict):
            return [str(x) for x in data.get("prompts", [])] or [text]
        if isinstance(data, list):
            return [str(x) for x in data] or [text]
    return [
        b.strip().replace('\\"', '"')
        for b in _re.split(r"(?m)^---\s*$", text)
        if b.strip()
    ] or [text]


def _h3_pb_prepare_shots(script, shot_count=0):
    shots = [_h3_pb_clean_block(s) for s in _h3_pb_parse_shots(script)]
    n = max(0, _h3_pb_int(shot_count, 0))
    if n <= 0:
        return shots
    if len(shots) > n:
        return shots[:n]
    while len(shots) < n:
        shots.append(shots[-1] if shots else "")
    return shots


def _h3_pb_script_from_shots(shots):
    return "\n\n---\n\n".join(_h3_pb_clean_block(shot) for shot in shots)


def _h3_pb_secondary_subjects(text):
    subjects = []
    for line in str(text or "").replace("\r", "\n").split("\n"):
        line = _h3_pb_sentence(line)
        if line:
            subjects.append(line)
    return subjects[:7]


def _h3_pb_image_subjects(spec, n_image):
    text = str(spec or "").strip()
    if not text or n_image <= 0:
        return None
    try:
        counts = [int(x) for x in _re.split(r"[,\s]+", text) if x]
    except ValueError:
        return None
    counts = [c for c in counts if c > 0]
    if len(counts) < 2:
        return None
    out = []
    for subject_index, count in enumerate(counts, 1):
        out.extend([subject_index] * count)
    if len(out) < n_image:
        out.extend([out[-1]] * (n_image - len(out)))
    return out[:n_image]


def _h3_pb_reference_subjects_out(groups):
    if not groups:
        return ""
    counts = []
    last = groups[0]
    count = 0
    for item in groups:
        if item == last:
            count += 1
        else:
            counts.append(count)
            last = item
            count = 1
    counts.append(count)
    return ",".join(str(x) for x in counts)


def _h3_pb_reference_line(kind, index, subject_index, audio_policy):
    subject = "<Subject %d>" % int(subject_index)
    if kind == "picture":
        return "<Picture %d> is a reference image of %s." % (index, subject)
    if kind == "video":
        return (
            "<Video %d> is a reference video of %s from this same visual "
            "world, used for scene continuity, framing, camera distance, "
            "room contents and colour temperature."
        ) % (index, subject)
    if audio_policy == "force_silent":
        return (
            "<Audio %d> is reference environmental audio only, not dialogue "
            "or voiceover."
        ) % index
    if audio_policy == "allow_dialogue":
        return (
            "<Audio %d> is a voice-timbre and ambience reference for "
            "<Subject 1>."
        ) % index
    return (
        "<Audio %d> is a reference audio track for <Subject 1> and scene "
        "ambience; use voice timbre only when the shot asks for foreground "
        "speech."
    ) % index


def _h3_pb_retention_line(kind, index, subject_index, audio_policy):
    if kind == "picture":
        return (
            "<Picture %d>: reference - preserve <Subject %d>'s face, skin, "
            "hair, body proportions, wardrobe identity and distinctive visual "
            "features as that subject's own distinct identity."
        ) % (index, subject_index)
    if kind == "video":
        return (
            "<Video %d>: reference - preserve scene continuity, framing, "
            "camera distance, room contents, lighting and colour temperature "
            "as reference, while allowing the new shot action to happen."
        ) % index
    if audio_policy == "force_silent":
        return (
            "<Audio %d>: reference - preserve only ambient sound texture; "
            "<Subject 1> remains non-speaking."
        ) % index
    if audio_policy == "allow_dialogue":
        return (
            "<Audio %d>: reference - preserve <Subject 1>'s voice timbre when "
            "the shot contains dialogue or narration."
        ) % index
    return (
        "<Audio %d>: reference - preserve ambience, and preserve voice timbre "
        "only on shots with explicit foreground speech."
    ) % index


def _h3_pb_ref2va_task_types(reference_images, reference_videos,
                             reference_audios):
    task_types = []
    if reference_images:
        task_types.append("reference generation")
    if reference_videos:
        task_types.append("video continuation")
    if reference_audios:
        task_types.append("audio reference")
    return "[%s]" % " + ".join(task_types or ["reference generation"])


def _h3_pb_ref2va_summary_lines(reference_images, reference_videos,
                                reference_audios, subject_count,
                                speech_policy):
    if not (reference_images or reference_videos or reference_audios):
        return []
    who = ("<Subject 1>" if subject_count <= 1 else
           ", ".join("<Subject %d>" % i
                     for i in range(1, subject_count + 1)))
    summary = [
        _h3_pb_ref2va_task_types(reference_images, reference_videos,
                                 reference_audios),
        "The target video is one continuous H3 shot of %s." % who,
    ]
    if reference_images:
        refs = ", ".join(
            "<Picture %d>" % i for i in range(1, reference_images + 1))
        summary.append("%s supplies the referenced appearance of %s." %
                       (refs, who))
    if reference_videos:
        refs = ", ".join(
            "<Video %d>" % i for i in range(1, reference_videos + 1))
        summary.append("%s carries scene continuity, framing, camera "
                       "distance, room contents and colour temperature." %
                       refs)
    if reference_audios:
        refs = ", ".join(
            "<Audio %d>" % i for i in range(1, reference_audios + 1))
        if speech_policy == "force_silent":
            summary.append("%s supplies environmental ambience only." % refs)
        else:
            summary.append("%s supplies voice timbre only when the shot asks "
                           "for foreground speech, plus scene ambience." %
                           refs)
    return ["summary:", " ".join(summary)]


def _h3_pb_identity_block(subject_name, subject_description, secondary_subjects,
                          retention_focus, reference_images, reference_videos,
                          reference_audios, reference_image_groups,
                          speech_policy):
    name = _h3_pb_one_line(subject_name) or "the main subject"
    desc = _h3_pb_sentence(subject_description)
    if desc:
        first_line = "<Subject 1> is %s, %s" % (name, desc[0].lower() + desc[1:])
    else:
        first_line = "<Subject 1> is %s." % name

    secondary = _h3_pb_secondary_subjects(secondary_subjects)
    image_groups = _h3_pb_image_subjects(reference_image_groups, reference_images)
    needed_subjects = max(image_groups or [1])
    while len(secondary) + 1 < needed_subjects:
        secondary.append("a different individual who also appears in the references.")

    subject_lines = ["subject_definitions:", first_line]
    for idx, line in enumerate(secondary, 2):
        subject_lines.append("<Subject %d> is %s" % (
            idx, line[0].lower() + line[1:]))

    for idx in range(1, reference_images + 1):
        subject_idx = image_groups[idx - 1] if image_groups else 1
        subject_lines.append(
            _h3_pb_reference_line("picture", idx, subject_idx, speech_policy))
    for idx in range(1, reference_videos + 1):
        subject_lines.append(_h3_pb_reference_line("video", idx, 1, speech_policy))
    for idx in range(1, reference_audios + 1):
        subject_lines.append(_h3_pb_reference_line("audio", idx, 1, speech_policy))

    focus = _h3_pb_sentence(retention_focus) or (
        "the same face, skin, hair, body proportions, wardrobe identity, "
        "room continuity, lighting and colour temperature."
    )
    retention_lines = [
        "retention_analysis:",
        "<Subject 1> (appears in [Shot 1]): fully_preserved - <Subject 1> "
        "retains " + focus[0].lower() + focus[1:],
    ]
    for idx in range(2, 2 + len(secondary)):
        # KursatAs 2026-08-21: use affirmative retention wording on H3's cfg-1.
        # KursatAs 2026-08-21: negated blend language still enters conditioning.
        retention_lines.append(
            "<Subject %d> (appears when named in a shot): fully_preserved - "
            "<Subject %d> remains visually distinct with their own face, skin, "
            "hair and wardrobe identity." % (idx, idx))
    for idx in range(1, reference_images + 1):
        subject_idx = image_groups[idx - 1] if image_groups else 1
        retention_lines.append(
            _h3_pb_retention_line("picture", idx, subject_idx, speech_policy))
    for idx in range(1, reference_videos + 1):
        retention_lines.append(_h3_pb_retention_line(
            "video", idx, 1, speech_policy))
    for idx in range(1, reference_audios + 1):
        retention_lines.append(_h3_pb_retention_line(
            "audio", idx, 1, speech_policy))

    summary_lines = _h3_pb_ref2va_summary_lines(
        reference_images, reference_videos, reference_audios,
        len(secondary) + 1, speech_policy)

    return "\n".join(subject_lines + summary_lines + retention_lines), image_groups


def _h3_pb_global_block(identity_mode, subject_name, subject_description,
                        secondary_subjects, retention_focus, global_prompt,
                        style_prompt, reference_images, reference_videos,
                        reference_audios, reference_image_groups,
                        speech_policy, style_preset=_H3_PB_OFF,
                        reference_image_role="off"):
    prompt_blocks = []
    body_blocks = []
    image_groups = None
    if identity_mode == "subject_definitions + retention_analysis":
        block, image_groups = _h3_pb_identity_block(
            subject_name, subject_description, secondary_subjects,
            retention_focus, reference_images, reference_videos,
            reference_audios, reference_image_groups, speech_policy)
        prompt_blocks.append(block)
    elif identity_mode == "plain global prompt":
        subject = _h3_pb_clean_block(subject_description)
        if subject:
            body_blocks.append(subject)

    global_prompt = _h3_pb_clean_block(global_prompt)
    if global_prompt:
        body_blocks.append(global_prompt)

    role_global = _h3_pb_reference_role_global(
        reference_image_role, reference_images)
    if role_global:
        body_blocks.append(role_global)

    style_prompt = _h3_pb_join_blocks(
        style_prompt, _h3_pb_preset_text(_H3_PB_STYLE_PRESETS, style_preset))
    if style_prompt:
        body_blocks.append(style_prompt)

    return (
        "\n\n".join(prompt_blocks).strip(),
        "\n\n".join(body_blocks).strip(),
        image_groups,
    )


def _h3_pb_soundscape(soundscape_prompt, speech_policy):
    soundscape = _h3_pb_clean_block(soundscape_prompt)
    if soundscape:
        return soundscape
    if speech_policy == "force_silent":
        return (
            "Ambient sound and visible physical action sounds only. No speech, "
            "no voiceover and no lip-synced words."
        )
    return (
        "Natural ambience and visible physical action sounds match the scene. "
        "Foreground dialogue appears only when explicitly written in the shot."
    )


def _h3_pb_music(music_prompt):
    return _h3_pb_clean_block(music_prompt) or "N/A"


def _h3_pb_picture_range(reference_images):
    reference_images = max(0, int(reference_images or 0))
    if reference_images <= 0:
        return ""
    if reference_images == 1:
        return "<Picture 1>"
    return "<Picture 1> through <Picture %d>" % reference_images


def _h3_pb_reference_role_global(reference_image_role, reference_images):
    role = _h3_pb_choice(
        reference_image_role, _H3_PB_REFERENCE_IMAGE_ROLES, "off")
    pics = _h3_pb_picture_range(reference_images)
    if role == "off" or not pics:
        return ""
    if role == "identity_reference":
        return (
            "%s is used as identity reference material. Preserve the referenced "
            "subject identity, face, body proportions, wardrobe identity and "
            "distinctive visual traits, but do not lock the shot to the exact "
            "first-frame composition unless a shot explicitly asks for it."
        ) % pics
    if role == "storyboard_reference":
        return (
            "%s is used as storyboard and composition reference material. Use "
            "the reference for framing, pose language, scene layout, visual "
            "mood and lighting direction while the shot_script controls the "
            "new action."
        ) % pics
    if role == "identity + first_frame_anchor":
        return (
            "%s is used as identity reference material, and <Picture 1> is "
            "also used as the first-frame visual anchor for Shot 1."
        ) % pics
    return ""


def _h3_pb_first_frame_anchor(reference_image_role, reference_images, shot_index):
    role = _h3_pb_choice(
        reference_image_role, _H3_PB_REFERENCE_IMAGE_ROLES, "off")
    if reference_images <= 0 or shot_index != 1:
        return ""
    if role not in ("first_frame_anchor", "identity + first_frame_anchor"):
        return ""
    return (
        "For the target video, at 0.00 seconds into the target video, "
        "<Picture 1> (from [Shot 1]) is fully referenced."
    )


def _h3_pb_description_field(shot_template, identity_mode):
    if identity_mode == "subject_definitions + retention_analysis":
        return "detailed_description"
    if shot_template == "H3 reference sections":
        return "detailed_description"
    return "integrated_multimodal_description"


def _h3_pb_render_shot_body(shot, shot_index, shot_template, camera_preset,
                            soundscape_prompt, music_prompt, speech_policy,
                            identity_mode="off", description_preamble="",
                            force_sections=False):
    shot = _h3_pb_clean_block(shot)
    camera = _h3_pb_sentence(
        _h3_pb_preset_text(_H3_PB_CAMERA_PRESETS, camera_preset))
    shot_template = _h3_pb_choice(
        shot_template, _H3_PB_SHOT_TEMPLATES, _H3_PB_OFF)

    if shot_template == _H3_PB_OFF and not force_sections:
        return _h3_pb_join_blocks(camera, shot)

    soundscape = _h3_pb_soundscape(soundscape_prompt, speech_policy)
    music = _h3_pb_music(music_prompt)
    description_field = _h3_pb_description_field(shot_template, identity_mode)
    shot_line = "[Shot %d] %s" % (shot_index, shot)
    if camera:
        shot_line = "[Shot %d] %s %s" % (shot_index, camera, shot)

    if shot_template == "Director card":
        card_parts = []
        if camera:
            card_parts.append("Camera: " + camera)
        card_parts.append("Action: " + (shot or "N/A"))
        shot_line = "[Shot %d] %s" % (shot_index, " ".join(card_parts))

    description = _h3_pb_join_blocks(description_preamble, shot_line) or "N/A"

    return "\n\n".join([
        description_field + ":\n" + description,
        "overall_soundscape:\n" + soundscape,
        "non_diegetic_music:\n" + music,
    ]).strip()


def _h3_pb_shot_text(shot, prompt_prefix, body_preamble, global_placement,
                     shot_index, identity_mode,
                     speech_policy, shot_template=_H3_PB_OFF,
                     camera_preset=_H3_PB_OFF, soundscape_prompt="",
                     music_prompt="", reference_image_role="off",
                     reference_images=0):
    parts = []
    global_applies = global_placement == "every_shot" or shot_index == 1
    if prompt_prefix and global_applies:
        parts.append(prompt_prefix)
    anchor = _h3_pb_first_frame_anchor(
        reference_image_role, reference_images, shot_index)
    if anchor:
        parts.append(anchor)
    description_preamble = body_preamble if global_applies else ""
    force_sections = bool(
        parts or description_preamble or speech_policy == "force_silent")
    parts.append(_h3_pb_render_shot_body(
        shot, shot_index, shot_template, camera_preset, soundscape_prompt,
        music_prompt, speech_policy, identity_mode, description_preamble,
        force_sections))
    return "\n\n".join(part for part in parts if part.strip()).strip()


_H3_PB_CAMERA_RE = _re.compile(
    r"\b(camera|shot|close[- ]?up|wide|medium|tracking|handheld|push(?:es)? "
    r"in|pull(?:s)? out|pan(?:s)?|tilt(?:s)?|zoom|dolly|truck|arc|orbit|pov|"
    r"aerial|drone|static)\b",
    _re.IGNORECASE,
)
_H3_PB_AUDIO_RE = _re.compile(
    r"\b(sound|audio|ambience|ambient|music|voice|dialogue|dialog|speaks?|"
    r"says|whispers?|sfx|footsteps?|rain|wind|noise)\b",
    _re.IGNORECASE,
)


def _h3_pb_lint(raw_shots, effective, requested, subject_description,
                shot_script, identity_mode, global_placement, style_preset,
                camera_preset, shot_template, soundscape_prompt, music_prompt,
                reference_images, reference_videos, reference_audios,
                reference_image_groups, image_groups,
                reference_image_role="off"):
    warnings = []
    suggestions = []

    if not _h3_pb_clean_block(shot_script):
        warnings.append("shot_script is empty")

    if identity_mode in (
            "subject_definitions + retention_analysis", "plain global prompt"
    ) and not _h3_pb_clean_block(subject_description):
        warnings.append(
            "subject_description is empty while identity/global identity mode "
            "is active")

    if (identity_mode == "subject_definitions + retention_analysis"
            and "subject_definitions:" in str(shot_script or "")):
        warnings.append(
            "shot_script already contains subject_definitions; builder may "
            "duplicate identity blocks")

    if requested and len(raw_shots) != requested:
        if len(raw_shots) < requested:
            suggestions.append(
                "shot_count is higher than parsed shots; the last shot will be "
                "repeated")
        else:
            warnings.append(
                "shot_count is lower than parsed shots; extra shots will be "
                "truncated")

    for idx, shot in enumerate(raw_shots, 1):
        clean = _h3_pb_clean_block(shot)
        if not clean:
            warnings.append("Shot %d is empty" % idx)
        elif len(clean) < 24:
            suggestions.append(
                "Shot %d is very short; add subject, action, scene and camera "
                "intent for better control" % idx)
        elif len(clean) > 2500:
            suggestions.append(
                "Shot %d is very long; consider splitting it into multiple "
                "shots" % idx)
        if camera_preset == _H3_PB_OFF and not _H3_PB_CAMERA_RE.search(clean):
            suggestions.append(
                "Shot %d has no obvious camera instruction and camera_preset "
                "is Off" % idx)
        if (shot_template in ("H3 base sections", "H3 reference sections")
                and not soundscape_prompt and not _H3_PB_AUDIO_RE.search(clean)):
            suggestions.append(
                "Shot %d has no obvious sound/audio instruction; template will "
                "use the default soundscape" % idx)

    for idx, shot in enumerate(effective, 1):
        if len(shot) > 7000:
            warnings.append(
                "Compiled Shot %d is %d characters; MiniMax H3 docs list a "
                "7000-character prompt limit" % (idx, len(shot)))

    if (identity_mode == "subject_definitions + retention_analysis"
            and global_placement == "first_shot_only" and len(effective) > 1):
        suggestions.append(
            "global_placement=first_shot_only keeps later prompts shorter but "
            "can reduce identity retention in separate clip renders")

    if reference_image_groups and not image_groups:
        warnings.append(
            "reference_image_groups ignored; use positive comma counts such as "
            "3,3")

    if reference_image_role != "off" and reference_images <= 0:
        warnings.append(
            "reference_image_role is active but reference_images is 0")

    if (reference_images or reference_videos or reference_audios) and identity_mode == "off":
        suggestions.append(
            "references are counted but identity_mode is off; shot text should "
            "manually name the references if you want H3 to use them")

    if shot_template == _H3_PB_OFF:
        suggestions.append(
            "shot_template is Off; builder preserves manual shot wording unless "
            "global, identity, silent or anchor guidance requires official H3 "
            "description sections")

    return warnings, suggestions


def _h3_pb_markdown_fence(text):
    text = str(text or "")
    ticks = "```"
    while ticks in text:
        ticks += "`"
    return ticks + "text\n" + text + "\n" + ticks


def _h3_pb_compiled_preview(effective, warnings, suggestions):
    effective = list(effective or [])
    lines = [
        "# H3 Compiled Prompt Preview",
        "",
        "| Field | Value |",
        "| --- | --- |",
        "| shots | `%d` |" % len(effective),
        "| warnings | `%d` |" % len(warnings or []),
        "| suggestions | `%d` |" % len(suggestions or []),
    ]

    if warnings:
        lines.extend(["", "## Warnings"])
        lines.extend("- " + item for item in warnings)
    if suggestions:
        lines.extend(["", "## Suggestions"])
        lines.extend("- " + item for item in suggestions[:20])
        if len(suggestions) > 20:
            lines.append("- ... %d more suggestion(s)" % (
                len(suggestions) - 20))

    for idx, shot in enumerate(effective, 1):
        lines.extend([
            "",
            "## Shot %02d" % idx,
            "",
            "**Characters:** `%d`" % len(shot),
            "",
            _h3_pb_markdown_fence(shot),
        ])

    return "\n".join(lines).strip()


class MultishotAdvancePromptBuilder:
    """Build a project-ready H3 multishot script from reusable prompt blocks."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "project_name": ("STRING", {
                "default": "My_MultiShot_Advance_Project",
                "tooltip": "Project name used by the load button and usually "
                           "wired to Multishot Advance "
                           "Project.project_name_override."
            }),
            "project_picker": (_h3_pb_project_picker_names(), {
                "default": "(manual / new project_name)",
                "tooltip": "Existing Multishot Advance projects. Select one "
                           "to set project_name without typing, then use Load "
                           "project prompts to refill this builder from "
                           "project.json."
            }),
            "subject_name": ("STRING", {
                "default": "the woman in Picture 1",
                "tooltip": "Short human-readable name/role for <Subject 1>. "
                           "Keep this short; put the detailed identity text "
                           "in subject_description."
            }),
            "identity_mode": ([
                "subject_definitions + retention_analysis",
                "plain global prompt",
                "off",
            ], {
                "default": "subject_definitions + retention_analysis",
                "tooltip": "Structured mode writes MiniMax-H3 subject and "
                           "retention blocks. Plain mode only prepends the "
                           "description as text."
            }),
            "reference_images": ("INT", {
                "default": 1, "min": 0, "max": 16, "step": 1,
                "tooltip": "How many <Picture N> references the prompt should "
                           "name. Match the images wired to the sampler."
            }),
            "reference_image_groups": ("STRING", {
                "default": "",
                "tooltip": "Optional multi-person picture grouping, same "
                           "format as sampler reference_subjects. Example: "
                           "'3,3' means pictures 1-3 are <Subject 1>, "
                           "4-6 are <Subject 2>."
            }),
            "reference_image_role": (_H3_PB_REFERENCE_IMAGE_ROLES, {
                "default": "off",
                "tooltip": "Optional interpretation for <Picture 1>. off adds "
                           "no extra role text. first_frame_anchor adds "
                           "official 0.00-second alignment wording for Shot 1. "
                           "The Sampler continuity mode still controls actual "
                           "keyframe conditioning."
            }),
            "reference_videos": ("INT", {
                "default": 0, "min": 0, "max": 4, "step": 1,
                "tooltip": "How many <Video N> references the prompt should "
                           "name."
            }),
            "reference_audios": ("INT", {
                "default": 0, "min": 0, "max": 4, "step": 1,
                "tooltip": "How many <Audio N> references the prompt should "
                           "name."
            }),
            "global_placement": (["every_shot", "first_shot_only"], {
                "default": "every_shot",
                "tooltip": "every_shot is best for separate H3 clips. "
                           "first_shot_only keeps later prompts shorter but "
                           "identity may drift."
            }),
            "style_preset": (list(_H3_PB_STYLE_PRESETS.keys()), {
                "default": _H3_PB_OFF,
                "tooltip": "Optional style preset bank. Off means the builder "
                           "adds no preset text and you stay fully manual."
            }),
            "shot_template": (_H3_PB_SHOT_TEMPLATES, {
                "default": _H3_PB_OFF,
                "tooltip": "Optional shot formatting. Off preserves pure manual "
                           "shot text only when no builder global/identity/"
                           "silent/anchor guidance is active; otherwise H3 "
                           "official description sections are used."
            }),
            "camera_preset": (list(_H3_PB_CAMERA_PRESETS.keys()), {
                "default": _H3_PB_OFF,
                "tooltip": "Optional camera preset applied to each effective "
                           "shot. Off means camera wording is left entirely "
                           "to shot_script."
            }),
            "shot_count": ("INT", {
                "default": 0, "min": 0, "max": 100, "step": 1,
                "tooltip": "0 = use parsed shot count. If higher, repeat the "
                           "last shot exactly like the Project/Sampler nodes."
            }),
            "speech_policy": (["auto", "force_silent", "allow_dialogue"], {
                "default": "auto",
                "tooltip": "auto lets shot text decide speech. force_silent "
                           "adds no-dialogue guards. allow_dialogue lets audio "
                           "refs be described as voice-timbre refs."
            }),
            "subject_description": ("STRING", {
                "multiline": True,
                "default": "defined by her exact facial identity, facial "
                           "structure, facial features, eyes, nose, mouth, "
                           "jawline, skin appearance, hair, hairstyle, and "
                           "overall visual identity. Her face and identity "
                           "must remain unmistakably identical to <Picture 1> "
                           "throughout the entire video.",
                "tooltip": "Identity description derived from the reference "
                           "image/video: face, hair, skin, wardrobe, posture, "
                           "age range, distinctive details. Do not write "
                           "'<Subject 1> is' here; the builder adds it."
            }),
            "retention_focus": ("STRING", {
                "multiline": True,
                "default": "her exact identity, face, hair, hairstyle, "
                           "physical proportions, wardrobe identity, lighting "
                           "continuity and overall visual consistency",
                "tooltip": "What the retention_analysis block tells H3 to "
                           "preserve across clips. Do not write "
                           "'retention_analysis:' here; the builder adds it."
            }),
            "secondary_subjects": ("STRING", {
                "multiline": True,
                "default": "",
                "tooltip": "Optional: one extra subject description per line. "
                           "They become <Subject 2>, <Subject 3>, ..."
            }),
            "global_prompt": ("STRING", {
                "multiline": True,
                "default": "",
                "tooltip": "World, location, character rules or continuity "
                           "notes shared by all shots."
            }),
            "style_prompt": ("STRING", {
                "multiline": True,
                "default": "",
                "tooltip": "Cinematography, lens, lighting, colour and motion "
                           "style shared by all shots."
            }),
            "soundscape_prompt": ("STRING", {
                "multiline": True,
                "default": "",
                "tooltip": "Optional overall_soundscape text used by H3 shot "
                           "templates. Empty uses a conservative automatic "
                           "soundscape."
            }),
            "music_prompt": ("STRING", {
                "multiline": True,
                "default": "",
                "tooltip": "Optional non_diegetic_music text used by H3 shot "
                           "templates. Empty becomes N/A."
            }),
            "shot_script": ("STRING", {
                "multiline": True,
                "default": "",
                "tooltip": "Only the per-shot action/story beats. Separate "
                           "shots with --- lines or pass JSON prompts."
            }),
            "external_prompt_import_hash": ("STRING", {
                "default": "",
                "tooltip": "Internal one-shot import marker. The frontend "
                           "keeps this hidden."
            }),
        }, "optional": {
            "external_prompt_input": ("STRING", {
                "forceInput": True,
                "tooltip": "Optional STRING socket for incomplete/experimental "
                           "external prompt import. A new connected prompt is "
                           "imported into editable Prompt Builder fields on "
                           "the first Run; downstream execution is blocked "
                           "until the user runs the workflow again."
            }),
        }}

    RETURN_TYPES = ("STRING", "INT",
                    "MULTISHOT_ADVANCE_PROMPT_BUILDER_STATE", "STRING",
                    "STRING", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("script_out", "shot_count_out", "prompt_builder_state",
                    "project_name_out", "global_prompt_out",
                    "reference_subjects_out", "report", "compiled_preview")
    FUNCTION = "build"
    CATEGORY = "conditioning/minimax"

    @classmethod
    def VALIDATE_INPUTS(cls, project_picker):
        return True

    @classmethod
    def IS_CHANGED(cls, external_prompt_input=None,
                   external_prompt_import_hash="", **kwargs):
        fingerprint = _h3_pb_external_fingerprint(external_prompt_input)
        if fingerprint and fingerprint != str(
                external_prompt_import_hash or ""):
            return float("nan")
        return fingerprint or "no_external_prompt"

    def build(self, project_name, subject_name, subject_description, shot_script,
              global_prompt="", style_prompt="", style_preset=_H3_PB_OFF,
              camera_preset=_H3_PB_OFF, shot_template=_H3_PB_OFF,
              soundscape_prompt="", music_prompt="", retention_focus="",
              secondary_subjects="", shot_count=0, reference_images=1,
              reference_videos=0, reference_audios=0,
              reference_image_groups="", identity_mode=(
                  "subject_definitions + retention_analysis"),
              global_placement="every_shot", speech_policy="auto",
              project_picker="(manual / new project_name)",
              reference_image_role="off", external_prompt_import_hash="",
              external_prompt_input=None):
        external_text = _h3_pb_clean_block(external_prompt_input)
        external_fingerprint = _h3_pb_external_fingerprint(external_text)
        if (external_text and external_fingerprint
                and external_fingerprint != str(
                    external_prompt_import_hash or "")):
            # KursatAs 2026-08-21: only a genuinely connected, non-empty
            # external STRING can enter this branch. The first Run fills the
            # visible fields and blocks every downstream output. The frontend
            # stores the fingerprint; the user's second Run then follows the
            # unchanged normal build/render path below.
            if _H3ExecutionBlocker is None:
                raise RuntimeError(
                    "Multishot Advance external prompt import requires a "
                    "ComfyUI build with ExecutionBlocker support.")
            imported_state = _h3_pb_import_external_prompt(external_text)
            return {
                "ui": {
                    "external_prompt_import_state": [imported_state],
                    "external_prompt_import_hash": [external_fingerprint],
                    "external_prompt_import_message": [
                        "External prompt imported into editable fields. "
                        "Review the fields, then Run again to render."
                    ],
                },
                "result": tuple(
                    _H3ExecutionBlocker(None) for _ in self.RETURN_TYPES),
            }

        if identity_mode not in (
                "subject_definitions + retention_analysis",
                "plain global prompt", "off"):
            identity_mode = "subject_definitions + retention_analysis"
        if global_placement not in ("every_shot", "first_shot_only"):
            global_placement = "every_shot"
        if speech_policy not in ("auto", "force_silent", "allow_dialogue"):
            speech_policy = "auto"
        style_preset = _h3_pb_choice(
            style_preset, list(_H3_PB_STYLE_PRESETS.keys()), _H3_PB_OFF)
        camera_preset = _h3_pb_choice(
            camera_preset, list(_H3_PB_CAMERA_PRESETS.keys()), _H3_PB_OFF)
        shot_template = _h3_pb_choice(
            shot_template, _H3_PB_SHOT_TEMPLATES, _H3_PB_OFF)
        reference_image_role = _h3_pb_choice(
            reference_image_role, _H3_PB_REFERENCE_IMAGE_ROLES, "off")

        project_name = (_h3_pb_one_line(project_name)
                        or "My_MultiShot_Advance_Project")
        picked_project = _h3_pb_project_picker_value(project_picker)
        if picked_project:
            project_name = picked_project
        requested = max(0, _h3_pb_int(shot_count, 0))
        reference_images = _h3_pb_clamp_int(reference_images, 0, 16, 1)
        reference_videos = _h3_pb_clamp_int(reference_videos, 0, 4, 0)
        reference_audios = _h3_pb_clamp_int(reference_audios, 0, 4, 0)

        raw_shots = _h3_pb_parse_shots(shot_script)
        shots = _h3_pb_prepare_shots(shot_script, requested)
        prompt_prefix, body_preamble, image_groups = _h3_pb_global_block(
            identity_mode, subject_name, subject_description,
            secondary_subjects, retention_focus, global_prompt, style_prompt,
            reference_images, reference_videos, reference_audios,
            reference_image_groups, speech_policy, style_preset,
            reference_image_role)
        effective = [
            _h3_pb_shot_text(shot, prompt_prefix, body_preamble,
                             global_placement, idx, identity_mode,
                             speech_policy, shot_template, camera_preset,
                             soundscape_prompt, music_prompt,
                             reference_image_role, reference_images)
            for idx, shot in enumerate(shots, 1)
        ]
        global_text_out = _h3_pb_join_blocks(prompt_prefix, body_preamble)
        script_out = _h3_pb_script_from_shots(effective)
        effective_count = len(effective)
        reference_subjects_out = _h3_pb_reference_subjects_out(image_groups)
        warnings, suggestions = _h3_pb_lint(
            raw_shots, effective, requested, subject_description, shot_script,
            identity_mode, global_placement, style_preset, camera_preset,
            shot_template, soundscape_prompt, music_prompt, reference_images,
            reference_videos, reference_audios, reference_image_groups,
            image_groups, reference_image_role)
        compiled_preview = _h3_pb_compiled_preview(
            effective, warnings, suggestions)
        state = {
            "type": "MULTISHOT_ADVANCE_PROMPT_BUILDER_STATE",
            "version": 3,
            "project_name": project_name,
            "subject_name": str(subject_name or ""),
            "subject_description": str(subject_description or ""),
            "shot_script": str(shot_script or ""),
            "global_prompt": str(global_prompt or ""),
            "style_prompt": str(style_prompt or ""),
            "style_preset": style_preset,
            "camera_preset": camera_preset,
            "shot_template": shot_template,
            "soundscape_prompt": str(soundscape_prompt or ""),
            "music_prompt": str(music_prompt or ""),
            "retention_focus": str(retention_focus or ""),
            "secondary_subjects": str(secondary_subjects or ""),
            "shot_count": int(requested),
            "reference_images": int(reference_images),
            "reference_videos": int(reference_videos),
            "reference_audios": int(reference_audios),
            "reference_image_groups": str(reference_image_groups or ""),
            "reference_image_role": reference_image_role,
            "identity_mode": identity_mode,
            "global_placement": global_placement,
            "speech_policy": speech_policy,
            "project_picker": picked_project or "(manual / new project_name)",
            "script_text": script_out,
            "effective_shot_count": int(effective_count),
            "reference_subjects_out": reference_subjects_out,
            "lint_warnings": warnings,
            "lint_suggestions": suggestions,
        }

        repeated = max(0, effective_count - len(raw_shots))
        truncated = max(0, len(raw_shots) - effective_count)
        report_lines = [
            "Multishot Advance Prompt Builder",
            "project: %s" % project_name,
            "identity mode: %s" % identity_mode,
            "global placement: %s" % global_placement,
            "speech policy: %s" % speech_policy,
            "reference image role: %s" % reference_image_role,
            "style preset: %s" % style_preset,
            "camera preset: %s" % camera_preset,
            "shot template: %s" % shot_template,
            "shots: %d parsed -> %d effective" % (
                len(raw_shots), effective_count),
        ]
        if repeated:
            report_lines.append("shot_count repeated last shot %d time(s)"
                                % repeated)
        if truncated:
            report_lines.append("shot_count truncated %d shot(s)" % truncated)
        if reference_images or reference_videos or reference_audios:
            report_lines.append(
                "references named: %d picture(s), %d video(s), %d audio"
                " ref(s)" % (
                    reference_images, reference_videos, reference_audios))
        if reference_image_groups and not image_groups:
            report_lines.append(
                "reference_image_groups ignored: expected positive comma "
                "counts such as 3,3")
        if image_groups:
            defined_subjects = 1 + len(_h3_pb_secondary_subjects(
                secondary_subjects))
            if max(image_groups) > defined_subjects:
                report_lines.append(
                    "reference_image_groups names %d subject(s); generic "
                    "definitions were added for missing secondary subject(s)"
                    % max(image_groups))
        if reference_subjects_out:
            report_lines.append(
                "reference_subjects_out: %s" % reference_subjects_out)
        if identity_mode == "subject_definitions + retention_analysis":
            report_lines.append(
                "sampler note: prompt already contains subject_definitions; "
                "auto subject block should be skipped to avoid duplicates")
        if warnings:
            report_lines.append("lint warnings:")
            report_lines.extend("  - " + item for item in warnings)
        else:
            report_lines.append("lint warnings: none")
        if suggestions:
            report_lines.append("lint suggestions:")
            report_lines.extend("  - " + item for item in suggestions[:12])
            if len(suggestions) > 12:
                report_lines.append(
                    "  - ... %d more suggestion(s)" % (len(suggestions) - 12))

        return (script_out, effective_count, state, project_name,
                global_text_out,
                reference_subjects_out, "\n".join(report_lines),
                compiled_preview)


NODE_CLASS_MAPPINGS = {
    "MultishotAdvancePromptBuilder": MultishotAdvancePromptBuilder,
}
NODE_DISPLAY_NAME_MAPPINGS = {
    "MultishotAdvancePromptBuilder": "Multishot Advance Prompt Builder",
}


try:
    from aiohttp import web as _h3_web
    from server import PromptServer as _H3PromptServer

    @_H3PromptServer.instance.routes.get(
        "/h3_multishot_advance/prompt_presets")
    async def _h3_pb_prompt_presets_list_api(request):
        presets, categories = _h3_pb_list_presets()
        return _h3_web.json_response({
            "ok": True,
            "root": _h3_pb_preset_root(),
            "categories": categories,
            "presets": presets,
        })

    @_H3PromptServer.instance.routes.post(
        "/h3_multishot_advance/prompt_presets/save")
    async def _h3_pb_prompt_preset_save_api(request):
        try:
            body = await request.json()
        except Exception:
            return _h3_web.json_response({
                "ok": False,
                "error": "expected JSON body",
            }, status=400)

        category, name, category_dir, path = _h3_pb_preset_paths(
            body.get("category"), body.get("name"))
        if not path:
            return _h3_web.json_response({
                "ok": False,
                "error": "missing preset name",
            }, status=400)

        state = _h3_pb_preset_state(body.get("builder_state") or {})
        if not state:
            return _h3_web.json_response({
                "ok": False,
                "error": "missing prompt builder state",
            }, status=400)

        previous = _h3_pb_read_json(path) or {}
        now = _time.time()
        record = {
            "schema": _H3_PB_PRESET_SCHEMA,
            "version": _H3_PB_PRESET_VERSION,
            "name": name,
            "category": category,
            "created_at": previous.get("created_at")
                          or _datetime.now().strftime("%Y-%m-%d"),
            "updated_at": _datetime.now().strftime("%Y-%m-%d"),
            "updated_ts": now,
            "builder_state": state,
        }
        try:
            _os.makedirs(category_dir, exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                _json.dump(record, handle, indent=2, ensure_ascii=False)
        except Exception as exc:
            return _h3_web.json_response({
                "ok": False,
                "error": "preset save failed: %s" % exc,
            }, status=500)

        # KursatAs 2026-08-20: return a fresh list after save so the frontend
        # never guesses category/preset combobox contents from stale state.
        presets, categories = _h3_pb_list_presets()
        return _h3_web.json_response({
            "ok": True,
            "preset": _h3_pb_preset_summary(path, category),
            "categories": categories,
            "presets": presets,
        })

    @_H3PromptServer.instance.routes.post(
        "/h3_multishot_advance/prompt_presets/load")
    async def _h3_pb_prompt_preset_load_api(request):
        try:
            body = await request.json()
        except Exception:
            return _h3_web.json_response({
                "ok": False,
                "error": "expected JSON body",
            }, status=400)
        category, name, _category_dir, path = _h3_pb_preset_paths(
            body.get("category"), body.get("name"))
        if not path or not _os.path.exists(path):
            return _h3_web.json_response({
                "ok": False,
                "error": "preset not found",
            }, status=404)
        data = _h3_pb_read_json(path)
        if not data:
            return _h3_web.json_response({
                "ok": False,
                "error": "preset is unreadable",
            }, status=500)
        return _h3_web.json_response({
            "ok": True,
            "preset": {
                "name": data.get("name") or name,
                "category": data.get("category") or category,
                "builder_state": _h3_pb_preset_state(
                    data.get("builder_state") or {}),
            },
        })

    @_H3PromptServer.instance.routes.post(
        "/h3_multishot_advance/prompt_presets/delete")
    async def _h3_pb_prompt_preset_delete_api(request):
        try:
            body = await request.json()
        except Exception:
            return _h3_web.json_response({
                "ok": False,
                "error": "expected JSON body",
            }, status=400)
        _category, name, _category_dir, path = _h3_pb_preset_paths(
            body.get("category"), body.get("name"))
        if not path or not _os.path.exists(path):
            return _h3_web.json_response({
                "ok": False,
                "error": "preset not found",
            }, status=404)
        try:
            _os.remove(path)
        except Exception as exc:
            return _h3_web.json_response({
                "ok": False,
                "error": "preset delete failed: %s" % exc,
            }, status=500)
        presets, categories = _h3_pb_list_presets()
        return _h3_web.json_response({
            "ok": True,
            "deleted": name,
            "categories": categories,
            "presets": presets,
        })
except Exception:
    pass

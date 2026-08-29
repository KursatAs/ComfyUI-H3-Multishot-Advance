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
    from .h3_notify import h3_warning as _h3_warning
except Exception:
    try:
        from h3_notify import h3_warning as _h3_warning
    except Exception:
        def _h3_warning(*_args, **_kwargs):
            return False

try:
    from .h3_routes import (
        h3_register_route_group as _h3_register_route_group,
        h3_route_warning_once as _h3_route_warning_once,
    )
except ImportError:
    from h3_routes import (
        h3_register_route_group as _h3_register_route_group,
        h3_route_warning_once as _h3_route_warning_once,
    )

try:
    from .h3_prompt_importer import (
        external_prompt_fingerprint as _h3_pb_external_fingerprint,
        import_external_prompt as _h3_pb_import_external_prompt,
        resolve_imported_prompt as _h3_pb_resolve_imported_prompt,
    )
    from .h3_prompt_contract import (
        BaseTaskMode as _H3BaseTaskMode,
        PromptContract as _H3PromptContract,
        ReferenceKind as _H3ReferenceKind,
        ReferenceRegistry as _H3ReferenceRegistry,
        ReferenceRole as _H3ReferenceRole,
        canonicalize_full_reference_summary_body as _h3_canonicalize_summary,
        compile_base_prompt as _h3_compile_base_prompt,
        compile_full_reference_prompt as _h3_compile_full_reference_prompt,
        parse_prompt as _h3_parse_prompt,
        renumber_shot_declarations as _h3_renumber_shot_declarations,
        shot_declarations as _h3_shot_declarations,
        validate_shot_timeline as _h3_validate_shot_timeline,
    )
    from .h3_speech_guard import (
        h3_apply_silent_description_policy as _h3_apply_silent_description_policy,
        h3_apply_silent_soundscape_policy as _h3_apply_silent_soundscape_policy,
        h3_detect_foreground_speech as _h3_detect_foreground_speech,
    )
except ImportError:
    from h3_prompt_importer import (
        external_prompt_fingerprint as _h3_pb_external_fingerprint,
        import_external_prompt as _h3_pb_import_external_prompt,
        resolve_imported_prompt as _h3_pb_resolve_imported_prompt,
    )
    from h3_prompt_contract import (
        BaseTaskMode as _H3BaseTaskMode,
        PromptContract as _H3PromptContract,
        ReferenceKind as _H3ReferenceKind,
        ReferenceRegistry as _H3ReferenceRegistry,
        ReferenceRole as _H3ReferenceRole,
        canonicalize_full_reference_summary_body as _h3_canonicalize_summary,
        compile_base_prompt as _h3_compile_base_prompt,
        compile_full_reference_prompt as _h3_compile_full_reference_prompt,
        parse_prompt as _h3_parse_prompt,
        renumber_shot_declarations as _h3_renumber_shot_declarations,
        shot_declarations as _h3_shot_declarations,
        validate_shot_timeline as _h3_validate_shot_timeline,
    )
    from h3_speech_guard import (
        h3_apply_silent_description_policy as _h3_apply_silent_description_policy,
        h3_apply_silent_soundscape_policy as _h3_apply_silent_soundscape_policy,
        h3_detect_foreground_speech as _h3_detect_foreground_speech,
    )
_H3_PB_CARTRIDGE_METADATA_TYPE = "MULTISHOT_ADVANCE_CARTRIDGE_METADATA"
_H3_PB_MISPLACED_AUDIO_FIELD_RE = _re.compile(
    r"^\s*(?:overall_soundscape|non_diegetic_music)\s*:\s*(?P<value>.*)$",
    _re.IGNORECASE,
)
_H3_PB_EMPTY_AUDIO_VALUE_RE = _re.compile(
    r"^\s*(?:n\s*/?\s*a|none)\s*$", _re.IGNORECASE)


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


def _h3_pb_strip_misplaced_audio_fields(text):
    output = []
    discard_placeholder = False
    for line in str(text or "").splitlines():
        match = _H3_PB_MISPLACED_AUDIO_FIELD_RE.match(line)
        if match:
            discard_placeholder = not match.group("value").strip()
            continue
        if discard_placeholder:
            if not line.strip():
                continue
            discard_placeholder = False
            if _H3_PB_EMPTY_AUDIO_VALUE_RE.fullmatch(line):
                continue
        output.append(line)
    return _h3_pb_clean_block("\n".join(output))


def _h3_pb_description_body(text):
    clean = _h3_pb_clean_block(text)
    parsed = _h3_parse_prompt(clean)
    # KursatAs 2026-08-24: A pasted official prompt contributes its editable
    # description only; runtime tensors regenerate the alignment instruction.
    if parsed.contract == _H3PromptContract.BASE:
        return parsed.sections.get("integrated_multimodal_description", clean)
    if parsed.contract == _H3PromptContract.FULL_REFERENCE:
        return parsed.sections.get("detailed_description", clean)
    # KursatAs 2026-08-24: Audio fields have dedicated editors. Silently
    # discard misplaced section declarations from the visual shot editor.
    return _h3_pb_strip_misplaced_audio_fields(clean)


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


def _h3_pb_cartridge_metadata(value):
    if not isinstance(value, dict):
        return None
    if value.get("type") != _H3_PB_CARTRIDGE_METADATA_TYPE:
        return None
    name = _h3_pb_one_line(value.get("name"))
    identity = _h3_pb_clean_block(value.get("identity_description"))
    if not name or not identity:
        return None
    return {
        "name": name,
        "identity_description": identity,
        "speaker_tag": _h3_pb_one_line(value.get("speaker_tag")),
        "accent_line": _h3_pb_one_line(value.get("accent_line")),
        "available_reference_images": max(
            0, _h3_pb_int(value.get("available_reference_images"), 0)),
        "audio_role": _h3_pb_choice(
            value.get("audio_role"), _H3_PB_REFERENCE_VIDEO_AUDIO_ROLES,
            "voice_timbre_reference"),
    }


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


def _h3_pb_resolve_project_name(project_name, project_picker):
    try:
        from .h3_project import _h3_project_resolve_name
    except Exception:
        try:
            from h3_project import _h3_project_resolve_name
        except Exception:
            typed_name = _h3_pb_one_line(project_name)
            picked_name = _h3_pb_project_picker_value(project_picker)
            if picked_name and (not typed_name or picked_name == typed_name):
                return picked_name, "project_picker", False
            return (typed_name, "project_name",
                    bool(picked_name and typed_name
                         and picked_name != typed_name))
    return _h3_project_resolve_name(project_name, project_picker)


_H3_PB_PRESET_SCHEMA = "multishot_advance_prompt_preset"
_H3_PB_PRESET_VERSION = "1.4.0"
_H3_PB_PRESET_UNCATEGORIZED = "Uncategorized"
_H3_PB_PRESET_STATE_FIELDS = [
    "subject_name",
    "identity_mode",
    "prompt_contract",
    "task_mode",
    "reference_images",
    "reference_image_groups",
    "reference_image_role",
    "reference_videos",
    "reference_video_role",
    "reference_video_audio_role",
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
    "external_prompt_import_payload",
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


def _h3_pb_preset_state(state, version=None):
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
    if "prompt_contract" not in out:
        legacy_template = (str(out.get("shot_template") or "")
                           if str(version or "") != _H3_PB_PRESET_VERSION
                           else "")
        if legacy_template == "H3 base sections":
            out["prompt_contract"] = "base"
        elif legacy_template == "H3 reference sections":
            out["prompt_contract"] = "full_reference"
        else:
            out["prompt_contract"] = "auto"
    out.setdefault("task_mode", "auto")
    out.setdefault("reference_video_role", "video_structure_reference")
    out.setdefault("external_prompt_import_payload", "")
    out.setdefault("reference_video_audio_role", "voice_timbre_reference")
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
    state = _h3_pb_preset_state(
        data.get("builder_state") or {}, data.get("version"))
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
    "last_frame_anchor",
]

_H3_PB_PROMPT_CONTRACTS = ["auto", "base", "full_reference"]
_H3_PB_TASK_MODES = ["auto", "T2VA", "I2VA", "FL2VA", "L2VA"]
_H3_PB_REFERENCE_VIDEO_ROLES = [
    "video_structure_reference",
    "appearance_reference",
    "video_edit_source",
    "video_continuation_source",
]
_H3_PB_REFERENCE_VIDEO_AUDIO_ROLES = [
    "voice_timbre_reference",
    "ambience_reference",
    "rhythm_reference",
    "audio_full_copy",
    "audio_partial_copy",
    "off",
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


# KursatAs 2026-08-30: Keep Picture-list grammar correct for both singular and
# plural full-reference summaries.
def _h3_pb_join_english_labels(labels):
    labels = [str(label).strip() for label in labels if str(label).strip()]
    if len(labels) <= 1:
        return labels[0] if labels else ""
    if len(labels) == 2:
        return "%s and %s" % (labels[0], labels[1])
    return "%s, and %s" % (", ".join(labels[:-1]), labels[-1])


def _h3_pb_parse_shots(script):
    text = str(script or "").strip()
    local_shot_script = bool(_re.match(
        r"^\[Shot\s+[1-9]\d*]", text, _re.IGNORECASE))
    try:
        from .h3_multishot_sampler import _parse_script
    except Exception:
        try:
            from h3_multishot_sampler import _parse_script
        except Exception:
            _parse_script = None

    if _parse_script is not None and not local_shot_script:
        return [str(x) for x in _parse_script(script)]

    if not text:
        return [""]
    if (text.startswith("{") or text.startswith("[")) and not local_shot_script:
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


_H3_PB_EXPLICIT_SECONDARY_SUBJECT_RE = _re.compile(
    r"^\s*<Subject\s+([1-9]\d*)>\s*(?:(?:is\b)|[:=])?\s*(.*?)\s*$",
    _re.IGNORECASE,
)


def _h3_pb_secondary_subject_map(text):
    """Return secondary descriptions under their explicit Subject IDs."""
    explicit = {}
    unlabeled = []
    for line in _h3_pb_secondary_subjects(text):
        match = _H3_PB_EXPLICIT_SECONDARY_SUBJECT_RE.match(line)
        if not match:
            unlabeled.append(line)
            continue
        index = int(match.group(1))
        if index == 1:
            continue
        body = _h3_pb_sentence(match.group(2)) or "a distinct visible subject."
        explicit[index] = _h3_pb_join_blocks(explicit.get(index), body)

    # KursatAs 2026-08-24: Explicit sparse IDs are user intent. Unlabeled
    # entries occupy only free IDs and never compact an existing Subject 3.
    next_index = 2
    for body in unlabeled:
        while next_index in explicit:
            next_index += 1
        explicit[next_index] = body
        next_index += 1
    return dict(sorted(explicit.items()))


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


_H3_PB_FIRST_SHOT_TIME_RE = _re.compile(
    r"^\s*At\s+\d{2}:\d{2}\.\d{3},?\s*", _re.IGNORECASE)
_H3_PB_PLAIN_REFERENCE_RE = _re.compile(
    r"(?<!<)\b(Picture|Video|Audio)\s+([1-9]\d*)\b(?!>)",
    _re.IGNORECASE,
)


def _h3_pb_angle_reference_labels(text):
    def replace(match):
        return "<%s %d>" % (match.group(1).capitalize(), int(match.group(2)))

    return _H3_PB_PLAIN_REFERENCE_RE.sub(replace, str(text or ""))


# KursatAs 2026-08-29: Detect semantic Picture assignments already written in
# editable Director/Builder prose and preserve positive source ownership without
# adding a duplicate role widget.
_H3_PB_ANGLE_PICTURE_RE = _re.compile(
    r"<\s*Picture\s+([1-9]\d*)\s*>", _re.IGNORECASE)


def _h3_pb_picture_labels(text):
    angled = _h3_pb_angle_reference_labels(text)
    return {
        "<Picture %d>" % int(match.group(1))
        for match in _H3_PB_ANGLE_PICTURE_RE.finditer(angled)
    }


def _h3_pb_semantic_picture_policy(
        reference_images, reference_image_groups, subject_description,
        secondary_subjects, retention_focus, global_prompt, style_prompt,
        soundscape_prompt, music_prompt, shot_script):
    """Protect explicit Picture prose without adding another Builder widget."""
    count = max(0, int(reference_images))
    if count <= 0:
        return False, ()
    subject_text = _h3_pb_join_blocks(
        subject_description, secondary_subjects)
    all_text = _h3_pb_join_blocks(
        subject_text, retention_focus, global_prompt, style_prompt,
        soundscape_prompt, music_prompt, shot_script)
    subject_labels = _h3_pb_picture_labels(subject_text)
    all_labels = _h3_pb_picture_labels(all_text)
    groups = _h3_pb_image_subjects(reference_image_groups, count)
    semantic_mode = bool(all_labels) or (count > 1 and not groups)
    if not semantic_mode:
        return False, ()

    lines = []
    for picture_index in range(1, count + 1):
        label = "<Picture %d>" % picture_index
        if label in subject_labels:
            continue
        if label in all_labels:
            lines.append(
                "Reference usage: %s contributes exactly the facets described "
                "in the editable Prompt Builder scene/style/shot fields. Every "
                "remaining property follows the target scene or another explicit "
                "binding; Subject assignment requires explicit subject prose." %
                label)
        else:
            lines.append(
                "Reference usage: %s remains AUTO and contributes zero identity "
                "or appearance attributes until an explicit semantic assignment; "
                "Subject ownership requires explicit subject prose." % label)
    return True, tuple(lines)


def _h3_pb_image_role_plan(reference_images, reference_image_role):
    role = _h3_pb_choice(
        reference_image_role, _H3_PB_REFERENCE_IMAGE_ROLES, "off")
    roles = [_H3ReferenceRole.IDENTITY_SOURCE] * int(reference_images)
    dual_identity = set()
    if roles and role == "first_frame_anchor":
        roles[0] = _H3ReferenceRole.CONCRETE_FIRST_FRAME
    elif roles and role == "last_frame_anchor":
        roles[0] = _H3ReferenceRole.CONCRETE_LAST_FRAME
    elif role == "storyboard_reference":
        roles = [_H3ReferenceRole.STORYBOARD_REFERENCE] * len(roles)
    elif roles and role == "identity + first_frame_anchor":
        roles[0] = _H3ReferenceRole.CONCRETE_FIRST_FRAME
        dual_identity.add(1)
    return roles, dual_identity


def _h3_pb_video_role(reference_video_role):
    value = _h3_pb_choice(
        reference_video_role, _H3_PB_REFERENCE_VIDEO_ROLES,
        "video_structure_reference")
    return {
        "video_structure_reference": _H3ReferenceRole.VIDEO_STRUCTURE_REFERENCE,
        "appearance_reference": _H3ReferenceRole.APPEARANCE_REFERENCE,
        "video_edit_source": _H3ReferenceRole.VIDEO_EDIT_SOURCE,
        "video_continuation_source": _H3ReferenceRole.VIDEO_CONTINUATION_SOURCE,
    }[value]


def _h3_pb_audio_role(reference_video_audio_role):
    value = _h3_pb_choice(
        reference_video_audio_role, _H3_PB_REFERENCE_VIDEO_AUDIO_ROLES,
        "voice_timbre_reference")
    return {
        "voice_timbre_reference": _H3ReferenceRole.VOICE_TIMBRE_REFERENCE,
        "ambience_reference": _H3ReferenceRole.AMBIENCE_REFERENCE,
        "rhythm_reference": _H3ReferenceRole.RHYTHM_REFERENCE,
        "audio_full_copy": _H3ReferenceRole.AUDIO_FULL_COPY,
        "audio_partial_copy": _H3ReferenceRole.AUDIO_PARTIAL_COPY,
    }.get(value)


def _h3_pb_reference_registry(reference_images, reference_videos,
                               reference_audios, reference_image_role,
                               reference_video_role,
                               reference_video_audio_role):
    registry = _H3ReferenceRegistry()
    picture_roles, dual_identity = _h3_pb_image_role_plan(
        reference_images, reference_image_role)
    pictures = [
        registry.register(_H3ReferenceKind.PICTURE, role, "builder_picture_%d" % idx)
        for idx, role in enumerate(picture_roles, 1)
    ]
    video_role = _h3_pb_video_role(reference_video_role)
    videos = [
        registry.register(_H3ReferenceKind.VIDEO, video_role,
                          "builder_video_%d" % idx)
        for idx in range(1, int(reference_videos) + 1)
    ]
    audio_role = _h3_pb_audio_role(reference_video_audio_role)
    audios = ([] if audio_role is None else [
        registry.register(_H3ReferenceKind.AUDIO, audio_role,
                          "builder_audio_%d" % idx)
        for idx in range(1, int(reference_audios) + 1)
    ])
    return registry, pictures, videos, audios, dual_identity


def _h3_pb_binding_definition(binding, speech_policy):
    label = binding.label
    role = binding.role
    if role == _H3ReferenceRole.CONCRETE_FIRST_FRAME:
        return "%s is the concrete first-frame reference for [Shot 1]." % label
    if role == _H3ReferenceRole.CONCRETE_LAST_FRAME:
        return "%s is the concrete final-frame reference for the target video." % label
    if role == _H3ReferenceRole.STORYBOARD_REFERENCE:
        return "%s is a storyboard and composition reference for the target video." % label
    if role == _H3ReferenceRole.VIDEO_STRUCTURE_REFERENCE:
        return (
            "%s is a visual structure reference for scene continuity, framing, "
            "lighting, and camera language."
        ) % label
    if role == _H3ReferenceRole.VIDEO_EDIT_SOURCE:
        return "%s is the source video whose content is being edited." % label
    if role == _H3ReferenceRole.VIDEO_CONTINUATION_SOURCE:
        return "%s is the source video whose timeline is being continued." % label
    if role == _H3ReferenceRole.VOICE_TIMBRE_REFERENCE:
        return "%s is a voice-timbre reference for explicit spoken performance." % label
    if role == _H3ReferenceRole.AMBIENCE_REFERENCE:
        return "%s is an environmental ambience reference for the target soundtrack." % label
    if role == _H3ReferenceRole.RHYTHM_REFERENCE:
        return "%s is a timing and rhythm reference for the target soundtrack." % label
    if role == _H3ReferenceRole.AUDIO_FULL_COPY:
        return "%s is the source audio track to be fully reused." % label
    if role == _H3ReferenceRole.AUDIO_PARTIAL_COPY:
        return "%s is the source audio track to be partially reused." % label
    if binding.kind == _H3ReferenceKind.AUDIO:
        return "%s is a voice-timbre or environmental audio reference." % label
    return "%s is reference material for the target video." % label


def _h3_pb_binding_retention(binding, speech_policy):
    label = binding.label
    marker = binding.retention_marker
    if binding.role == _H3ReferenceRole.VOICE_TIMBRE_REFERENCE:
        detail = "its speaker timbre guides explicitly requested spoken performance."
    elif binding.role == _H3ReferenceRole.AMBIENCE_REFERENCE:
        detail = "its environmental texture and spatial ambience guide the target audio."
    elif binding.role == _H3ReferenceRole.RHYTHM_REFERENCE:
        detail = "its timing and rhythmic character weakly guide the target audio."
    elif binding.kind == _H3ReferenceKind.AUDIO:
        detail = "its intended ambience or voice characteristics guide the target audio."
    elif binding.role in (
            _H3ReferenceRole.CONCRETE_FIRST_FRAME,
            _H3ReferenceRole.CONCRETE_LAST_FRAME):
        detail = "its concrete composition and visible state are preserved at the bound frame."
    elif binding.role == _H3ReferenceRole.STORYBOARD_REFERENCE:
        detail = "its composition, pose language, scene layout, and visual mood guide the target video."
    elif binding.kind == _H3ReferenceKind.VIDEO:
        detail = "its role-specific scene, camera, or timeline properties guide the target video."
    else:
        detail = "its role-specific visual properties guide the target video."
    return "%s: %s - %s" % (label, marker, detail)


def _h3_pb_subject_definition(subject_index, text, source_labels):
    label = "<Subject %d>" % subject_index
    body = _h3_pb_sentence(_h3_pb_angle_reference_labels(text))
    line = "%s is %s" % (label, body[0].lower() + body[1:] if body else
                          "a distinct visible subject.")
    if source_labels:
        line += " The identity and appearance of %s are supplied by %s." % (
            label, ", ".join(source_labels))
    return line


def _h3_pb_full_reference_sections(
        subject_name, subject_description, secondary_subjects, retention_focus,
        reference_images, reference_videos, reference_audios,
        reference_image_groups, reference_image_role, reference_video_role,
        reference_video_audio_role, speech_policy,
        semantic_picture_mode=False, semantic_picture_lines=()):
    registry, pictures, videos, audios, dual_identity = (
        _h3_pb_reference_registry(
            reference_images, reference_videos, reference_audios,
            reference_image_role, reference_video_role,
            reference_video_audio_role))
    image_groups = _h3_pb_image_subjects(
        reference_image_groups, reference_images)
    secondary = _h3_pb_secondary_subject_map(secondary_subjects)
    for subject_index in sorted(set(image_groups or ())):
        if subject_index > 1 and subject_index not in secondary:
            secondary[subject_index] = (
                "a different individual who also appears in the references.")

    subject_indices = [1, *sorted(secondary)]
    sources = {idx: [] for idx in subject_indices}
    for binding in pictures:
        # KursatAs 2026-08-29: Explicit semantic prose owns the Picture facets;
        # do not reapply the legacy all-identity/Subject-1 interpretation.
        if semantic_picture_mode:
            continue
        subject_index = image_groups[binding.index - 1] if image_groups else 1
        if not binding.standalone_definition or binding.index in dual_identity:
            sources.setdefault(subject_index, []).append(binding.label)
    for binding in videos:
        if not binding.standalone_definition:
            sources[1].append(binding.label)

    primary = _h3_pb_join_blocks(
        _h3_pb_sentence(subject_name), subject_description)
    subject_lines = [_h3_pb_subject_definition(1, primary, sources.get(1, []))]
    for index in sorted(secondary):
        subject_lines.append(
            _h3_pb_subject_definition(
                index, secondary[index], sources.get(index, [])))
    subject_lines.extend(semantic_picture_lines)
    for binding in registry.bindings:
        if binding.standalone_definition:
            subject_lines.append(
                _h3_pb_binding_definition(binding, speech_policy))

    focus = _h3_pb_sentence(retention_focus) or (
        "the same face, skin, hair, body proportions, wardrobe identity, "
        "lighting, and overall visual consistency."
    )
    # KursatAs 2026-08-30: Use a stable label instead of concatenating a verb;
    # Director or legacy full-sentence values then remain grammatical.
    retention_lines = [
        "<Subject 1> (appears in [Shot 1]): fully_preserved - <Subject 1> "
        "Continuity focus: " + focus[0].lower() + focus[1:]
    ]
    for index in sorted(secondary):
        retention_lines.append(
            "<Subject %d> (appears when named in a shot): fully_preserved - "
            "<Subject %d> remains visually distinct with their own face, skin, "
            "hair, and wardrobe identity." % (index, index))
    for binding in registry.bindings:
        if binding.standalone_definition:
            retention_lines.append(
                _h3_pb_binding_retention(binding, speech_policy))

    who = ", ".join(
        "<Subject %d>" % index for index in subject_indices)
    task_prefix = (registry.task_type_prefix() if registry.item_count
                   else "[reference generation]")
    summary_parts = [
        "The target video is one continuous H3 clip featuring %s." % who,
    ]
    if pictures:
        picture_labels = [binding.label for binding in pictures]
        picture_subject = _h3_pb_join_english_labels(picture_labels)
        picture_verb = "supplies" if len(picture_labels) == 1 else "supply"
        if semantic_picture_mode:
            summary_parts.append(
                "%s %s only the per-Picture semantic facets declared in "
                "subject_definitions." % (picture_subject, picture_verb))
        else:
            summary_parts.append(
                "%s %s the declared identity, keyframe, or storyboard roles."
                % (picture_subject, picture_verb))
    if videos:
        summary_parts.append(
            "%s supplies its explicitly selected video reference role."
            % ", ".join(binding.label for binding in videos))
    if audios:
        summary_parts.append(
            "%s supplies the declared audio reference role."
            % ", ".join(binding.label for binding in audios))
    return (
        "\n".join(subject_lines),
        task_prefix + " " + _h3_canonicalize_summary(
            registry, " ".join(summary_parts)),
        "\n".join(retention_lines),
        image_groups,
        registry,
    )


def _h3_pb_base_preamble(identity_mode, subject_name, subject_description,
                         secondary_subjects, global_prompt, style_prompt,
                         style_preset):
    parts = []
    if identity_mode != "off":
        subject = _h3_pb_join_blocks(subject_name, subject_description)
        if subject:
            parts.append(_h3_pb_angle_reference_labels(subject))
        parts.extend(_h3_pb_secondary_subjects(secondary_subjects))
    parts.append(global_prompt)
    parts.append(_h3_pb_join_blocks(
        style_prompt, _h3_pb_preset_text(_H3_PB_STYLE_PRESETS, style_preset)))
    return _h3_pb_join_blocks(*parts)


def _h3_pb_soundscape(soundscape_prompt, speech_policy):
    soundscape = _h3_pb_clean_block(soundscape_prompt)
    if speech_policy == "force_silent":
        return _h3_apply_silent_soundscape_policy(soundscape)
    if soundscape:
        return soundscape
    return (
        "Natural ambience and visible physical action sounds match the scene. "
        "Foreground dialogue appears only when explicitly written in the shot."
    )


def _h3_pb_music(music_prompt):
    return _h3_pb_clean_block(music_prompt) or "N/A"


def _h3_pb_resolve_prompt_contract(prompt_contract, shot_template,
                                   reference_images, reference_videos,
                                   reference_audios):
    intent = _h3_pb_choice(
        prompt_contract, _H3_PB_PROMPT_CONTRACTS, "auto")
    if intent == "base":
        return _H3PromptContract.BASE
    if intent == "full_reference":
        return _H3PromptContract.FULL_REFERENCE
    if shot_template == "H3 base sections":
        return _H3PromptContract.BASE
    if shot_template == "H3 reference sections":
        return _H3PromptContract.FULL_REFERENCE
    if reference_images or reference_videos or reference_audios:
        return _H3PromptContract.FULL_REFERENCE
    return _H3PromptContract.BASE


def _h3_pb_local_shot_body(shot, camera_preset, shot_template,
                           description_preamble, base_contract):
    text = _h3_pb_description_body(shot) or "N/A"
    text, declaration_count = _h3_renumber_shot_declarations(text)
    if not declaration_count:
        text = "[Shot 1] " + text
    timeline_errors = [
        issue for issue in _h3_validate_shot_timeline(text)
        if issue.level.value == "error"
    ]
    if timeline_errors:
        raise RuntimeError(
            "Prompt Builder shot timeline is invalid: "
            + "; ".join(issue.message for issue in timeline_errors)
        )
    declarations = _h3_shot_declarations(text)
    if not declarations:
        raise RuntimeError("Prompt Builder failed to establish [Shot 1].")
    first = declarations[0]
    before = text[:first.start()].strip()
    after = _H3_PB_FIRST_SHOT_TIME_RE.sub(
        "", text[first.end("label"):], count=1).strip()
    camera = _h3_pb_sentence(
        _h3_pb_preset_text(_H3_PB_CAMERA_PRESETS, camera_preset))
    if shot_template == "Director card" and camera:
        camera = "Camera: " + camera
    inside = _h3_pb_join_blocks(
        description_preamble if base_contract else "",
        before if base_contract else "", camera, after)
    local = "[Shot 1]" + ((" " + inside) if inside else "")
    if not base_contract:
        opening = _h3_pb_join_blocks(description_preamble, before)
        return _h3_pb_join_blocks(opening, local)
    return local


def _h3_pb_compile_clip(shot, clip_index, contract, subject_sections,
                        description_preamble, global_placement, shot_template,
                        camera_preset, soundscape_prompt, music_prompt,
                        speech_policy):
    global_applies = global_placement == "every_shot" or clip_index == 1
    preamble = description_preamble if global_applies else ""
    description = _h3_pb_local_shot_body(
        shot, camera_preset, shot_template, preamble,
        contract == _H3PromptContract.BASE)
    if speech_policy == "force_silent":
        description = _h3_apply_silent_description_policy(description)
    soundscape = _h3_pb_soundscape(soundscape_prompt, speech_policy)
    music = _h3_pb_music(music_prompt)
    complete_silence = soundscape.casefold() == "n/a"
    if contract == _H3PromptContract.BASE:
        return _h3_compile_base_prompt(
            _H3BaseTaskMode.T2VA, description, soundscape, music,
            complete_silence=complete_silence)
    subject_definitions, summary, retention_analysis = subject_sections
    return _h3_compile_full_reference_prompt(
        subject_definitions, summary, retention_analysis, description,
        soundscape, music, complete_silence=complete_silence)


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
                reference_image_role="off", prompt_contract="auto",
                task_mode="auto",
                reference_video_role="video_structure_reference",
                resolved_contract="base"):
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
                "shot_count is higher than parsed clips; the last clip will be "
                "repeated")
        else:
            warnings.append(
                "shot_count is lower than parsed clips; only the first %d "
                "clip(s) will render" % requested)

    duplicate_pairs = []
    for idx in range(1, len(raw_shots)):
        if (_h3_pb_clean_block(raw_shots[idx])
                == _h3_pb_clean_block(raw_shots[idx - 1])):
            duplicate_pairs.append("%d/%d" % (idx, idx + 1))
    if duplicate_pairs:
        warnings.append(
            "Adjacent clip blocks are identical (%s); each block will still "
            "render as a separate clip" % ", ".join(duplicate_pairs))

    for idx, shot in enumerate(raw_shots, 1):
        clean = _h3_pb_clean_block(shot)
        if not clean:
            warnings.append("Clip %d is empty" % idx)
        elif len(clean) < 24:
            suggestions.append(
                "Clip %d is very short; add subject, action, scene and camera "
                "intent for better control" % idx)
        elif len(clean) > 2500:
            suggestions.append(
                "Clip %d is very long; consider splitting it into multiple "
                "target clips" % idx)
        if camera_preset == _H3_PB_OFF and not _H3_PB_CAMERA_RE.search(clean):
            suggestions.append(
                "Clip %d has no obvious camera instruction and camera_preset "
                "is Off" % idx)
        if (shot_template in ("H3 base sections", "H3 reference sections")
                and not soundscape_prompt and not _H3_PB_AUDIO_RE.search(clean)):
            suggestions.append(
                "Clip %d has no obvious sound/audio instruction; template will "
                "use the default soundscape" % idx)
        # KursatAs 2026-08-24: Timeline syntax is advisory at Builder time;
        # show it in the preview without blocking an otherwise runnable clip.
        for issue in _h3_validate_shot_timeline(
                _h3_pb_description_body(clean)):
            if issue.level.value == "warning":
                warnings.append(
                    "Clip %d timeline: %s" % (idx, issue.message))

    for idx, shot in enumerate(effective, 1):
        if len(shot) > 7000:
            warnings.append(
                "Compiled clip %d is %d characters; MiniMax H3 docs list a "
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
            "shot_template is Off; canonical section output is still selected "
            "from prompt_contract and declared reference intent")

    if (prompt_contract == "base"
            and (reference_images or reference_videos or reference_audios)):
        suggestions.append(
            "prompt_contract=base conflicts with declared full-reference items; "
            "the Sampler will resolve the final contract from actual runtime refs")
    if (prompt_contract == "full_reference"
            and not (reference_images or reference_videos or reference_audios)):
        warnings.append(
            "prompt_contract=full_reference declares no reference items; runtime "
            "must supply at least one item or the Sampler will reject the clip")
    if resolved_contract == "full_reference" and task_mode != "auto":
        suggestions.append(
            "task_mode is base-only intent and is ignored by the Builder's "
            "full-reference template")
    if (shot_template == "H3 base sections"
            and prompt_contract == "full_reference"):
        suggestions.append(
            "prompt_contract=full_reference overrides the legacy H3 base "
            "shot_template selection")
    if (shot_template == "H3 reference sections"
            and prompt_contract == "base"):
        suggestions.append(
            "prompt_contract=base overrides the legacy H3 reference "
            "shot_template selection")
    if (reference_videos and reference_video_role
            == "video_continuation_source"):
        suggestions.append(
            "video continuation is explicit; ensure the runtime video is the "
            "actual source timeline being continued")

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
        "| clips | `%d` |" % len(effective),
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
            "## Clip %02d" % idx,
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
            # KursatAs 2026-08-22: keep visible prompt controls grouped above
            # the multiline prompt editor; frontend migration preserves old
            # positional workflow values and converted-widget input links.
            "prompt_contract": (_H3_PB_PROMPT_CONTRACTS, {
                "default": "auto",
                "tooltip": "Builder intent only. auto selects full_reference "
                            "when declared refs exist, otherwise base. The "
                            "Sampler validates the final contract from actual "
                            "runtime tensors and references."
            }),
            "task_mode": (_H3_PB_TASK_MODES, {
                "default": "auto",
                "tooltip": "Base task intent stored in builder/project state. "
                            "The Sampler resolves T2VA/I2VA/FL2VA/L2VA from "
                            "actual first/last-frame tensors."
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
                "tooltip": "Global H3 transport role for <Picture N> items. "
                            "Semantic bindings control contributed facets but "
                            "do not change tensor transport. Identity-only "
                            "pictures stay inside their <Subject N> source; "
                            "concrete first/last frame and storyboard roles get "
                            "standalone definitions. The Sampler validates the "
                            "actual runtime role and tensor binding."
            }),
            "reference_videos": ("INT", {
                "default": 0, "min": 0, "max": 4, "step": 1,
                "tooltip": "How many <Video N> references the prompt should "
                           "name."
            }),
            "reference_video_role": (_H3_PB_REFERENCE_VIDEO_ROLES, {
                "default": "video_structure_reference",
                "tooltip": "Explicit role for declared <Video N> items. "
                            "Only video_continuation_source produces the "
                            "video continuation task type."
            }),
            "reference_video_audio_role": (_H3_PB_REFERENCE_VIDEO_AUDIO_ROLES, {
                "default": "voice_timbre_reference",
                "tooltip": "Audio role independent from reference_video_role. "
                           "Voice timbre enters only clips with structured or "
                           "explicit foreground speech; ambience, rhythm and "
                           "copy roles can condition silent clips. off ignores "
                           "the paired reference_video_audio signal."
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
                "tooltip": "0 = use the parsed independent clip count. A "
                            "higher value repeats the last clip; a lower value "
                            "renders only the first requested clips."
            }),
            "speech_policy": (["auto", "force_silent", "allow_dialogue"], {
                "default": "auto",
                "tooltip": "auto lets shot text decide speech. force_silent "
                            "adds positive closed-mouth performance and "
                            "environmental soundscape wording. allow_dialogue "
                            "keeps explicit dialogue cues active."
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
                            "preserve across clips. Write a concise subject-specific "
                            "phrase or statement placed after 'Continuity focus:'; "
                            "place scene or location continuity in global_prompt. "
                            "Do not write "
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
                "tooltip": "Write one target video clip per --- block. Inside "
                            "a clip, keep real camera cuts as [Shot 1], "
                            "[Shot 2], [Shot 3] with official cut timestamps."
            }),
            "external_prompt_import_hash": ("STRING", {
                "default": "",
                "tooltip": "Internal one-shot import marker. The frontend "
                            "keeps this hidden."
            }),
            "external_prompt_import_payload": ("STRING", {
                "default": "",
                "multiline": True,
                "tooltip": "Internal lossless External Importer state. The "
                            "frontend keeps this field hidden; editing any "
                            "imported Builder field safely disables its stale "
                             "override."
            }),
        }, "optional": {
            "external_prompt_input": ("STRING", {
                "forceInput": True,
                "tooltip": "Optional STRING socket for AI Scenario Director "
                           "output "
                           "or another external prompt. A new connected prompt "
                           "is imported into editable Prompt Builder fields on "
                           "the first Run; downstream execution is blocked "
                           "until the user runs the workflow again."
            }),
            "cartridge_metadata": (_H3_PB_CARTRIDGE_METADATA_TYPE, {
                "tooltip": "Typed metadata from Multishot Advance Cartridge "
                           "Loader. It supplies label-free identity prose; "
                           "actual Picture/Audio labels still come from wired "
                           "runtime references and the central registry."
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
              external_prompt_input=None, prompt_contract="auto",
              task_mode="auto",
              reference_video_role="video_structure_reference",
              external_prompt_import_payload="",
              reference_video_audio_role="voice_timbre_reference",
              cartridge_metadata=None):
        external_text = _h3_pb_clean_block(external_prompt_input)
        external_fingerprint = _h3_pb_external_fingerprint(external_text)
        if (external_text and external_fingerprint
                and external_fingerprint != str(
                    external_prompt_import_hash or "")):
            # KursatAs 2026-08-23: Import once, then require a reviewed second Run.
            imported_state = _h3_pb_import_external_prompt(external_text)
            if _H3ExecutionBlocker is not None:
                return {
                    "ui": {
                        "external_prompt_import_state": [imported_state],
                        "external_prompt_import_hash": [external_fingerprint],
                        "external_prompt_import_message": [
                            str(imported_state.get(
                                "external_prompt_import_message") or (
                                    "External prompt imported into editable "
                                    "fields. Review the fields, then Run again "
                                    "to render."))
                        ],
                    },
                    "result": tuple(
                        _H3ExecutionBlocker(None) for _ in self.RETURN_TYPES),
                }

            msg = (
                "This ComfyUI build has no ExecutionBlocker support. The "
                "external prompt was imported and compiled in the current "
                "run instead of stopping the workflow."
            )
            print("[Multishot-Advance] WARNING: " + msg, flush=True)
            _h3_warning(msg, title="H3 Prompt Builder import fallback",
                        tag="H3PromptBuilder:import-inline-fallback")
            subject_name = imported_state.get("subject_name", subject_name)
            subject_description = imported_state.get(
                "subject_description", subject_description)
            retention_focus = imported_state.get(
                "retention_focus", retention_focus)
            identity_mode = imported_state.get("identity_mode", identity_mode)
            reference_images = imported_state.get(
                "reference_images", reference_images)
            reference_image_groups = imported_state.get(
                "reference_image_groups", reference_image_groups)
            reference_image_role = imported_state.get(
                "reference_image_role", reference_image_role)
            reference_videos = imported_state.get(
                "reference_videos", reference_videos)
            reference_audios = imported_state.get(
                "reference_audios", reference_audios)
            global_placement = imported_state.get(
                "global_placement", global_placement)
            style_preset = imported_state.get("style_preset", style_preset)
            shot_template = imported_state.get("shot_template", shot_template)
            camera_preset = imported_state.get("camera_preset", camera_preset)
            shot_count = imported_state.get("shot_count", shot_count)
            speech_policy = imported_state.get("speech_policy", speech_policy)
            secondary_subjects = imported_state.get(
                "secondary_subjects", secondary_subjects)
            global_prompt = imported_state.get("global_prompt", global_prompt)
            style_prompt = imported_state.get("style_prompt", style_prompt)
            soundscape_prompt = imported_state.get(
                "soundscape_prompt", soundscape_prompt)
            music_prompt = imported_state.get("music_prompt", music_prompt)
            shot_script = imported_state.get("shot_script", shot_script)
            prompt_contract = imported_state.get(
                "prompt_contract", prompt_contract)
            task_mode = imported_state.get("task_mode", task_mode)
            reference_video_role = imported_state.get(
                "reference_video_role", reference_video_role)
            reference_video_audio_role = imported_state.get(
                "reference_video_audio_role", reference_video_audio_role)
            external_prompt_import_payload = imported_state.get(
                "external_prompt_import_payload", "")
            external_prompt_import_hash = external_fingerprint

        cartridge_state = _h3_pb_cartridge_metadata(cartridge_metadata)
        if cartridge_state is not None:
            subject_name = cartridge_state["name"]
            subject_description = cartridge_state["identity_description"]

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
        prompt_contract = _h3_pb_choice(
            prompt_contract, _H3_PB_PROMPT_CONTRACTS, "auto")
        task_mode = _h3_pb_choice(task_mode, _H3_PB_TASK_MODES, "auto")
        reference_video_role = _h3_pb_choice(
            reference_video_role, _H3_PB_REFERENCE_VIDEO_ROLES,
            "video_structure_reference")
        reference_video_audio_role = _h3_pb_choice(
            reference_video_audio_role, _H3_PB_REFERENCE_VIDEO_AUDIO_ROLES,
            "voice_timbre_reference")

        project_name = (_h3_pb_one_line(project_name)
                        or "My_MultiShot_Advance_Project")
        picked_project = _h3_pb_project_picker_value(project_picker)
        project_name, project_name_source, project_picker_mismatch = (
            _h3_pb_resolve_project_name(project_name, project_picker))
        effective_project_picker = (
            picked_project if project_name_source == "project_picker"
            else "(manual / new project_name)")
        requested = max(0, _h3_pb_int(shot_count, 0))
        reference_images = _h3_pb_clamp_int(reference_images, 0, 16, 1)
        reference_videos = _h3_pb_clamp_int(reference_videos, 0, 4, 0)
        reference_audios = _h3_pb_clamp_int(reference_audios, 0, 4, 0)
        # KursatAs 2026-08-29: Infer semantic mode from existing editable
        # fields; this deliberately adds no widget or positional manifest field.
        semantic_picture_mode, semantic_picture_lines = (
            _h3_pb_semantic_picture_policy(
                reference_images, reference_image_groups,
                subject_description, secondary_subjects,
                retention_focus, global_prompt, style_prompt,
                soundscape_prompt, music_prompt, shot_script))
        import_editable_state = {
            "subject_name": str(subject_name or ""),
            "identity_mode": identity_mode,
            "reference_images": int(reference_images),
            "reference_image_groups": str(reference_image_groups or ""),
            "reference_image_role": reference_image_role,
            "reference_videos": int(reference_videos),
            "reference_audios": int(reference_audios),
            "global_placement": global_placement,
            "style_preset": style_preset,
            "shot_template": shot_template,
            "camera_preset": camera_preset,
            "shot_count": int(requested),
            "speech_policy": speech_policy,
            "subject_description": str(subject_description or ""),
            "retention_focus": str(retention_focus or ""),
            "secondary_subjects": str(secondary_subjects or ""),
            "global_prompt": str(global_prompt or ""),
            "style_prompt": str(style_prompt or ""),
            "soundscape_prompt": str(soundscape_prompt or ""),
            "music_prompt": str(music_prompt or ""),
            "shot_script": str(shot_script or ""),
            "prompt_contract": prompt_contract,
            "task_mode": task_mode,
            "reference_video_role": reference_video_role,
            "reference_video_audio_role": reference_video_audio_role,
        }
        imported_payload = _h3_pb_resolve_imported_prompt(
            external_prompt_import_payload, import_editable_state)
        if imported_payload is not None:
            records = imported_payload.get("clips") or []
            effective = [
                str(record.get("canonical_text") or record.get("raw_text") or "")
                for record in records
            ]
            raw_shots = [
                str(record.get("description") or record.get("raw_text") or "")
                for record in records
            ]
            script_out = str(imported_payload.get("script") or "")
            effective_count = len(effective)
            imported_contract = str(
                imported_payload.get("contract") or "unknown")
            resolved_contract_label = imported_contract
            image_groups = _h3_pb_image_subjects(
                reference_image_groups, reference_images)
            global_text_out = str(
                imported_payload.get("global_text") or "")
            warnings = [
                str(item) for item in imported_payload.get("warnings") or []
                if str(item).strip()
            ]
            suggestions = [
                "The lossless imported payload remains active while its "
                "editable Builder fields are unchanged. Editing a field "
                "switches safely to normal Builder compilation."
            ]
        else:
            raw_shots = _h3_pb_parse_shots(shot_script)
            shots = _h3_pb_prepare_shots(shot_script, requested)
            count_truncated = bool(
                requested and len(raw_shots) > requested)
            resolved_contract = _h3_pb_resolve_prompt_contract(
                prompt_contract, shot_template, reference_images,
                reference_videos, reference_audios)
            resolved_contract_label = str(resolved_contract.value)
            style_block = _h3_pb_join_blocks(
                style_prompt,
                _h3_pb_preset_text(_H3_PB_STYLE_PRESETS, style_preset))
            if resolved_contract == _H3PromptContract.FULL_REFERENCE:
                audio_role = _h3_pb_audio_role(reference_video_audio_role)
                subject_sections_by_clip = []
                image_groups = []
                for shot in shots:
                    clip_reference_audios = reference_audios
                    if audio_role == _H3ReferenceRole.VOICE_TIMBRE_REFERENCE:
                        speech_active = (
                            False if speech_policy == "force_silent"
                            else _h3_detect_foreground_speech(shot)[0]
                        )
                        clip_reference_audios = (
                            reference_audios if speech_active else 0)
                    sections = _h3_pb_full_reference_sections(
                        subject_name, subject_description, secondary_subjects,
                        retention_focus, reference_images, reference_videos,
                        clip_reference_audios, reference_image_groups,
                        reference_image_role, reference_video_role,
                        reference_video_audio_role, speech_policy,
                        semantic_picture_mode, semantic_picture_lines)
                    subject_sections_by_clip.append(sections[:3])
                    if not image_groups:
                        image_groups = sections[3]
                subject_definitions, summary, retention_analysis = (
                    subject_sections_by_clip[0])
                description_preamble = _h3_pb_join_blocks(
                    global_prompt, style_block)
                global_text_out = _h3_pb_join_blocks(
                    subject_definitions, summary, retention_analysis,
                    description_preamble)
            else:
                subject_sections_by_clip = [()] * len(shots)
                image_groups = _h3_pb_image_subjects(
                    reference_image_groups, reference_images)
                description_preamble = _h3_pb_base_preamble(
                    identity_mode, subject_name, subject_description,
                    secondary_subjects, global_prompt, style_prompt, style_preset)
                global_text_out = description_preamble
            effective = [
                _h3_pb_compile_clip(
                    shot, idx, resolved_contract,
                    subject_sections_by_clip[idx - 1],
                    description_preamble, global_placement, shot_template,
                    camera_preset, soundscape_prompt, music_prompt, speech_policy)
                for idx, shot in enumerate(shots, 1)
            ]
            script_out = _h3_pb_script_from_shots(effective)
            effective_count = len(effective)
            warnings, suggestions = _h3_pb_lint(
                raw_shots, effective, requested, subject_description, shot_script,
                identity_mode, global_placement, style_preset, camera_preset,
                shot_template, soundscape_prompt, music_prompt, reference_images,
                reference_videos, reference_audios, reference_image_groups,
                image_groups, reference_image_role, prompt_contract, task_mode,
                reference_video_role, resolved_contract_label)
            if count_truncated:
                msg = (
                    "Prompt Builder found %d non-empty clip blocks while "
                    "shot_count is %d. Only the first %d clips will render; "
                    "the remaining prompt blocks stay editable."
                    % (len(raw_shots), requested, effective_count))
                print("[Multishot-Advance] WARNING: " + msg, flush=True)
                _h3_warning(
                    msg, title="H3 Prompt Builder shot count limit",
                    tag="H3PromptBuilder:shot-count-limit")
        if project_picker_mismatch:
            # KursatAs 2026-08-24: Preserve an explicitly typed project name
            # when an older workflow carries a picker from another project.
            warnings.insert(
                0,
                "The saved project_picker '%s' did not match project_name "
                "'%s'; project_name was used and the stale picker was ignored."
                % (picked_project, project_name))
            print(
                "[Multishot-Advance] prompt warning "
                "project_picker_mismatch: saved picker %r was ignored in "
                "favor of project_name %r."
                % (picked_project, project_name),
                flush=True)
        reference_subjects_out = _h3_pb_reference_subjects_out(
            image_groups or [])
        compiled_preview = _h3_pb_compiled_preview(
            effective, warnings, suggestions)
        # KursatAs 2026-08-29: Bump the serialized Builder state revision after
        # semantic Picture policy became part of deterministic compilation.
        state = {
            "type": "MULTISHOT_ADVANCE_PROMPT_BUILDER_STATE",
            "version": 7,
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
            "reference_video_role": reference_video_role,
            "reference_video_audio_role": reference_video_audio_role,
            "cartridge_name": (
                cartridge_state.get("name") if cartridge_state else ""),
            "cartridge_speaker_tag": (
                cartridge_state.get("speaker_tag") if cartridge_state else ""),
            "cartridge_available_reference_images": (
                cartridge_state.get("available_reference_images")
                if cartridge_state else 0),
            "external_prompt_import_payload": (
                str(external_prompt_import_payload or "")
                if imported_payload is not None else ""),
            "identity_mode": identity_mode,
            "global_placement": global_placement,
            "speech_policy": speech_policy,
            "prompt_contract": prompt_contract,
            "resolved_prompt_contract": resolved_contract_label,
            "task_mode": task_mode,
            "project_picker": effective_project_picker,
            "project_name_source": project_name_source,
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
            "project source: %s" % project_name_source,
            "identity mode: %s" % identity_mode,
            "global placement: %s" % global_placement,
            "speech policy: %s" % speech_policy,
            "prompt contract intent: %s" % prompt_contract,
            "resolved builder contract: %s" % resolved_contract_label,
            "base task intent: %s" % task_mode,
            "reference image role: %s" % reference_image_role,
            "picture semantic policy: %s" % (
                "explicit Builder/Director prose"
                if semantic_picture_mode else "legacy global/group role"),
            "reference video role: %s" % reference_video_role,
            "reference video audio role: %s" % reference_video_audio_role,
            "style preset: %s" % style_preset,
            "camera preset: %s" % camera_preset,
            "shot template: %s" % shot_template,
            "clips: %d parsed -> %d effective" % (
                len(raw_shots), effective_count),
        ]
        if imported_payload is not None:
            report_lines.append(
                "external import format: %s (lossless payload active)"
                % str(imported_payload.get("format") or "unknown"))
        if cartridge_state is not None:
            report_lines.append(
                "cartridge metadata: %s, %d image ref(s) available; runtime "
                "wiring remains authoritative" % (
                    cartridge_state["name"],
                    cartridge_state["available_reference_images"]))
        if repeated:
            report_lines.append("shot_count repeated last clip %d time(s)"
                                % repeated)
        if truncated:
            report_lines.append("shot_count truncated %d clip(s)" % truncated)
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
            defined_subjects = {
                1, *_h3_pb_secondary_subject_map(secondary_subjects)
            }
            if set(image_groups) - defined_subjects:
                report_lines.append(
                    "reference_image_groups uses undefined subject IDs; generic "
                    "definitions were added for those referenced subjects")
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

    async def _h3_pb_prompt_presets_list_api(request):
        presets, categories = _h3_pb_list_presets()
        return _h3_web.json_response({
            "ok": True,
            "root": _h3_pb_preset_root(),
            "categories": categories,
            "presets": presets,
        })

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

        state = _h3_pb_preset_state(
            body.get("builder_state") or {}, _H3_PB_PRESET_VERSION)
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
                    data.get("builder_state") or {}, data.get("version")),
            },
        })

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

    # KursatAs 2026-08-24: Register the preset API as one checked feature
    # group so duplicate ownership and a changed ComfyUI API stay distinct.
    _h3_register_route_group("Prompt Builder", [
        ("GET", "/h3_multishot_advance/prompt_presets",
         _h3_pb_prompt_presets_list_api),
        ("POST", "/h3_multishot_advance/prompt_presets/save",
         _h3_pb_prompt_preset_save_api),
        ("POST", "/h3_multishot_advance/prompt_presets/load",
         _h3_pb_prompt_preset_load_api),
        ("POST", "/h3_multishot_advance/prompt_presets/delete",
         _h3_pb_prompt_preset_delete_api),
    ])
except Exception as _h3_prompt_builder_route_error:
    _h3_route_warning_once(
        "Prompt Builder", _h3_prompt_builder_route_error)

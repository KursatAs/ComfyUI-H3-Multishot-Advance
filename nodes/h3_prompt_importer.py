# -*- coding: utf-8 -*-
"""External prompt parsing for Multishot Advance Prompt Builder."""

import hashlib as _hashlib
import json as _json
import re as _re

try:
    from .h3_prompt_contract import (
        BASE_SECTION_ORDER as _H3_BASE_SECTION_ORDER,
        FULL_REFERENCE_SECTION_ORDER as _H3_FULL_SECTION_ORDER,
        BaseTaskMode as _H3BaseTaskMode,
        H3PromptContractError as _H3PromptContractError,
        PromptContract as _H3PromptContract,
        PromptIssueLevel as _H3PromptIssueLevel,
        compile_base_prompt as _h3_compile_base_prompt,
        compile_full_reference_prompt as _h3_compile_full_reference_prompt,
        parse_prompt as _h3_parse_prompt,
    )
except ImportError:
    from h3_prompt_contract import (
        BASE_SECTION_ORDER as _H3_BASE_SECTION_ORDER,
        FULL_REFERENCE_SECTION_ORDER as _H3_FULL_SECTION_ORDER,
        BaseTaskMode as _H3BaseTaskMode,
        H3PromptContractError as _H3PromptContractError,
        PromptContract as _H3PromptContract,
        PromptIssueLevel as _H3PromptIssueLevel,
        compile_base_prompt as _h3_compile_base_prompt,
        compile_full_reference_prompt as _h3_compile_full_reference_prompt,
        parse_prompt as _h3_parse_prompt,
    )


_H3_PB_OFF = "Off"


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


def _h3_pb_int(value, fallback=0):
    try:
        return int(value)
    except Exception:
        return int(fallback)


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
        return [str(item) for item in _parse_script(script)]

    text = str(script or "").strip()
    if not text:
        return [""]
    if text.startswith("{") or text.startswith("["):
        data = _json.loads(text)
        if isinstance(data, dict):
            return [str(item) for item in data.get("prompts", [])] or [text]
        if isinstance(data, list):
            return [str(item) for item in data] or [text]
    return [
        part.strip().replace('\\\"', '"')
        for part in _re.split(r"(?m)^---\s*$", text)
        if part.strip()
    ] or [text]


def _h3_pb_script_from_shots(shots):
    return "\n\n---\n\n".join(
        _h3_pb_clean_block(shot) for shot in shots)


_H3_PB_EXTERNAL_IMPORT_REVISION = "6"
_H3_PB_EXTERNAL_PAYLOAD_SCHEMA = "h3_prompt_import_payload"
_H3_PB_EXTERNAL_SNAPSHOT_FIELDS = (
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
    "prompt_contract",
    "task_mode",
    "reference_video_role",
    "reference_video_audio_role",
)
_H3_PB_EXTERNAL_PICTURE_RE = _re.compile(
    r"<\s*Picture\s+(\d+)\s*>", _re.IGNORECASE)
_H3_PB_EXTERNAL_VIDEO_RE = _re.compile(
    r"<\s*Video\s+(\d+)\s*>", _re.IGNORECASE)
_H3_PB_EXTERNAL_AUDIO_RE = _re.compile(
    r"<\s*Audio\s+(\d+)\s*>", _re.IGNORECASE)
_H3_PB_EXTERNAL_SUBJECT_RE = _re.compile(
    r"(?<![<\w])S\s*(\d+)(?!\w)|"
    r"(?<!<)\bSubject\s*(\d+)\b(?!\s*>)",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_TAGGED_SUBJECT_RE = _re.compile(
    r"<\s*Subject\s+(\d+)\s*>", _re.IGNORECASE)
_H3_PB_EXTERNAL_SHOT_HEADING_RE = _re.compile(
    r"(?im)^\s*(?:\[\s*Shot\s*(\d+)\s*\]|Shot\s*(\d+)|"
    r"Scene\s*(\d+))\s*(?::|-)?\s*")
_H3_PB_EXTERNAL_SECTION_LINE_RE = _re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*{1,2})?"
    r"(subject_definitions|summary|retention_analysis|"
    r"integrated_multimodal_description|detailed_description|"
    r"global_context|character_identity|visual_style|"
    r"reference_image_role|first_frame_anchor|shot_director_card|"
    r"camera|action|"
    r"overall_soundscape|non_diegetic_music)"
    r"(?:\*{1,2})?\s*:\s*(?:\*{1,2})?\s*(.*)$",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_SHOT_LINE_RE = _re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*{1,2})?"
    r"(?:\[\s*Shot\s*(\d+)\s*\]|Shot\s*(\d+)|Scene\s*(\d+))"
    r"(?:\*{1,2})?\s*(?::|-)?\s*(.*)$",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_REFERENCE_RE = _re.compile(
    r"\b(character\s*sheet|identity\s+reference|reference\s+(?:image|"
    r"picture|material)|use\s+<\s*Picture)\b",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_SOUND_RE = _re.compile(
    r"\b(the\s+only\s+sound|soundscape|ambient|ambience|audio|sound\s+is|"
    r"sounds?\s+(?:is|are|of|include)|background\s+noise|room\s+tone|"
    r"breathing|footsteps?|voiceover|dialogue)\b",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_MUSIC_RE = _re.compile(
    r"\b(non[- ]?diegetic\s+music|soundtrack|background\s+music|music\s+"
    r"plays?|musical\s+score)\b",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_STYLE_RE = _re.compile(
    r"\b(cinematic|live[- ]?action|film\s+photography|photographic|"
    r"depth\s+of\s+field|grading|colour\s+grade|color\s+grade|lighting|"
    r"lit\s+by|lens|visual\s+style|premium\s+feel|realistic|film\s+look|"
    r"single\s+shot\s+without\s+cuts|without\s+cuts\s+or\s+transitions|"
    r"one\s+continuous\s+shot)\b",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_ACTION_RE = _re.compile(
    r"\b(camera|shot|frame|framing|close[- ]?up|wide\s+shot|medium\s+shot|"
    r"low[- ]?angle|high[- ]?angle|begins?|starts?|ends?|moves?|travels?|"
    r"pushes?|pulls?|pans?|tilts?|zooms?|tracks?|follows?|orbits?|turns?|"
    r"looks?|walks?|runs?|sits?|stands?|lies?|lying|sleeps?|wakes?|"
    r"reaches?|touches?|holds?|washes?|smiles?|speaks?|says?|stirs?|"
    r"continues?|pauses?|faces?|approaches?|enters?|leaves?)\b|"
    r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\b",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_DYNAMIC_ACTION_RE = _re.compile(
    r"\b(camera\s+(?:begins?|starts?|ends?|moves?|travels?|pushes?|pulls?|"
    r"pans?|tilts?|zooms?|tracks?|follows?|orbits?)|begins?|starts?|ends?|"
    r"moves?|travels?|pushes?|pulls?|pans?|tilts?|zooms?|tracks?|follows?|"
    r"orbits?|turns?|looks?|walks?|runs?|sits?|stands?|lies?|lying|sleeps?|"
    r"wakes?|reaches?|touches?|holds?|washes?|smiles?|speaks?|says?|stirs?|"
    r"continues?|pauses?|faces?|approaches?|enters?|leaves?)\b|"
    r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\b",
    _re.IGNORECASE,
)
_H3_PB_EXTERNAL_LOCATION_RE = _re.compile(
    r"\b(the\s+scene\s+is|the\s+scene\s+takes\s+place|takes\s+place\s+in|"
    r"set\s+in|location\s+is|environment\s+is|bedroom|bathroom|shower|"
    r"kitchen|living\s+room|street|office|studio|forest|beach|interior|"
    r"exterior)\b",
    _re.IGNORECASE,
)
_H3_PB_AI_SCENARIO_DIRECTOR_SECTION_RE = _re.compile(
    r"(?im)^\s*={3,}\s*(SUBJECT NAME|SUBJECT DESCRIPTION|"
    r"RETENTION FOCUS|SECONDARY SUBJECTS|GLOBAL PROMPT|STYLE PROMPT|"
    r"SOUNDSCAPE PROMPT|MUSIC PROMPT|SHOT SCRIPT|BUILDER SETTINGS|"
    r"GENERATION REPORT)\s*={3,}\s*$"
)
_H3_PB_AI_SCENARIO_DIRECTOR_SECTION_FIELDS = {
    "subject name": "subject_name",
    "subject description": "subject_description",
    "retention focus": "retention_focus",
    "secondary subjects": "secondary_subjects",
    "global prompt": "global_prompt",
    "style prompt": "style_prompt",
    "soundscape prompt": "soundscape_prompt",
    "music prompt": "music_prompt",
    "shot script": "shot_script",
    "builder settings": "builder_settings",
    "generation report": "generation_report",
}


def _h3_pb_external_fingerprint(text):
    clean = _h3_pb_clean_block(text)
    if not clean:
        return ""
    payload = (_H3_PB_EXTERNAL_IMPORT_REVISION + "\0" + clean).encode(
        "utf-8", errors="replace")
    return _hashlib.sha256(payload).hexdigest()


def _h3_pb_external_max_reference(pattern, text):
    values = [_h3_pb_int(match.group(1), 0)
              for match in pattern.finditer(str(text or ""))]
    return max(values or [0])


def _h3_pb_external_subject_count(text):
    values = [_h3_pb_int(match.group(1), 0)
              for match in _H3_PB_EXTERNAL_TAGGED_SUBJECT_RE.finditer(
                  str(text or ""))]
    for match in _H3_PB_EXTERNAL_SUBJECT_RE.finditer(str(text or "")):
        values.append(_h3_pb_int(match.group(1) or match.group(2), 0))
    return max(values or [1])


def _h3_pb_external_source_shots(text):
    clean = _h3_pb_clean_block(text)
    if not clean:
        return []

    try:
        parsed = _h3_pb_parse_shots(clean)
    except Exception:
        parsed = [clean]
    parsed = [_h3_pb_clean_block(item) for item in parsed
              if _h3_pb_clean_block(item)]
    if len(parsed) > 1:
        return parsed

    heading_matches = list(_H3_PB_EXTERNAL_SHOT_HEADING_RE.finditer(clean))
    if not heading_matches:
        return parsed or [clean]

    shots = []
    for index, match in enumerate(heading_matches):
        start = match.end()
        end = (heading_matches[index + 1].start()
               if index + 1 < len(heading_matches) else len(clean))
        chunk = _h3_pb_clean_block(clean[start:end])
        if chunk:
            shots.append(chunk)
    return shots or parsed or [clean]


def _h3_pb_external_structured_sections(text):
    # KursatAs 2026-08-21: section-aware parsing runs before sentence
    # classification so lowercase headers never become attached to the
    # previous sentence and [Shot N] headings cannot discard their preface.
    blocks = {
        "identity": [],
        "description": [],
        "soundscape": [],
        "music": [],
    }
    shots = []
    current_kind = "description"
    current_shot = 0
    current_lines = []
    recognized = False

    def _flush(kind, shot_number, lines):
        clean = _h3_pb_clean_block("\n".join(lines))
        if not clean:
            return
        if kind == "shot":
            shots.append((int(shot_number or len(shots) + 1), clean))
        else:
            blocks[kind].append(clean)

    for raw_line in str(text or "").replace("\r\n", "\n").replace(
            "\r", "\n").split("\n"):
        section_match = _H3_PB_EXTERNAL_SECTION_LINE_RE.match(raw_line)
        if section_match:
            _flush(current_kind, current_shot, current_lines)
            current_lines = []
            current_shot = 0
            recognized = True
            section_name = section_match.group(1).lower()
            if section_name in (
                    "subject_definitions", "summary", "retention_analysis"):
                current_kind = "identity"
            elif section_name == "overall_soundscape":
                current_kind = "soundscape"
            elif section_name == "non_diegetic_music":
                current_kind = "music"
            else:
                current_kind = "description"
            inline_value = _h3_pb_clean_block(section_match.group(2))
            if inline_value:
                current_lines.append(inline_value)
            continue

        shot_match = _H3_PB_EXTERNAL_SHOT_LINE_RE.match(raw_line)
        if shot_match:
            _flush(current_kind, current_shot, current_lines)
            current_lines = []
            recognized = True
            current_kind = "shot"
            current_shot = _h3_pb_int(
                shot_match.group(1) or shot_match.group(2)
                or shot_match.group(3), len(shots) + 1)
            inline_value = _h3_pb_clean_block(shot_match.group(4))
            if inline_value:
                current_lines.append(inline_value)
            continue

        current_lines.append(raw_line)

    _flush(current_kind, current_shot, current_lines)
    if not recognized:
        return None
    return {
        "description": _h3_pb_join_blocks(*blocks["description"]),
        "shots": shots,
        "soundscape": _h3_pb_join_blocks(*blocks["soundscape"]),
        "music": _h3_pb_join_blocks(*blocks["music"]),
    }


def _h3_pb_external_tag_section(text, subject_count, drop_references=False):
    parts = []
    for sentence in _h3_pb_external_sentences(text):
        if drop_references and _h3_pb_external_reference_sentence(sentence):
            continue
        tagged = _h3_pb_external_subject_tags(sentence, subject_count)
        if tagged:
            parts.append(tagged)
    if parts:
        return _h3_pb_clean_block(" ".join(parts))
    if drop_references:
        return ""
    return _h3_pb_external_subject_tags(text, subject_count)


def _h3_pb_external_sentences(text):
    clean = _h3_pb_clean_block(text)
    if not clean:
        return []
    pieces = _re.split(
        r"(?<=[.!?])\s+(?=(?:[\"'(<\[]*[A-Z0-9<]))", clean)
    return [_h3_pb_one_line(piece) for piece in pieces
            if _h3_pb_one_line(piece)]


def _h3_pb_external_reference_sentence(sentence):
    text = str(sentence or "")
    return bool(_H3_PB_EXTERNAL_PICTURE_RE.search(text)
                and _H3_PB_EXTERNAL_REFERENCE_RE.search(text))


def _h3_pb_external_sentence_kind(sentence):
    text = _h3_pb_one_line(sentence)
    if not text:
        return "skip"
    if _h3_pb_external_reference_sentence(text):
        return "reference"
    if _H3_PB_EXTERNAL_SOUND_RE.search(text):
        return "sound"
    if _H3_PB_EXTERNAL_MUSIC_RE.search(text):
        return "music"
    if (_H3_PB_EXTERNAL_STYLE_RE.search(text)
            and not _H3_PB_EXTERNAL_DYNAMIC_ACTION_RE.search(text)):
        return "style"
    if _H3_PB_EXTERNAL_ACTION_RE.search(text):
        return "shot"
    if _H3_PB_EXTERNAL_STYLE_RE.search(text):
        return "style"
    if _H3_PB_EXTERNAL_LOCATION_RE.search(text):
        return "global"
    return "shot"


def _h3_pb_external_subject_tags(text, subject_count):
    value = str(text or "")

    def _subject_replacement(match):
        index = _h3_pb_int(match.group(1) or match.group(2), 1)
        return "<Subject %d>" % max(1, index)

    value = _H3_PB_EXTERNAL_SUBJECT_RE.sub(_subject_replacement, value)
    value = _re.sub(
        r"\b(?:the\s+)?first\s+(?:woman|man|person|subject)\b",
        "<Subject 1>", value, flags=_re.IGNORECASE)
    if subject_count >= 2:
        value = _re.sub(
            r"\b(?:the\s+)?second\s+(?:woman|man|person|subject)\b",
            "<Subject 2>", value, flags=_re.IGNORECASE)
    if subject_count == 2:
        value = _re.sub(
            r"\b(?:both|the\s+two)\s+(?:women|men|people|persons|subjects)\b",
            "<Subject 1> and <Subject 2>", value, flags=_re.IGNORECASE)
    if subject_count == 1:
        value = _re.sub(
            r"\b(?:the\s+|a\s+)?(?:woman|man|person|main\s+subject)\b",
            "<Subject 1>", value, flags=_re.IGNORECASE)
    return _h3_pb_one_line(value)


def _h3_pb_external_append_unique(items, value):
    clean = _h3_pb_one_line(value)
    if not clean:
        return
    key = clean.casefold()
    if all(_h3_pb_one_line(item).casefold() != key for item in items):
        items.append(clean)


def _h3_pb_external_picture_subject_map(text):
    mapping = {}
    pattern = _re.compile(
        r"<\s*Picture\s+(\d+)\s*>[^\n.]{0,220}?"
        r"(?:\(\s*S\s*(\d+)\s*\)|\bS\s*(\d+)\b|"
        r"\bSubject\s*(\d+)\b)",
        _re.IGNORECASE,
    )
    for match in pattern.finditer(str(text or "")):
        picture = _h3_pb_int(match.group(1), 0)
        subject = _h3_pb_int(
            match.group(2) or match.group(3) or match.group(4), 0)
        if picture > 0 and subject > 0:
            mapping[picture] = subject
    return mapping


def _h3_pb_external_reference_groups(mapping, reference_images):
    if reference_images < 2 or not mapping:
        return ""
    sequence = [mapping.get(index) for index in range(1, reference_images + 1)]
    if any(item is None for item in sequence):
        return ""
    if sequence != sorted(sequence) or sequence[0] != 1:
        return ""
    highest = max(sequence)
    counts = [sequence.count(subject) for subject in range(1, highest + 1)]
    if any(count <= 0 for count in counts):
        return ""
    return ",".join(str(count) for count in counts)


def _h3_pb_external_subject_noun(text):
    lowered = str(text or "").lower()
    if _re.search(r"\b(woman|women|female)\b", lowered):
        return "woman"
    if _re.search(r"\b(man|men|male)\b", lowered):
        return "man"
    if _re.search(r"\b(child|boy|girl)\b", lowered):
        return "person"
    return "subject"


def _h3_pb_external_identity_defaults(subject_noun, reference_images):
    if subject_noun == "woman":
        possessive, capital = "her", "Her"
    elif subject_noun == "man":
        possessive, capital = "his", "His"
    else:
        possessive, capital = "their", "Their"

    if reference_images > 0:
        description = (
            "defined by %s exact facial identity, facial structure, facial "
            "features, eyes, nose, mouth, jawline, skin appearance, hair, "
            "hairstyle, and overall visual identity. %s face and identity "
            "must remain unmistakably identical to <Picture 1> throughout "
            "the entire video."
        ) % (possessive, capital)
    else:
        description = (
            "defined by a consistent facial identity, facial structure, "
            "facial features, hair, hairstyle, body proportions, wardrobe "
            "identity, and overall visual appearance. The same identity "
            "remains consistent throughout the entire video."
        )
    retention = (
        "%s exact identity, face, hair, hairstyle, physical proportions, "
        "wardrobe identity, lighting continuity and overall visual "
        "consistency" % possessive
    )
    return description, retention


def _h3_pb_external_secondary_subjects(text, subject_count, picture_map):
    if subject_count < 2:
        return ""
    noun = _h3_pb_external_subject_noun(text)
    lines = []
    for subject_index in range(2, min(subject_count, 8) + 1):
        pictures = [index for index, mapped_subject in picture_map.items()
                    if mapped_subject == subject_index]
        if pictures:
            lines.append(
                "the %s in Picture %d, visually distinct from <Subject 1>."
                % (noun, min(pictures)))
        else:
            lines.append(
                "a distinct secondary %s, visually distinct from "
                "<Subject 1>." % noun)
    return "\n".join(lines)


def _h3_pb_external_reference_role(text, reference_images):
    if reference_images <= 0:
        return "off"
    lowered = str(text or "").lower()
    first_frame = bool(_re.search(r"\bfirst[- ]frame\b", lowered))
    last_frame = bool(_re.search(
        r"\b(?:last|final)[- ]frame\b", lowered))
    identity = bool(_H3_PB_EXTERNAL_REFERENCE_RE.search(lowered))
    if first_frame and identity:
        return "identity + first_frame_anchor"
    if first_frame:
        return "first_frame_anchor"
    if last_frame:
        return "last_frame_anchor"
    if _re.search(r"\b(storyboard|composition\s+reference)\b", lowered):
        return "storyboard_reference"
    if identity:
        return "identity_reference"
    return "off"


def _h3_pb_external_video_role(text, reference_videos):
    if reference_videos <= 0:
        return "video_structure_reference"
    lowered = str(text or "").lower()
    if _re.search(
            r"\bvideo\s+continuation\b|\b(?:timeline|video)\s+is\s+being\s+"
            r"continued\b|\bsource\s+video\b[^.\n]{0,120}\bcontinu",
            lowered):
        return "video_continuation_source"
    if _re.search(
            r"\bvideo\s+editing\b|\bsource\s+video\b[^.\n]{0,120}\bedit",
            lowered):
        return "video_edit_source"
    if _re.search(
            r"\bappearance\s+reference\b|\bvisual\s+appearance\b",
            lowered):
        return "appearance_reference"
    return "video_structure_reference"


def _h3_pb_external_audio_role(text, reference_audios):
    if reference_audios <= 0:
        return "voice_timbre_reference"
    lowered = str(text or "").lower()
    if _re.search(r"\bfully_copy\b|\bfully\s+reused\b", lowered):
        return "audio_full_copy"
    if _re.search(r"\bpartially_copy\b|\bpartially\s+reused\b", lowered):
        return "audio_partial_copy"
    if _re.search(r"\b(?:timing|rhythm|rhythmic)\b", lowered):
        return "rhythm_reference"
    if _re.search(r"\b(?:environmental|spatial)\s+ambience\b", lowered):
        return "ambience_reference"
    return "voice_timbre_reference"


def _h3_pb_external_split_clips(text):
    source = _h3_pb_clean_block(text)
    if not source:
        return []
    if source.startswith("{") or source.startswith("["):
        try:
            data = _json.loads(source)
        except Exception:
            data = None
        if isinstance(data, dict):
            prompts = data.get("prompts")
            if isinstance(prompts, list):
                clips = [_h3_pb_clean_block(item) for item in prompts]
                return [item for item in clips if item]
        elif isinstance(data, list):
            clips = [_h3_pb_clean_block(item) for item in data]
            return [item for item in clips if item]
    clips = [
        _h3_pb_clean_block(item)
        for item in _re.split(r"(?m)^---\s*$", source)
    ]
    return [item for item in clips if item] or [source]


def _h3_pb_ai_scenario_director_sections(text):
    """Parse the labelled output emitted by AI Scenario Director."""
    source = _h3_pb_clean_block(text)
    matches = list(_H3_PB_AI_SCENARIO_DIRECTOR_SECTION_RE.finditer(source))
    if not matches:
        return None
    sections = {}
    for index, match in enumerate(matches):
        title = " ".join(str(match.group(1) or "").lower().split())
        field = _H3_PB_AI_SCENARIO_DIRECTOR_SECTION_FIELDS.get(title)
        if not field:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        sections[field] = _h3_pb_clean_block(source[match.end():end])
    required = {"subject_name", "subject_description", "shot_script"}
    return sections if required.issubset(sections) else None


def _h3_pb_ai_scenario_director_settings(text):
    settings = {}
    for line in str(text or "").splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = _re.sub(r"[^a-z0-9]+", "_", key.strip().lower()).strip("_")
        if key:
            settings[key] = value.strip()
    return settings


def _h3_pb_ai_scenario_director_import(text):
    sections = _h3_pb_ai_scenario_director_sections(text)
    if sections is None:
        return None
    settings = _h3_pb_ai_scenario_director_settings(
        sections.get("builder_settings", ""))
    shot_script = sections.get("shot_script", "")
    clips = _h3_pb_external_split_clips(shot_script)

    def setting(name, fallback=""):
        value = str(settings.get(name, fallback) or "").strip()
        return ("" if value.casefold() in {
            "(blank)", "blank", "none", "n/a",
        } else value)

    def section(name, fallback="", keep_na=False):
        value = str(sections.get(name, fallback) or "").strip()
        if not keep_na and value.casefold() in {"n/a", "none", "(blank)"}:
            return ""
        return value

    reference_images = max(
        _h3_pb_int(setting("reference_images", 0), 0),
        _h3_pb_external_max_reference(_H3_PB_EXTERNAL_PICTURE_RE, text),
    )
    reference_videos = max(
        _h3_pb_int(setting("reference_videos", 0), 0),
        _h3_pb_external_max_reference(_H3_PB_EXTERNAL_VIDEO_RE, text),
    )
    reference_audios = max(
        _h3_pb_int(setting("reference_audios", 0), 0),
        _h3_pb_external_max_reference(_H3_PB_EXTERNAL_AUDIO_RE, text),
    )
    return {
        "subject_name": section("subject_name"),
        "subject_description": section("subject_description"),
        "retention_focus": section("retention_focus"),
        "secondary_subjects": section("secondary_subjects"),
        "global_prompt": section("global_prompt"),
        "style_prompt": section("style_prompt"),
        "soundscape_prompt": section("soundscape_prompt"),
        "music_prompt": section("music_prompt", "N/A", keep_na=True),
        "shot_script": shot_script,
        "identity_mode": setting(
            "identity_mode", "subject_definitions + retention_analysis"),
        "reference_images": reference_images,
        "reference_image_groups": setting("reference_image_groups", ""),
        "reference_image_role": setting(
            "reference_image_role",
            "identity_reference" if reference_images else "off"),
        "reference_videos": reference_videos,
        "reference_audios": reference_audios,
        "global_placement": "every_shot",
        "style_preset": _H3_PB_OFF,
        "shot_template": _H3_PB_OFF,
        "camera_preset": _H3_PB_OFF,
        "shot_count": _h3_pb_int(
            setting("shot_count", len(clips)), len(clips)),
        "speech_policy": "auto",
        "prompt_contract": setting("prompt_contract", "full_reference"),
        "task_mode": setting("task_mode", "auto"),
        "reference_video_role": setting(
            "reference_video_role", "video_structure_reference"),
        "reference_video_audio_role": setting(
            "reference_video_audio_role", "voice_timbre_reference"),
        # AI Scenario Director already supplies editable fields. Do not retain
        # the labelled authoring block as a compiled-prompt override.
        "external_prompt_import_payload": "",
        "external_prompt_import_message": (
            "AI Scenario Director output imported into editable Prompt Builder "
            "fields. Review the fields, then Run again to render."),
    }


def _h3_pb_external_snapshot(state):
    values = {
        key: state.get(key)
        for key in _H3_PB_EXTERNAL_SNAPSHOT_FIELDS
    }
    encoded = _json.dumps(
        values, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), default=str).encode(
            "utf-8", errors="replace")
    return _hashlib.sha256(encoded).hexdigest()


def _h3_pb_external_parser_errors(parsed):
    allowed = {
        "legacy_section_in_final_prompt",
        "text_outside_sections",
    }
    if (parsed.contract == _H3PromptContract.UNKNOWN
            and parsed.legacy_sections and not parsed.sections):
        allowed.add("unknown_prompt_contract")
    return [
        issue for issue in parsed.issues
        if issue.level == _H3PromptIssueLevel.ERROR
        and issue.code not in allowed
    ]


def _h3_pb_external_base_description(description, imported_context):
    body = _h3_pb_clean_block(description)
    context = _h3_pb_clean_block(imported_context)
    shot_match = _re.search(r"\[\s*Shot\s*1\s*]", body, _re.IGNORECASE)
    if shot_match:
        tail = body[shot_match.end():].strip()
        merged = _h3_pb_join_blocks(context, tail)
        return body[:shot_match.end()] + ((" " + merged) if merged else "")
    merged = _h3_pb_join_blocks(context, body) or "N/A"
    return "[Shot 1] " + merged


def _h3_pb_external_parsed_clip(raw_text):
    parsed = _h3_parse_prompt(raw_text)
    parser_errors = _h3_pb_external_parser_errors(parsed)
    legacy_text = _h3_pb_join_blocks(
        parsed.preamble, *parsed.legacy_sections.values())
    try:
        if parsed.contract == _H3PromptContract.BASE and not parser_errors:
            sections = parsed.sections
            if tuple(sections) != _H3_BASE_SECTION_ORDER:
                return None
            description = _h3_pb_external_base_description(
                sections.get("integrated_multimodal_description", ""),
                legacy_text)
            soundscape = sections.get("overall_soundscape", "")
            music = sections.get("non_diegetic_music", "")
            task_mode = parsed.task_mode or _H3BaseTaskMode.T2VA
            duration = (parsed.alignment.duration_seconds
                        if parsed.alignment else None)
            canonical = _h3_compile_base_prompt(
                task_mode, description, soundscape, music,
                duration_seconds=duration,
                complete_silence=soundscape.strip().casefold() == "n/a")
            alignment = None
            if parsed.alignment is not None:
                alignment = {
                    "mode": parsed.alignment.mode.value,
                    "text": parsed.alignment.text,
                    "duration_seconds": parsed.alignment.duration_seconds,
                    "final_shot": parsed.alignment.final_shot,
                }
            return {
                "raw_text": raw_text,
                "canonical_text": canonical,
                "contract": parsed.contract.value,
                "task_mode": task_mode.value,
                "alignment": alignment,
                "sections": dict(sections),
                "legacy_sections": dict(parsed.legacy_sections),
                "preamble": parsed.preamble,
                "description": description,
                "soundscape": soundscape,
                "music": music,
                "warnings": ([
                    "legacy global_context content was moved into the base "
                    "description without preserving the legacy header."
                ] if parsed.legacy_sections else []),
            }
        if (parsed.contract == _H3PromptContract.FULL_REFERENCE
                and not parser_errors):
            sections = parsed.sections
            if tuple(sections) != _H3_FULL_SECTION_ORDER:
                return None
            description = _h3_pb_join_blocks(
                legacy_text, sections.get("detailed_description", ""))
            soundscape = sections.get("overall_soundscape", "")
            music = sections.get("non_diegetic_music", "")
            canonical = _h3_compile_full_reference_prompt(
                sections.get("subject_definitions", ""),
                sections.get("summary", ""),
                sections.get("retention_analysis", ""),
                description,
                soundscape,
                music,
                complete_silence=soundscape.strip().casefold() == "n/a")
            return {
                "raw_text": raw_text,
                "canonical_text": canonical,
                "contract": parsed.contract.value,
                "task_mode": None,
                "alignment": None,
                "sections": dict(sections),
                "legacy_sections": dict(parsed.legacy_sections),
                "preamble": parsed.preamble,
                "description": description,
                "soundscape": soundscape,
                "music": music,
                "warnings": ([
                    "legacy global_context content was moved into "
                    "detailed_description without preserving the legacy header."
                ] if parsed.legacy_sections else []),
            }
        if (parsed.contract == _H3PromptContract.UNKNOWN
                and parsed.legacy_sections and not parsed.sections
                and not parser_errors):
            description = _h3_pb_external_base_description("", legacy_text)
            canonical = _h3_compile_base_prompt(
                _H3BaseTaskMode.T2VA, description, "N/A", "N/A",
                complete_silence=True)
            return {
                "raw_text": raw_text,
                "canonical_text": canonical,
                "contract": _H3PromptContract.BASE.value,
                "task_mode": _H3BaseTaskMode.T2VA.value,
                "alignment": None,
                "sections": {
                    "integrated_multimodal_description": description,
                    "overall_soundscape": "N/A",
                    "non_diegetic_music": "N/A",
                },
                "legacy_sections": dict(parsed.legacy_sections),
                "preamble": parsed.preamble,
                "description": description,
                "soundscape": "N/A",
                "music": "N/A",
                "warnings": [
                    "legacy global_context content was migrated into a base "
                    "description; the legacy header was removed."
                ],
            }
    except _H3PromptContractError:
        return None
    return None


def _h3_pb_external_common_value(records, key, fallback=""):
    values = [record.get(key, fallback) for record in records]
    if values and all(value == values[0] for value in values):
        return values[0]
    return values[0] if values else fallback


def _h3_pb_import_external_prompt(text):
    raw_source = str(text or "")
    source = _h3_pb_clean_block(raw_source)
    ai_scenario_director_state = _h3_pb_ai_scenario_director_import(source)
    if ai_scenario_director_state is not None:
        return ai_scenario_director_state
    source_clips = _h3_pb_external_split_clips(source)
    parsed_records = [
        _h3_pb_external_parsed_clip(clip)
        for clip in source_clips
    ]
    known_records = [record for record in parsed_records if record is not None]
    contracts = {
        str(record.get("contract") or "")
        for record in known_records
    }
    known_format = (
        bool(source_clips)
        and len(known_records) == len(source_clips)
        and len(contracts) == 1
    )

    reference_images = _h3_pb_external_max_reference(
        _H3_PB_EXTERNAL_PICTURE_RE, source)
    reference_videos = _h3_pb_external_max_reference(
        _H3_PB_EXTERNAL_VIDEO_RE, source)
    reference_audios = _h3_pb_external_max_reference(
        _H3_PB_EXTERNAL_AUDIO_RE, source)
    subject_count = _h3_pb_external_subject_count(source)
    picture_map = _h3_pb_external_picture_subject_map(source)
    subject_noun = _h3_pb_external_subject_noun(source)
    subject_description, retention_focus = _h3_pb_external_identity_defaults(
        subject_noun, reference_images)
    if reference_images:
        subject_name = "the %s in Picture 1" % subject_noun
    elif subject_noun != "subject":
        subject_name = "the main %s" % subject_noun
    else:
        subject_name = "the main subject"

    warnings = []
    if known_format:
        contract = next(iter(contracts))
        records = known_records
        canonical_clips = [record["canonical_text"] for record in records]
        script = _h3_pb_script_from_shots(canonical_clips)
        shot_script = _h3_pb_script_from_shots(
            [record["description"] for record in records])
        soundscape = _h3_pb_external_common_value(
            records, "soundscape", "")
        music = _h3_pb_external_common_value(records, "music", "")
        if any(record.get("soundscape", "") != soundscape
               for record in records[1:]):
            warnings.append(
                "Per-clip soundscape values differ and remain losslessly "
                "preserved in the structured import payload.")
        if any(record.get("music", "") != music
               for record in records[1:]):
            warnings.append(
                "Per-clip music values differ and remain losslessly preserved "
                "in the structured import payload.")
        for record in records:
            warnings.extend(record.get("warnings") or [])
        if contract == _H3PromptContract.BASE.value:
            task_modes = [record.get("task_mode") for record in records]
            task_mode = (task_modes[0]
                         if task_modes and all(
                             item == task_modes[0] for item in task_modes)
                         else "auto")
            identity_mode = "off"
            shot_template = "H3 base sections"
            global_text = ""
        else:
            task_mode = "auto"
            identity_mode = "subject_definitions + retention_analysis"
            shot_template = "H3 reference sections"
            first_sections_value = records[0].get("sections")
            first_sections = (
                first_sections_value
                if isinstance(first_sections_value, dict) else {})
            global_text = _h3_pb_join_blocks(
                first_sections.get("subject_definitions", ""),
                first_sections.get("summary", ""),
                first_sections.get("retention_analysis", ""))
    else:
        contract = _H3PromptContract.UNKNOWN.value
        records = [
            {
                "raw_text": clip,
                "canonical_text": clip,
                "contract": _H3PromptContract.UNKNOWN.value,
                "task_mode": None,
                "alignment": None,
                "sections": {},
                "legacy_sections": {},
                "preamble": clip,
                "description": clip,
                "soundscape": "",
                "music": "",
                "warnings": [],
            }
            for clip in source_clips
        ]
        script = raw_source
        shot_script = raw_source
        soundscape = ""
        music = ""
        task_mode = "auto"
        identity_mode = "off"
        shot_template = _H3_PB_OFF
        global_text = ""
        warnings.append(
            "Unknown or structurally invalid prompt format was preserved "
            "verbatim. No destructive field rewrite was applied.")

    reference_image_role = _h3_pb_external_reference_role(
        source, reference_images)
    if (known_format and contract == _H3PromptContract.FULL_REFERENCE.value
            and reference_images > 0 and reference_image_role == "off"):
        reference_image_role = "identity_reference"
    state = {
        "subject_name": subject_name,
        "subject_description": subject_description,
        "retention_focus": retention_focus,
        "identity_mode": identity_mode,
        "reference_images": reference_images,
        "reference_image_groups": _h3_pb_external_reference_groups(
            picture_map, reference_images),
        "reference_image_role": reference_image_role,
        "reference_videos": reference_videos,
        "reference_audios": reference_audios,
        "global_placement": "every_shot",
        "style_preset": _H3_PB_OFF,
        "shot_template": shot_template,
        "camera_preset": _H3_PB_OFF,
        "shot_count": len(source_clips),
        "speech_policy": "auto",
        "secondary_subjects": _h3_pb_external_secondary_subjects(
            source, subject_count, picture_map),
        "global_prompt": "",
        "style_prompt": "",
        "soundscape_prompt": soundscape,
        "music_prompt": music,
        "shot_script": shot_script,
        "prompt_contract": (contract if known_format else "auto"),
        "task_mode": task_mode,
        "reference_video_role": _h3_pb_external_video_role(
            source, reference_videos),
        "reference_video_audio_role": _h3_pb_external_audio_role(
            source, reference_audios),
    }
    deduplicated_warnings = []
    for warning in warnings:
        if warning and warning not in deduplicated_warnings:
            deduplicated_warnings.append(warning)
    payload = {
        "schema": _H3_PB_EXTERNAL_PAYLOAD_SCHEMA,
        "revision": _H3_PB_EXTERNAL_IMPORT_REVISION,
        "format": (contract if known_format else "unknown_raw"),
        "contract": contract,
        "clips": records,
        "script": script,
        "global_text": global_text,
        "warnings": deduplicated_warnings,
        "editable_snapshot": _h3_pb_external_snapshot(state),
    }
    state["external_prompt_import_payload"] = _json.dumps(
        payload, ensure_ascii=False,
        separators=(",", ":"), default=str)
    state["external_prompt_import_message"] = (
        " ".join(deduplicated_warnings)
        if deduplicated_warnings
        else "External prompt parsed into a lossless structured Builder state."
    )
    return state


def _h3_pb_resolve_external_prompt_payload(payload_text, current_state):
    try:
        payload = _json.loads(str(payload_text or ""))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("schema") != _H3_PB_EXTERNAL_PAYLOAD_SCHEMA:
        return None
    if str(payload.get("revision") or "") != _H3_PB_EXTERNAL_IMPORT_REVISION:
        return None
    if payload.get("editable_snapshot") != _h3_pb_external_snapshot(
            current_state if isinstance(current_state, dict) else {}):
        return None
    clips = payload.get("clips")
    script = payload.get("script")
    if not isinstance(clips, list) or not isinstance(script, str):
        return None
    if not all(isinstance(item, dict) for item in clips):
        return None
    return payload


def external_prompt_fingerprint(text):
    """Return a parser-revision-aware fingerprint for one-shot imports."""
    return _h3_pb_external_fingerprint(text)


def import_external_prompt(text):
    """Convert external prompt text into editable Prompt Builder state."""
    return _h3_pb_import_external_prompt(text)


def resolve_imported_prompt(payload_text, current_state):
    """Restore a lossless import while its editable Builder fields match."""
    return _h3_pb_resolve_external_prompt_payload(payload_text, current_state)


__all__ = [
    "external_prompt_fingerprint",
    "import_external_prompt",
    "resolve_imported_prompt",
]

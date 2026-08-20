# -*- coding: utf-8 -*-
"""External prompt parsing for Multishot Advance Prompt Builder."""

import hashlib as _hashlib
import json as _json
import re as _re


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


_H3_PB_EXTERNAL_IMPORT_REVISION = "4"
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
    identity = bool(_H3_PB_EXTERNAL_REFERENCE_RE.search(lowered))
    if first_frame and identity:
        return "identity + first_frame_anchor"
    if first_frame:
        return "first_frame_anchor"
    if _re.search(r"\b(storyboard|composition\s+reference)\b", lowered):
        return "storyboard_reference"
    if identity:
        return "identity_reference"
    return "off"


def _h3_pb_import_external_prompt(text):
    # KursatAs 2026-08-21: external prompts are decomposed into editable
    # Prompt Builder fields. This is formatting/classification only; source
    # content is neither filtered nor silently rewritten for policy reasons.
    source = _h3_pb_clean_block(text)
    reference_images = _h3_pb_external_max_reference(
        _H3_PB_EXTERNAL_PICTURE_RE, source)
    reference_videos = _h3_pb_external_max_reference(
        _H3_PB_EXTERNAL_VIDEO_RE, source)
    reference_audios = _h3_pb_external_max_reference(
        _H3_PB_EXTERNAL_AUDIO_RE, source)
    subject_count = _h3_pb_external_subject_count(source)
    picture_map = _h3_pb_external_picture_subject_map(source)
    subject_noun = _h3_pb_external_subject_noun(source)

    global_parts = []
    style_parts = []
    sound_parts = []
    music_parts = []
    shot_blocks = []

    structured = _h3_pb_external_structured_sections(source)
    if structured and structured["shots"]:
        # The leading integrated description is shared sequence context. Each
        # explicit [Shot N] body remains intact instead of being reclassified
        # sentence by sentence, so shot-local lighting/action cannot migrate
        # into another Prompt Builder field.
        overview = _h3_pb_external_tag_section(
            structured["description"], subject_count, drop_references=True)
        if overview:
            global_parts.append(overview)
        for _shot_number, shot_text in structured["shots"]:
            tagged_shot = _h3_pb_external_tag_section(
                shot_text, subject_count, drop_references=True)
            if tagged_shot:
                shot_blocks.append(tagged_shot)
        soundscape = _h3_pb_external_tag_section(
            structured["soundscape"], subject_count)
        music = _h3_pb_external_tag_section(
            structured["music"], subject_count)
        if soundscape:
            sound_parts.append(soundscape)
        if music:
            music_parts.append(music)
    else:
        natural_source = (structured["description"]
                          if structured else source)
        for source_shot in _h3_pb_external_source_shots(natural_source):
            current_shot = []
            fallback_parts = []
            for sentence in _h3_pb_external_sentences(source_shot):
                kind = _h3_pb_external_sentence_kind(sentence)
                if kind == "reference":
                    continue
                tagged = _h3_pb_external_subject_tags(
                    sentence, subject_count)
                _h3_pb_external_append_unique(fallback_parts, tagged)
                if kind == "global":
                    _h3_pb_external_append_unique(global_parts, tagged)
                elif kind == "style":
                    _h3_pb_external_append_unique(style_parts, tagged)
                elif kind == "sound":
                    _h3_pb_external_append_unique(sound_parts, tagged)
                elif kind == "music":
                    _h3_pb_external_append_unique(music_parts, tagged)
                elif kind == "shot":
                    _h3_pb_external_append_unique(current_shot, tagged)
            if not current_shot:
                current_shot = fallback_parts
            shot_text = _h3_pb_clean_block(" ".join(current_shot))
            if shot_text:
                shot_blocks.append(shot_text)

        if structured:
            soundscape = _h3_pb_external_tag_section(
                structured["soundscape"], subject_count)
            music = _h3_pb_external_tag_section(
                structured["music"], subject_count)
            if soundscape:
                sound_parts = [soundscape]
            if music:
                music_parts = [music]

    if not shot_blocks:
        fallback = (structured["description"] if structured else source)
        shot_blocks = [_h3_pb_external_tag_section(fallback, subject_count)]

    if reference_images:
        subject_name = "the %s in Picture 1" % subject_noun
    elif subject_noun != "subject":
        subject_name = "the main %s" % subject_noun
    else:
        subject_name = "the main subject"
    subject_description, retention_focus = _h3_pb_external_identity_defaults(
        subject_noun, reference_images)

    state = {
        "subject_name": subject_name,
        "subject_description": subject_description,
        "retention_focus": retention_focus,
        "identity_mode": "subject_definitions + retention_analysis",
        "reference_images": reference_images,
        "reference_image_groups": _h3_pb_external_reference_groups(
            picture_map, reference_images),
        "reference_image_role": _h3_pb_external_reference_role(
            source, reference_images),
        "reference_videos": reference_videos,
        "reference_audios": reference_audios,
        "global_placement": "every_shot",
        "style_preset": _H3_PB_OFF,
        "shot_template": ("H3 base sections"
                          if structured else _H3_PB_OFF),
        "camera_preset": _H3_PB_OFF,
        "shot_count": len(shot_blocks),
        "speech_policy": "auto",
        "secondary_subjects": _h3_pb_external_secondary_subjects(
            source, subject_count, picture_map),
        "global_prompt": "\n\n".join(global_parts),
        "style_prompt": "\n\n".join(style_parts),
        "soundscape_prompt": "\n\n".join(sound_parts),
        "music_prompt": "\n\n".join(music_parts),
        "shot_script": _h3_pb_script_from_shots(shot_blocks),
    }
    return state


def external_prompt_fingerprint(text):
    """Return a parser-revision-aware fingerprint for one-shot imports."""
    return _h3_pb_external_fingerprint(text)


def import_external_prompt(text):
    """Convert external prompt text into editable Prompt Builder state."""
    return _h3_pb_import_external_prompt(text)


__all__ = ["external_prompt_fingerprint", "import_external_prompt"]

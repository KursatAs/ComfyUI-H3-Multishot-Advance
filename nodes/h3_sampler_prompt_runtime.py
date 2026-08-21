"""Runtime adaptation from sampler inputs to canonical H3 prompt contracts."""

from __future__ import annotations

import re
from dataclasses import dataclass

try:
    from .h3_prompt_contract import (
        BaseTaskMode,
        H3PromptContractError,
        ParsedPrompt,
        PromptContract,
        PromptIssue,
        ReferenceKind,
        ReferenceRegistry,
        ReferenceRole,
        compile_base_prompt,
        compile_full_reference_prompt,
        parse_prompt,
        validate_prompt_registry,
    )
    from .h3_prompting import _parse_ref_groups
    from .h3_speech_guard import (
        h3_apply_silent_description_policy,
        h3_apply_silent_soundscape_policy,
        h3_silent_soundscape_policy,
    )
except ImportError:
    from h3_prompt_contract import (
        BaseTaskMode,
        H3PromptContractError,
        ParsedPrompt,
        PromptContract,
        PromptIssue,
        ReferenceKind,
        ReferenceRegistry,
        ReferenceRole,
        compile_base_prompt,
        compile_full_reference_prompt,
        parse_prompt,
        validate_prompt_registry,
    )
    from h3_prompting import _parse_ref_groups
    from h3_speech_guard import (
        h3_apply_silent_description_policy,
        h3_apply_silent_soundscape_policy,
        h3_silent_soundscape_policy,
    )


_SHOT_RE = re.compile(r"\[Shot\s+([1-9]\d*)]", re.IGNORECASE)
_LABEL_RE = re.compile(
    r"<(Subject|Picture|Video|Audio)\s+([1-9]\d*)>", re.IGNORECASE)
_LEADING_LABEL_RE = re.compile(
    r"^\s*<(Subject|Picture|Video|Audio)\s+([1-9]\d*)>", re.IGNORECASE)
_TASK_PREFIX_RE = re.compile(r"^\s*\[([^]]+)]\s*")
_FATAL_PARSER_CODES = frozenset((
    "mixed_prompt_contract",
    "duplicate_section",
    "noncanonical_alignment",
))


@dataclass(frozen=True)
class H3EffectivePrompt:
    text: str
    contract: PromptContract
    task_mode: BaseTaskMode | None
    registry_labels: tuple[str, ...]
    warnings: tuple[PromptIssue, ...]


def _label_key(kind: str, index: str | int) -> str:
    return f"<{str(kind).capitalize()} {int(index)}>"


def _all_labels(text: str) -> set[str]:
    return {
        _label_key(match.group(1), match.group(2))
        for match in _LABEL_RE.finditer(str(text or ""))
    }


def _leading_labels(text: str) -> set[str]:
    labels = set()
    for line in str(text or "").splitlines():
        match = _LEADING_LABEL_RE.match(line)
        if match:
            labels.add(_label_key(match.group(1), match.group(2)))
    return labels


def _raise_fatal_parser_issue(parsed: ParsedPrompt) -> None:
    fatal = [issue for issue in parsed.issues
             if issue.code in _FATAL_PARSER_CODES]
    if fatal:
        raise H3PromptContractError(
            "runtime_prompt_parse_failed",
            "; ".join(f"{issue.code}: {issue.message}" for issue in fatal),
        )


def _normalize_shots(description: str, base_contract: bool) -> str:
    text = str(description or "").strip()
    if not text:
        raise H3PromptContractError(
            "empty_runtime_description", "The shot description cannot be empty.")
    matches = list(_SHOT_RE.finditer(text))
    if not matches:
        return "[Shot 1] " + text
    first = matches[0]
    if int(first.group(1)) != 1:
        if len(matches) != 1:
            raise H3PromptContractError(
                "independent_shot_numbering",
                "An independent target clip with internal cuts must begin at [Shot 1].",
            )
        text = text[:first.start()] + "[Shot 1]" + text[first.end():]
        matches = list(_SHOT_RE.finditer(text))
        first = matches[0]
    if base_contract and text[:first.start()].strip():
        preamble = text[:first.start()].strip()
        remainder = text[first.end():].strip()
        return "[Shot 1] " + preamble + ("\n\n" + remainder if remainder else "")
    return text


def _default_soundscape(speech_active: bool) -> str:
    if speech_active:
        return (
            "Natural synchronized ambience, action sounds, and the explicitly "
            "described foreground dialogue accompany the target video."
        )
    return h3_silent_soundscape_policy()


def _apply_speech_policy(description: str, speech_active: bool) -> str:
    if speech_active:
        return description
    return h3_apply_silent_description_policy(description)


def _apply_soundscape_policy(soundscape: str, speech_active: bool) -> str:
    if speech_active:
        return soundscape
    return h3_apply_silent_soundscape_policy(soundscape)


def _unstructured_description(raw_prompt: str, parsed: ParsedPrompt) -> str:
    parts = []
    if parsed.preamble:
        parts.append(parsed.preamble)
    parts.extend(value for value in parsed.legacy_sections.values() if value)
    if not parts:
        parts.append(str(raw_prompt or "").strip())
    return "\n\n".join(part for part in parts if part).strip()


def _base_source_sections(raw_prompt: str, parsed: ParsedPrompt) -> tuple[str, str, str]:
    if parsed.contract == PromptContract.FULL_REFERENCE:
        raise H3PromptContractError(
            "full_reference_without_runtime_items",
            "A full-reference prompt cannot run without matching runtime references.",
        )
    if parsed.contract == PromptContract.BASE:
        return (
            parsed.sections.get("integrated_multimodal_description", ""),
            parsed.sections.get("overall_soundscape", ""),
            parsed.sections.get("non_diegetic_music", "N/A"),
        )
    return _unstructured_description(raw_prompt, parsed), "", "N/A"


def _binding_definition(binding) -> str:
    label = binding.label
    role = binding.role
    if role == ReferenceRole.CONCRETE_FIRST_FRAME:
        return f"{label} is the concrete first-frame reference for [Shot 1]."
    if role == ReferenceRole.CONCRETE_LAST_FRAME:
        return f"{label} is the concrete final-frame reference for the target video."
    if role == ReferenceRole.CONCRETE_KEYFRAME:
        return f"{label} is a concrete internal keyframe reference for the target video."
    if role == ReferenceRole.STORYBOARD_REFERENCE:
        return f"{label} is a storyboard and composition reference for the target video."
    if role == ReferenceRole.VIDEO_STRUCTURE_REFERENCE:
        return (
            f"{label} is a visual structure reference for scene continuity, "
            "framing, lighting, and camera language."
        )
    if role == ReferenceRole.VIDEO_EDIT_SOURCE:
        return f"{label} is the source video whose content is being edited."
    if role == ReferenceRole.VIDEO_CONTINUATION_SOURCE:
        return f"{label} is the source video whose timeline is being continued."
    if role == ReferenceRole.AUDIO_FULL_COPY:
        return f"{label} is the source audio track to be fully reused."
    if role == ReferenceRole.AUDIO_PARTIAL_COPY:
        return f"{label} is the source audio track to be partially reused."
    if role == ReferenceRole.AUDIO_REFERENCE:
        return f"{label} is a voice-timbre or environmental audio reference."
    if role == ReferenceRole.AUDIO_WEAK_REFERENCE:
        return f"{label} is a weak audio-style reference."
    if role == ReferenceRole.VOICE_TIMBRE_REFERENCE:
        return f"{label} is a voice-timbre reference for explicit spoken performance."
    if role == ReferenceRole.AMBIENCE_REFERENCE:
        return f"{label} is an environmental ambience reference for the target soundtrack."
    if role == ReferenceRole.RHYTHM_REFERENCE:
        return f"{label} is a timing and rhythm reference for the target soundtrack."
    return f"{label} is reference material for the target video."


def _binding_retention(binding) -> str:
    label = binding.label
    marker = binding.retention_marker
    if binding.role == ReferenceRole.VOICE_TIMBRE_REFERENCE:
        detail = "its speaker timbre guides explicitly requested spoken performance."
    elif binding.role == ReferenceRole.AMBIENCE_REFERENCE:
        detail = "its environmental texture and spatial ambience guide the target audio."
    elif binding.role == ReferenceRole.RHYTHM_REFERENCE:
        detail = "its timing and rhythmic character weakly guide the target audio."
    elif binding.kind == ReferenceKind.AUDIO:
        detail = "its intended sound, ambience, or voice characteristics guide the target audio."
    elif binding.role in (
            ReferenceRole.CONCRETE_FIRST_FRAME,
            ReferenceRole.CONCRETE_LAST_FRAME,
            ReferenceRole.CONCRETE_KEYFRAME):
        detail = "its concrete composition and visible state are preserved at the bound keyframe."
    elif binding.kind == ReferenceKind.VIDEO:
        detail = "its role-specific scene, camera, or timeline properties guide the target video."
    else:
        detail = "its role-specific visual properties guide the target video."
    return f"{label}: {marker} - {detail}"


def _identity_subject_lines(registry: ReferenceRegistry,
                            reference_subjects: str) -> list[str]:
    identity = [
        binding for binding in registry.bindings
        if binding.role in (
            ReferenceRole.IDENTITY_SOURCE,
            ReferenceRole.APPEARANCE_REFERENCE)
    ]
    picture_identity = [
        binding for binding in identity
        if binding.kind == ReferenceKind.PICTURE
    ]
    groups = _parse_ref_groups(reference_subjects, len(picture_identity))
    subject_groups = list(groups or [1] * len(picture_identity))
    grouped: dict[int, list[str]] = {}
    for binding, subject_index in zip(picture_identity, subject_groups):
        grouped.setdefault(subject_index, []).append(binding.label)
    video_identity = [
        binding.label for binding in identity
        if binding.kind == ReferenceKind.VIDEO
    ]
    if video_identity:
        grouped.setdefault(1, []).extend(video_identity)
    if not grouped:
        return ["<Subject 1> is the primary visible subject in the target video."]
    lines = []
    for subject_index in range(1, max(grouped) + 1):
        labels = grouped.get(subject_index, [])
        if labels:
            source_text = ", ".join(labels)
            lines.append(
                f"<Subject {subject_index}> is the distinct person whose visual "
                f"identity and appearance are supplied by {source_text}."
            )
        else:
            lines.append(
                f"<Subject {subject_index}> is a distinct person appearing in "
                "the target video."
            )
    return lines


def _merge_registry_sections(registry: ReferenceRegistry,
                             subject_definitions: str,
                             summary: str,
                             retention_analysis: str,
                             reference_subjects: str) -> tuple[str, str, str]:
    binding_by_label = {binding.label: binding for binding in registry.bindings}
    runtime_labels = set(binding_by_label)
    definition_lines = [
        line for line in str(subject_definitions or "").strip().splitlines()
        if line.strip() and not any(
            line.lstrip().startswith(label) for label in runtime_labels)
    ]
    definition_text = "\n".join(definition_lines)
    available = _all_labels(definition_text)
    subject_lines = _identity_subject_lines(registry, reference_subjects)
    if "<Subject 1>" not in available:
        definition_lines = subject_lines + definition_lines
        definition_text = "\n".join(definition_lines)
        available = _all_labels(definition_text)

    source_only = [
        binding for binding in registry.bindings
        if not binding.standalone_definition and binding.label not in available
    ]
    if source_only:
        labels = ", ".join(binding.label for binding in source_only)
        definition_lines.append(
            "The identity and appearance of <Subject 1> are additionally "
            f"supplied by {labels}."
        )
        available.update(binding.label for binding in source_only)

    tracked = _leading_labels("\n".join(definition_lines))
    for binding in registry.bindings:
        if binding.standalone_definition and binding.label not in tracked:
            definition_lines.append(_binding_definition(binding))
            available.add(binding.label)

    definition_text = "\n".join(definition_lines).strip()
    retention_lines = [
        line for line in str(retention_analysis or "").strip().splitlines()
        if line.strip() and not any(
            line.lstrip().startswith(label) for label in runtime_labels)
    ]
    retained = _leading_labels("\n".join(retention_lines))
    for label in sorted(_leading_labels(definition_text)):
        if label in retained:
            continue
        binding = binding_by_label.get(label)
        if binding is not None:
            retention_lines.append(_binding_retention(binding))
        elif label.startswith("<Subject "):
            retention_lines.append(
                f"{label} (appears in [Shot 1]): fully_preserved - {label} "
                "retains the same distinct identity and visual appearance."
            )

    match = _TASK_PREFIX_RE.match(str(summary or ""))
    summary_body = str(summary or "").strip()
    if match:
        summary_body = summary_body[match.end():].strip()
    prefix = registry.task_type_prefix()
    if not summary_body:
        labels = ", ".join(registry.labels())
        summary_body = (
            "The target video is one continuous H3 shot whose declared "
            f"reference roles are supplied by {labels}."
        )
    return (
        definition_text,
        prefix + " " + summary_body,
        "\n".join(retention_lines).strip(),
    )


def _full_source_sections(raw_prompt: str, parsed: ParsedPrompt) -> dict[str, str]:
    if parsed.contract == PromptContract.FULL_REFERENCE:
        sections = dict(parsed.sections)
        legacy = "\n\n".join(parsed.legacy_sections.values()).strip()
        if legacy:
            current = sections.get("detailed_description", "")
            sections["detailed_description"] = "\n\n".join(
                part for part in (legacy, current) if part)
        return sections
    if parsed.contract == PromptContract.BASE:
        return {
            "detailed_description": parsed.sections.get(
                "integrated_multimodal_description", ""),
            "overall_soundscape": parsed.sections.get("overall_soundscape", ""),
            "non_diegetic_music": parsed.sections.get(
                "non_diegetic_music", "N/A"),
        }
    return {"detailed_description": _unstructured_description(raw_prompt, parsed)}


def h3_compile_effective_prompt(
        raw_prompt: str,
        registry: ReferenceRegistry,
        *,
        base_mode: BaseTaskMode | None,
        duration_seconds: float,
        reference_subjects: str = "",
        speech_active: bool = True) -> H3EffectivePrompt:
    """Compile the final prompt only after runtime tensors and refs are known."""
    parsed = parse_prompt(raw_prompt)
    _raise_fatal_parser_issue(parsed)
    if registry.item_count:
        if parsed.alignment is not None:
            raise H3PromptContractError(
                "base_alignment_in_full_reference",
                "Full-reference prompts cannot use the base images= alignment preamble.",
            )
        sections = _full_source_sections(raw_prompt, parsed)
        description = _normalize_shots(
            sections.get("detailed_description", ""), base_contract=False)
        description = _apply_speech_policy(description, speech_active)
        subject_definitions, summary, retention_analysis = (
            _merge_registry_sections(
                registry,
                sections.get("subject_definitions", ""),
                sections.get("summary", ""),
                sections.get("retention_analysis", ""),
                reference_subjects,
            )
        )
        soundscape = sections.get("overall_soundscape", "").strip()
        soundscape = soundscape or _default_soundscape(speech_active)
        soundscape = _apply_soundscape_policy(soundscape, speech_active)
        music = sections.get("non_diegetic_music", "").strip() or "N/A"
        prompt = compile_full_reference_prompt(
            subject_definitions,
            summary,
            retention_analysis,
            description,
            soundscape,
            music,
            complete_silence=soundscape.casefold() == "n/a",
        )
        final = parse_prompt(prompt)
        validate_prompt_registry(final, registry)
        return H3EffectivePrompt(
            prompt,
            PromptContract.FULL_REFERENCE,
            None,
            registry.labels(),
            tuple(issue for issue in final.issues if issue.level.value == "warning"),
        )

    if base_mode is None:
        raise H3PromptContractError(
            "missing_runtime_task_mode",
            "A base prompt requires the task mode resolved from runtime tensors.",
        )
    description, soundscape, music = _base_source_sections(raw_prompt, parsed)
    description = _normalize_shots(description, base_contract=True)
    description = _apply_speech_policy(description, speech_active)
    soundscape = soundscape.strip() or _default_soundscape(speech_active)
    soundscape = _apply_soundscape_policy(soundscape, speech_active)
    music = music.strip() or "N/A"
    prompt = compile_base_prompt(
        base_mode,
        description,
        soundscape,
        music,
        duration_seconds=duration_seconds,
        complete_silence=soundscape.casefold() == "n/a",
    )
    final = parse_prompt(prompt)
    return H3EffectivePrompt(
        prompt,
        PromptContract.BASE,
        base_mode,
        (),
        tuple(issue for issue in final.issues if issue.level.value == "warning"),
    )


def h3_validate_builder_intent(effective: H3EffectivePrompt,
                               builder_state: dict | None,
                               registry: ReferenceRegistry | None = None) -> None:
    if not isinstance(builder_state, dict):
        return
    contract_intent = str(
        builder_state.get("prompt_contract") or "auto").strip().casefold()
    if (contract_intent in ("base", "full_reference")
            and contract_intent != effective.contract.value):
        raise H3PromptContractError(
            "builder_contract_runtime_mismatch",
            "Prompt Builder requested %s but runtime tensors resolved %s."
            % (contract_intent, effective.contract.value),
        )
    task_intent = str(
        builder_state.get("task_mode") or "auto").strip()
    if task_intent.casefold() != "auto":
        if effective.contract != PromptContract.BASE or effective.task_mode is None:
            raise H3PromptContractError(
                "builder_task_runtime_mismatch",
                "Prompt Builder requested base task %s but runtime resolved a "
                "full-reference contract." % task_intent,
            )
        try:
            expected = BaseTaskMode(task_intent.upper())
        except ValueError as exc:
            raise H3PromptContractError(
                "invalid_builder_task_intent",
                "Unsupported Prompt Builder task intent %r." % task_intent,
            ) from exc
        if expected != effective.task_mode:
            raise H3PromptContractError(
                "builder_task_runtime_mismatch",
                "Prompt Builder requested %s but runtime tensors resolved %s."
                % (expected.value, effective.task_mode.value),
            )
    if registry is None:
        return
    try:
        declared_pictures = max(0, int(
            builder_state.get("reference_images") or 0))
        declared_videos = max(0, int(
            builder_state.get("reference_videos") or 0))
    except (TypeError, ValueError) as exc:
        raise H3PromptContractError(
            "invalid_builder_reference_count",
            "Prompt Builder reference counts must be integers.",
        ) from exc
    picture_bindings = [
        binding for binding in registry.bindings
        if binding.kind == ReferenceKind.PICTURE
    ]
    image_role = str(
        builder_state.get("reference_image_role") or "off")
    expected_picture_roles = [ReferenceRole.IDENTITY_SOURCE] * declared_pictures
    if expected_picture_roles and image_role in (
            "first_frame_anchor", "identity + first_frame_anchor"):
        expected_picture_roles[0] = ReferenceRole.CONCRETE_FIRST_FRAME
    elif expected_picture_roles and image_role == "last_frame_anchor":
        expected_picture_roles[0] = ReferenceRole.CONCRETE_LAST_FRAME
    elif image_role == "storyboard_reference":
        expected_picture_roles = [
            ReferenceRole.STORYBOARD_REFERENCE] * declared_pictures
    actual_picture_roles = [
        binding.role for binding in picture_bindings[:declared_pictures]
    ]
    if actual_picture_roles != expected_picture_roles:
        raise H3PromptContractError(
            "builder_picture_role_runtime_mismatch",
            "Prompt Builder picture roles %s do not match runtime roles %s."
            % ([role.value for role in expected_picture_roles],
               [role.value for role in actual_picture_roles]),
        )
    video_bindings = [
        binding for binding in registry.bindings
        if binding.kind == ReferenceKind.VIDEO
    ]
    expected_video_role = {
        "appearance_reference": ReferenceRole.APPEARANCE_REFERENCE,
        "video_edit_source": ReferenceRole.VIDEO_EDIT_SOURCE,
        "video_continuation_source": ReferenceRole.VIDEO_CONTINUATION_SOURCE,
    }.get(
        str(builder_state.get("reference_video_role") or ""),
        ReferenceRole.VIDEO_STRUCTURE_REFERENCE,
    )
    actual_video_roles = [
        binding.role for binding in video_bindings[:declared_videos]
    ]
    expected_video_roles = [expected_video_role] * declared_videos
    if actual_video_roles != expected_video_roles:
        raise H3PromptContractError(
            "builder_video_role_runtime_mismatch",
            "Prompt Builder video roles %s do not match runtime roles %s."
            % ([role.value for role in expected_video_roles],
               [role.value for role in actual_video_roles]),
        )
    expected_audio_role = {
        "voice_timbre_reference": ReferenceRole.VOICE_TIMBRE_REFERENCE,
        "ambience_reference": ReferenceRole.AMBIENCE_REFERENCE,
        "rhythm_reference": ReferenceRole.RHYTHM_REFERENCE,
        "audio_full_copy": ReferenceRole.AUDIO_FULL_COPY,
        "audio_partial_copy": ReferenceRole.AUDIO_PARTIAL_COPY,
        "off": None,
    }.get(
        str(builder_state.get("reference_video_audio_role") or ""),
        ReferenceRole.VOICE_TIMBRE_REFERENCE,
    )
    runtime_video_audio = [
        binding for binding in registry.bindings
        if binding.source_key == "reference_video:audio"
    ]
    if runtime_video_audio and any(
            binding.role != expected_audio_role for binding in runtime_video_audio):
        raise H3PromptContractError(
            "builder_audio_role_runtime_mismatch",
            "Prompt Builder reference-video audio role %s does not match "
            "runtime role %s."
            % (getattr(expected_audio_role, "value", "off"),
               runtime_video_audio[0].role.value),
        )


__all__ = [
    "H3EffectivePrompt",
    "h3_compile_effective_prompt",
    "h3_validate_builder_intent",
]

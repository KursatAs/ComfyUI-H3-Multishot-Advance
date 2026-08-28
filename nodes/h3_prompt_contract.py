"""Canonical MiniMax H3 prompt contracts, parsing, and validation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Mapping


# KursatAs 2026-08-28: Revision 11 binds runtime voice references to their
# declared Subject instead of treating every audio reference as Subject 1.
H3_PROMPT_CONTRACT_REVISION = 11


class PromptContract(str, Enum):
    BASE = "base"
    FULL_REFERENCE = "full_reference"
    UNKNOWN = "unknown"


class BaseTaskMode(str, Enum):
    T2VA = "T2VA"
    I2VA = "I2VA"
    FL2VA = "FL2VA"
    L2VA = "L2VA"


class ReferenceKind(str, Enum):
    PICTURE = "Picture"
    VIDEO = "Video"
    AUDIO = "Audio"


class ReferenceRole(str, Enum):
    IDENTITY_SOURCE = "identity_source"
    APPEARANCE_REFERENCE = "appearance_reference"
    CONCRETE_FIRST_FRAME = "concrete_first_frame"
    CONCRETE_LAST_FRAME = "concrete_last_frame"
    CONCRETE_KEYFRAME = "concrete_keyframe"
    STORYBOARD_REFERENCE = "storyboard_reference"
    VIDEO_STRUCTURE_REFERENCE = "video_structure_reference"
    VIDEO_EDIT_SOURCE = "video_edit_source"
    VIDEO_CONTINUATION_SOURCE = "video_continuation_source"
    AUDIO_FULL_COPY = "audio_full_copy"
    AUDIO_PARTIAL_COPY = "audio_partial_copy"
    AUDIO_REFERENCE = "audio_reference"
    AUDIO_WEAK_REFERENCE = "audio_weak_reference"
    VOICE_TIMBRE_REFERENCE = "voice_timbre_reference"
    AMBIENCE_REFERENCE = "ambience_reference"
    RHYTHM_REFERENCE = "rhythm_reference"


class PromptIssueLevel(str, Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class PromptIssue:
    level: PromptIssueLevel
    code: str
    message: str


class H3PromptContractError(ValueError):
    """A prompt cannot be compiled or validated against the H3 contract."""

    def __init__(self, code: str, message: str):
        self.code = str(code)
        self.message = str(message)
        super().__init__(f"{self.code}: {self.message}")


@dataclass(frozen=True)
class AlignmentInstruction:
    mode: BaseTaskMode
    text: str
    duration_seconds: float | None = None
    final_shot: int = 1


@dataclass
class ParsedPrompt:
    contract: PromptContract
    task_mode: BaseTaskMode | None
    alignment: AlignmentInstruction | None
    sections: dict[str, str] = field(default_factory=dict)
    section_order: tuple[str, ...] = ()
    legacy_sections: dict[str, str] = field(default_factory=dict)
    preamble: str = ""
    issues: tuple[PromptIssue, ...] = ()


@dataclass(frozen=True)
class ReferenceBinding:
    kind: ReferenceKind
    role: ReferenceRole
    index: int
    source_key: str
    subject_index: int | None = None

    @property
    def label(self) -> str:
        return f"<{self.kind.value} {self.index}>"

    @property
    def task_type(self) -> str:
        return _REFERENCE_ROLE_TASK_TYPE[self.role]

    @property
    def retention_marker(self) -> str:
        return _REFERENCE_ROLE_RETENTION_MARKER[self.role]

    @property
    def standalone_definition(self) -> bool:
        return self.role not in (
            ReferenceRole.IDENTITY_SOURCE,
            ReferenceRole.APPEARANCE_REFERENCE,
        )


class ReferenceRegistry:
    """Assign stable per-kind labels in the exact runtime item order."""

    def __init__(self) -> None:
        self._bindings: list[ReferenceBinding] = []
        self._sources: set[str] = set()
        self._counts = {kind: 0 for kind in ReferenceKind}

    def register(self, kind: ReferenceKind | str,
                 role: ReferenceRole | str,
                 source_key: str,
                 subject_index: int | None = None) -> ReferenceBinding:
        ref_kind = _reference_kind(kind)
        ref_role = _reference_role(role)
        source = str(source_key or "").strip()
        if not source:
            raise H3PromptContractError(
                "empty_reference_source", "Reference source_key cannot be empty.")
        if source in self._sources:
            raise H3PromptContractError(
                "duplicate_reference_source",
                f"Reference source_key {source!r} is already registered.",
            )
        allowed = _REFERENCE_ROLE_KINDS[ref_role]
        if ref_kind not in allowed:
            raise H3PromptContractError(
                "reference_role_kind_mismatch",
                f"Role {ref_role.value!r} cannot be assigned to {ref_kind.value}.",
            )
        subject = None
        if subject_index is not None:
            try:
                subject = int(subject_index)
            except (TypeError, ValueError) as err:
                raise H3PromptContractError(
                    "invalid_reference_subject",
                    "Reference subject_index must be a positive integer.",
                ) from err
            if subject < 1:
                raise H3PromptContractError(
                    "invalid_reference_subject",
                    "Reference subject_index must be a positive integer.",
                )
        self._counts[ref_kind] += 1
        binding = ReferenceBinding(
            ref_kind,
            ref_role,
            self._counts[ref_kind],
            source,
            subject,
        )
        self._bindings.append(binding)
        self._sources.add(source)
        return binding

    @property
    def bindings(self) -> tuple[ReferenceBinding, ...]:
        return tuple(self._bindings)

    @property
    def item_count(self) -> int:
        return len(self._bindings)

    def count(self, kind: ReferenceKind | str) -> int:
        return self._counts[_reference_kind(kind)]

    def labels(self) -> tuple[str, ...]:
        return tuple(binding.label for binding in self._bindings)

    def task_types(self) -> tuple[str, ...]:
        present = {binding.task_type for binding in self._bindings}
        return tuple(item for item in _TASK_TYPE_CANONICAL_ORDER if item in present)

    def task_type_prefix(self) -> str:
        task_types = self.task_types()
        if not task_types:
            raise H3PromptContractError(
                "empty_reference_registry",
                "A task-type prefix cannot be built from an empty registry.",
            )
        return "[" + " + ".join(task_types) + "]"


_VIDEO_EDIT_SUMMARY_RE = re.compile(
    r"^The target video is an edited version of "
    r"(?P<label><Video\s+\d+>)\.\s*",
)
_CONTINUOUS_CLIP_SUMMARY_RE = re.compile(
    r"^The target video is one continuous H3 clip featuring "
    r"(?P<subjects>.+?)\.\s*",
    re.DOTALL,
)
_CONTINUOUS_SHOT_SUMMARY_RE = re.compile(
    r"^The target video is one continuous H3 shot whose declared "
    r"reference roles are supplied by (?P<labels>.+?)\.\s*",
    re.DOTALL,
)


def canonicalize_full_reference_summary_body(
        registry: ReferenceRegistry,
        summary_body: str) -> str:
    """Apply role-specific official wording to a prefix-free summary body."""
    body = str(summary_body or "").strip()
    edit_source = next(
        (binding for binding in registry.bindings
         if binding.role == ReferenceRole.VIDEO_EDIT_SOURCE),
        None,
    )
    if edit_source is None:
        return body

    opening = (
        "The target video is an edited version of %s." % edit_source.label)
    existing = _VIDEO_EDIT_SUMMARY_RE.match(body)
    if existing:
        if existing.group("label") == edit_source.label:
            return body
        body = body[existing.end():].strip()

    generated = _CONTINUOUS_CLIP_SUMMARY_RE.match(body)
    if generated:
        subjects = generated.group("subjects").strip()
        tail = body[generated.end():].strip()
        body = "It features %s." % subjects
        if tail:
            body += " " + tail
    else:
        generated = _CONTINUOUS_SHOT_SUMMARY_RE.match(body)
        if generated:
            labels = generated.group("labels").strip()
            tail = body[generated.end():].strip()
            body = "Its declared reference roles are supplied by %s." % labels
            if tail:
                body += " " + tail

    return opening + ((" " + body) if body else "")


BASE_SECTION_ORDER = (
    "integrated_multimodal_description",
    "overall_soundscape",
    "non_diegetic_music",
)

FULL_REFERENCE_SECTION_ORDER = (
    "subject_definitions",
    "summary",
    "retention_analysis",
    "detailed_description",
    "overall_soundscape",
    "non_diegetic_music",
)

LEGACY_SECTION_NAMES = ("global_context",)

VISIBLE_RETENTION_MARKERS = frozenset((
    "fully_preserved",
    "partially_preserved",
    "attribute_transfer",
    "weak_reference",
))

AUDIO_RETENTION_MARKERS = frozenset((
    "fully_copy",
    "partially_copy",
    "reference",
    "weak_reference",
))

FULL_REFERENCE_TASK_TYPES = frozenset((
    "keyframe completion",
    "reference generation",
    "video editing",
    "video continuation",
    "audio reuse",
    "audio reference",
))

_TASK_TYPE_CANONICAL_ORDER = (
    "keyframe completion",
    "reference generation",
    "video editing",
    "video continuation",
    "audio reuse",
    "audio reference",
)

_REFERENCE_ROLE_KINDS = {
    ReferenceRole.IDENTITY_SOURCE: frozenset((
        ReferenceKind.PICTURE, ReferenceKind.VIDEO)),
    ReferenceRole.APPEARANCE_REFERENCE: frozenset((
        ReferenceKind.PICTURE, ReferenceKind.VIDEO)),
    ReferenceRole.CONCRETE_FIRST_FRAME: frozenset((ReferenceKind.PICTURE,)),
    ReferenceRole.CONCRETE_LAST_FRAME: frozenset((ReferenceKind.PICTURE,)),
    ReferenceRole.CONCRETE_KEYFRAME: frozenset((ReferenceKind.PICTURE,)),
    ReferenceRole.STORYBOARD_REFERENCE: frozenset((ReferenceKind.PICTURE,)),
    ReferenceRole.VIDEO_STRUCTURE_REFERENCE: frozenset((ReferenceKind.VIDEO,)),
    ReferenceRole.VIDEO_EDIT_SOURCE: frozenset((ReferenceKind.VIDEO,)),
    ReferenceRole.VIDEO_CONTINUATION_SOURCE: frozenset((ReferenceKind.VIDEO,)),
    ReferenceRole.AUDIO_FULL_COPY: frozenset((ReferenceKind.AUDIO,)),
    ReferenceRole.AUDIO_PARTIAL_COPY: frozenset((ReferenceKind.AUDIO,)),
    ReferenceRole.AUDIO_REFERENCE: frozenset((ReferenceKind.AUDIO,)),
    ReferenceRole.AUDIO_WEAK_REFERENCE: frozenset((ReferenceKind.AUDIO,)),
    ReferenceRole.VOICE_TIMBRE_REFERENCE: frozenset((ReferenceKind.AUDIO,)),
    ReferenceRole.AMBIENCE_REFERENCE: frozenset((ReferenceKind.AUDIO,)),
    ReferenceRole.RHYTHM_REFERENCE: frozenset((ReferenceKind.AUDIO,)),
}

_REFERENCE_ROLE_TASK_TYPE = {
    ReferenceRole.IDENTITY_SOURCE: "reference generation",
    ReferenceRole.APPEARANCE_REFERENCE: "reference generation",
    ReferenceRole.CONCRETE_FIRST_FRAME: "keyframe completion",
    ReferenceRole.CONCRETE_LAST_FRAME: "keyframe completion",
    ReferenceRole.CONCRETE_KEYFRAME: "keyframe completion",
    ReferenceRole.STORYBOARD_REFERENCE: "reference generation",
    ReferenceRole.VIDEO_STRUCTURE_REFERENCE: "reference generation",
    ReferenceRole.VIDEO_EDIT_SOURCE: "video editing",
    ReferenceRole.VIDEO_CONTINUATION_SOURCE: "video continuation",
    ReferenceRole.AUDIO_FULL_COPY: "audio reuse",
    ReferenceRole.AUDIO_PARTIAL_COPY: "audio reuse",
    ReferenceRole.AUDIO_REFERENCE: "audio reference",
    ReferenceRole.AUDIO_WEAK_REFERENCE: "audio reference",
    ReferenceRole.VOICE_TIMBRE_REFERENCE: "audio reference",
    ReferenceRole.AMBIENCE_REFERENCE: "audio reference",
    ReferenceRole.RHYTHM_REFERENCE: "audio reference",
}

_REFERENCE_ROLE_RETENTION_MARKER = {
    ReferenceRole.IDENTITY_SOURCE: "fully_preserved",
    ReferenceRole.APPEARANCE_REFERENCE: "fully_preserved",
    ReferenceRole.CONCRETE_FIRST_FRAME: "fully_preserved",
    ReferenceRole.CONCRETE_LAST_FRAME: "fully_preserved",
    ReferenceRole.CONCRETE_KEYFRAME: "fully_preserved",
    ReferenceRole.STORYBOARD_REFERENCE: "weak_reference",
    ReferenceRole.VIDEO_STRUCTURE_REFERENCE: "weak_reference",
    ReferenceRole.VIDEO_EDIT_SOURCE: "fully_preserved",
    ReferenceRole.VIDEO_CONTINUATION_SOURCE: "fully_preserved",
    ReferenceRole.AUDIO_FULL_COPY: "fully_copy",
    ReferenceRole.AUDIO_PARTIAL_COPY: "partially_copy",
    ReferenceRole.AUDIO_REFERENCE: "reference",
    ReferenceRole.AUDIO_WEAK_REFERENCE: "weak_reference",
    ReferenceRole.VOICE_TIMBRE_REFERENCE: "reference",
    ReferenceRole.AMBIENCE_REFERENCE: "reference",
    ReferenceRole.RHYTHM_REFERENCE: "weak_reference",
}

I2VA_ALIGNMENT = (
    "For the target video, at 0.00 seconds into the target video, "
    "<Picture 1> (from [Shot 1]) is fully referenced."
)

_ALIGNMENT_OPENING = "How the reference pictures align with the target video — "
_ALL_SECTION_NAMES = (
    BASE_SECTION_ORDER
    + FULL_REFERENCE_SECTION_ORDER
    + LEGACY_SECTION_NAMES
)
_UNIQUE_SECTION_NAMES = tuple(dict.fromkeys(_ALL_SECTION_NAMES))
_SECTION_HEADER_RE = re.compile(
    r"^\s*(" + "|".join(re.escape(name) for name in _UNIQUE_SECTION_NAMES)
    + r")\s*:\s*(.*)$",
    re.IGNORECASE,
)
_FL2VA_ALIGNMENT_RE = re.compile(
    r"^How the reference pictures align with the target video — "
    r"Picture 1 \(from Shot 1\) aligns with the 0\.00-second mark of the "
    r"target video; Picture 2 \(from Shot (?P<shot>[1-9]\d*)\) aligns with "
    r"the (?P<duration>\d+\.\d{2})-second mark of the target video\.$"
)
_L2VA_ALIGNMENT_RE = re.compile(
    r"^How the reference pictures align with the target video — "
    r"<Picture 1> \(from \[Shot (?P<shot>[1-9]\d*)]\) aligns with the "
    r"(?P<duration>\d+\.\d{2})-second mark of the target video\.$"
)
_SHOT_RE = re.compile(
    r"(?P<label>\[Shot\s+(?P<number>[1-9]\d*)]"
    r"(?:\s+At\s+(?P<minutes>\d{2}):(?P<seconds>\d{2}\.\d{3}),)?)",
    re.IGNORECASE,
)
_TIME_CODE_INPUT_PATTERN = r"\d{1,2}:\d{2}(?:(?:\.\d{1,3})|(?::\d{3}))?"
_SECONDS_INPUT_PATTERN = r"\d+(?:\.\d+)?\s*(?:seconds?|secs?|s)\b"
_TIME_INPUT_PATTERN = (
    rf"(?:{_TIME_CODE_INPUT_PATTERN}|{_SECONDS_INPUT_PATTERN})"
)
_RANGE_SEPARATOR_PATTERN = r"(?:\s+to\s+|\s*[-\u2013\u2014]\s*)"
_SHOT_INSIDE_RANGE_RE = re.compile(
    rf"\[Shot\s+(?P<number>[1-9]\d*)"
    rf"(?:\s*[-\u2013\u2014:]\s*|\s+)"
    rf"(?P<start>{_TIME_INPUT_PATTERN})"
    rf"{_RANGE_SEPARATOR_PATTERN}"
    rf"(?P<end>{_TIME_INPUT_PATTERN})\s*]",
    re.IGNORECASE,
)
_SHOT_OUTSIDE_RANGE_RE = re.compile(
    rf"\[Shot\s+(?P<number>[1-9]\d*)]\s*"
    rf"(?:[-\u2013\u2014:]\s*)?"
    rf"(?P<start>{_TIME_INPUT_PATTERN})"
    rf"{_RANGE_SEPARATOR_PATTERN}"
    rf"(?P<end>{_TIME_INPUT_PATTERN})",
    re.IGNORECASE,
)
_TIME_FIRST_RANGE_RE = re.compile(
    rf"\[(?P<start>{_TIME_INPUT_PATTERN})"
    rf"{_RANGE_SEPARATOR_PATTERN}"
    rf"(?P<end>{_TIME_INPUT_PATTERN})\]\s*"
    rf"(?:\[Shot\s+(?P<number_bracketed>[1-9]\d*)]"
    rf"|Shot\s+(?P<number_plain>[1-9]\d*))",
    re.IGNORECASE,
)
_SHOT_AT_ALIAS_RE = re.compile(
    rf"\[Shot\s+(?P<number>[1-9]\d*)]\s+At\s+"
    rf"(?P<time>{_TIME_CODE_INPUT_PATTERN}|{_SECONDS_INPUT_PATTERN}|"
    rf"\d+(?:\.\d+)?)(?:\s*,)?",
    re.IGNORECASE,
)
_LABEL_RE = re.compile(
    r"<(Subject|Picture|Video|Audio)\s+([1-9]\d*)>",
    re.IGNORECASE,
)
_LEADING_LABEL_RE = re.compile(
    r"^\s*<(Subject|Picture|Video|Audio)\s+([1-9]\d*)>",
    re.IGNORECASE,
)
_RETENTION_LINE_RE = re.compile(
    r"^\s*<(Subject|Picture|Video|Audio)\s+([1-9]\d*)>[^:\n]*:\s*"
    r"([a-z_]+)\s*-",
    re.IGNORECASE,
)
_TASK_PREFIX_RE = re.compile(r"^\s*\[([^]]+)]")


def _contract(value: PromptContract | str) -> PromptContract:
    try:
        return value if isinstance(value, PromptContract) else PromptContract(str(value))
    except ValueError as exc:
        raise H3PromptContractError(
            "invalid_contract", f"Unknown prompt contract: {value!r}.") from exc


def _task_mode(value: BaseTaskMode | str) -> BaseTaskMode:
    try:
        return value if isinstance(value, BaseTaskMode) else BaseTaskMode(str(value))
    except ValueError as exc:
        raise H3PromptContractError(
            "invalid_task_mode", f"Unknown base task mode: {value!r}.") from exc


def _reference_kind(value: ReferenceKind | str) -> ReferenceKind:
    if isinstance(value, ReferenceKind):
        return value
    clean = str(value or "").strip().casefold()
    for item in ReferenceKind:
        if clean in (item.name.casefold(), item.value.casefold()):
            return item
    raise H3PromptContractError(
        "invalid_reference_kind", f"Unknown reference kind: {value!r}.")


def _reference_role(value: ReferenceRole | str) -> ReferenceRole:
    try:
        return value if isinstance(value, ReferenceRole) else ReferenceRole(str(value))
    except ValueError as exc:
        raise H3PromptContractError(
            "invalid_reference_role", f"Unknown reference role: {value!r}.") from exc


def _non_negative_count(name: str, value: int) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError) as exc:
        raise H3PromptContractError(
            "invalid_transport_count", f"{name} must be a non-negative integer.") from exc
    if count < 0:
        raise H3PromptContractError(
            "invalid_transport_count", f"{name} must be a non-negative integer.")
    return count


def resolve_base_task_mode(has_first_frame: bool,
                           has_last_frame: bool) -> BaseTaskMode:
    """Resolve the base H3 task from actual first/last-frame tensors."""
    if has_first_frame and has_last_frame:
        return BaseTaskMode.FL2VA
    if has_first_frame:
        return BaseTaskMode.I2VA
    if has_last_frame:
        return BaseTaskMode.L2VA
    return BaseTaskMode.T2VA


def effective_duration_seconds(frame_count: int, fps: float = 24.0) -> float:
    """Return the duration convention used by the installed ComfyUI H3 node."""
    try:
        frames = int(frame_count)
        rate = float(fps)
    except (TypeError, ValueError) as exc:
        raise H3PromptContractError(
            "invalid_duration", "frame_count and fps must be numeric.") from exc
    if frames <= 0 or not math.isfinite(rate) or rate <= 0:
        raise H3PromptContractError(
            "invalid_duration", "frame_count and fps must both be greater than zero.")
    return frames / rate


def format_alignment(mode: BaseTaskMode | str,
                     duration_seconds: float | None = None,
                     final_shot: int = 1) -> str:
    """Compile the canonical first line for a base keyframe task."""
    task = _task_mode(mode)
    if task == BaseTaskMode.T2VA:
        return ""
    if task == BaseTaskMode.I2VA:
        return I2VA_ALIGNMENT
    if duration_seconds is None:
        raise H3PromptContractError(
            "invalid_alignment", "FL2VA/L2VA require a numeric duration and final shot.")
    try:
        duration = float(duration_seconds)
        shot = int(final_shot)
    except (TypeError, ValueError) as exc:
        raise H3PromptContractError(
            "invalid_alignment", "FL2VA/L2VA require a numeric duration and final shot.") from exc
    if not math.isfinite(duration) or duration <= 0 or shot < 1:
        raise H3PromptContractError(
            "invalid_alignment", "FL2VA/L2VA require duration > 0 and final_shot >= 1.")
    if task == BaseTaskMode.FL2VA:
        return (
            f"{_ALIGNMENT_OPENING}Picture 1 (from Shot 1) aligns with the "
            "0.00-second mark of the target video; Picture 2 "
            f"(from Shot {shot}) aligns with the {duration:.2f}-second mark "
            "of the target video."
        )
    return (
        f"{_ALIGNMENT_OPENING}<Picture 1> (from [Shot {shot}]) aligns with "
        f"the {duration:.2f}-second mark of the target video."
    )


def _detect_alignment(line: str) -> AlignmentInstruction | None:
    clean = str(line or "").strip()
    if clean == I2VA_ALIGNMENT:
        return AlignmentInstruction(BaseTaskMode.I2VA, clean)
    match = _FL2VA_ALIGNMENT_RE.fullmatch(clean)
    if match:
        return AlignmentInstruction(
            BaseTaskMode.FL2VA,
            clean,
            float(match.group("duration")),
            int(match.group("shot")),
        )
    match = _L2VA_ALIGNMENT_RE.fullmatch(clean)
    if match:
        return AlignmentInstruction(
            BaseTaskMode.L2VA,
            clean,
            float(match.group("duration")),
            int(match.group("shot")),
        )
    return None


def _split_alignment(text: str) -> tuple[
        AlignmentInstruction | None, str, tuple[PromptIssue, ...]]:
    first, separator, remainder = text.partition("\n")
    alignment = _detect_alignment(first)
    issues: list[PromptIssue] = []
    resembles_alignment = (
        first.strip().startswith("For the target video, at ")
        or first.strip().startswith("How the reference pictures align ")
    )
    if alignment is None:
        if resembles_alignment:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "noncanonical_alignment",
                "The prompt begins with an H3 alignment instruction that is not canonical.",
            ))
        return None, text, tuple(issues)
    if not separator or not remainder.startswith("\n"):
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "alignment_spacing",
            "The alignment instruction must be followed by one blank line.",
        ))
    else:
        remainder = remainder[1:]
    return alignment, remainder, tuple(issues)


def _parse_sections(text: str) -> tuple[
        dict[str, str], tuple[str, ...], dict[str, str], str,
        tuple[PromptIssue, ...]]:
    sections: dict[str, str] = {}
    legacy: dict[str, str] = {}
    order: list[str] = []
    preamble: list[str] = []
    issues: list[PromptIssue] = []
    current: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current, current_lines
        if current is None:
            return
        body = "\n".join(current_lines).strip()
        target = legacy if current in LEGACY_SECTION_NAMES else sections
        if current in target:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "duplicate_section",
                f"Section {current!r} appears more than once.",
            ))
        else:
            target[current] = body
            order.append(current)
        current = None
        current_lines = []

    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    for line in normalized.split("\n"):
        match = _SECTION_HEADER_RE.match(line)
        if match:
            flush()
            current = match.group(1).casefold()
            inline = match.group(2).strip()
            current_lines = [inline] if inline else []
        elif current is None:
            preamble.append(line)
        else:
            current_lines.append(line)
    flush()
    return sections, tuple(order), legacy, "\n".join(preamble).strip(), tuple(issues)


def parse_prompt(text: str) -> ParsedPrompt:
    """Parse a base, full-reference, or unstructured H3 prompt losslessly."""
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    alignment, body, alignment_issues = _split_alignment(normalized)
    sections, order, legacy, preamble, section_issues = _parse_sections(body)
    has_base = "integrated_multimodal_description" in sections
    has_full = any(name in sections for name in (
        "subject_definitions",
        "summary",
        "retention_analysis",
        "detailed_description",
    ))
    issues = list(alignment_issues + section_issues)
    if has_base and has_full:
        contract = PromptContract.UNKNOWN
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "mixed_prompt_contract",
            "Base and full-reference section families cannot share one final prompt.",
        ))
    elif has_full:
        contract = PromptContract.FULL_REFERENCE
    elif has_base:
        contract = PromptContract.BASE
    else:
        contract = PromptContract.UNKNOWN
    task_mode = alignment.mode if alignment else (
        BaseTaskMode.T2VA if contract == PromptContract.BASE else None)
    parsed = ParsedPrompt(
        contract=contract,
        task_mode=task_mode,
        alignment=alignment,
        sections=sections,
        section_order=order,
        legacy_sections=legacy,
        preamble=preamble,
        issues=tuple(issues),
    )
    parsed.issues = collect_prompt_issues(parsed, include_parser_issues=True)
    return parsed


def _shot_timestamp(match: re.Match[str]) -> float | None:
    if match.group("minutes") is None:
        return None
    return int(match.group("minutes")) * 60.0 + float(match.group("seconds"))


@dataclass(frozen=True)
class _ShotRangeAlias:
    match: re.Match[str]
    number: int
    start_seconds: float
    end_seconds: float


def _parse_input_time(value: str) -> float:
    token = str(value or "").strip().casefold()
    token = re.sub(r"\s*(?:seconds?|secs?|s)$", "", token).strip()
    if ":" in token:
        parts = token.split(":")
        minute_text, second_text = parts[:2]
        minutes = int(minute_text)
        seconds = float(second_text)
        # KursatAs 2026-08-24: Accept the common MM:SS:mmm typo as a safe
        # input alias while continuing to emit MiniMax's MM:SS.mmm syntax.
        if len(parts) == 3:
            seconds += int(parts[2]) / 1000.0
        if seconds >= 60.0:
            raise H3PromptContractError(
                "invalid_time_value",
                f"Timecode seconds must be below 60: {value!r}.",
            )
        result = minutes * 60.0 + seconds
    else:
        result = float(token)
    if not math.isfinite(result) or result < 0.0:
        raise H3PromptContractError(
            "invalid_time_value",
            f"Shot times must be finite and non-negative: {value!r}.",
        )
    return result


def _format_cut_time(value: float) -> str:
    total_milliseconds = int(round(float(value) * 1000.0))
    minutes, remaining = divmod(total_milliseconds, 60_000)
    seconds, milliseconds = divmod(remaining, 1000)
    return f"{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


def _canonical_shot_marker(number: int, timestamp: float | None) -> str:
    marker = f"[Shot {int(number)}]"
    # KursatAs 2026-08-23: Accept a zero-time Shot 1 alias but omit it in output.
    if timestamp is not None and not (int(number) == 1 and timestamp == 0.0):
        marker += f" At {_format_cut_time(timestamp)},"
    return marker


def _range_aliases(description: str) -> tuple[_ShotRangeAlias, ...]:
    aliases: list[_ShotRangeAlias] = []
    patterns = (
        _SHOT_INSIDE_RANGE_RE,
        _SHOT_OUTSIDE_RANGE_RE,
        _TIME_FIRST_RANGE_RE,
    )
    for pattern in patterns:
        for match in pattern.finditer(str(description or "")):
            number_text = (
                match.groupdict().get("number")
                or match.groupdict().get("number_bracketed")
                or match.groupdict().get("number_plain")
            )
            try:
                start_seconds = _parse_input_time(match.group("start"))
                end_seconds = _parse_input_time(match.group("end"))
            except (H3PromptContractError, TypeError, ValueError):
                continue
            aliases.append(_ShotRangeAlias(
                match=match,
                number=int(number_text),
                start_seconds=start_seconds,
                end_seconds=end_seconds,
            ))
    return tuple(sorted(aliases, key=lambda item: item.match.start()))


def _normalize_shot_declaration_syntax(
        description: str, *, reject_invalid_ranges: bool) -> str:
    text = str(description or "")
    if reject_invalid_ranges:
        for alias in _range_aliases(text):
            if alias.end_seconds <= alias.start_seconds:
                raise H3PromptContractError(
                    "invalid_shot_range",
                    f"[Shot {alias.number}] range end must be after its start time.",
                )

    def replace_range(match: re.Match[str]) -> str:
        groups = match.groupdict()
        number = int(
            groups.get("number")
            or groups.get("number_bracketed")
            or groups.get("number_plain")
        )
        try:
            timestamp = _parse_input_time(match.group("start"))
        except (H3PromptContractError, TypeError, ValueError):
            return match.group(0)
        return _canonical_shot_marker(number, timestamp)

    # KursatAs 2026-08-22: normalize broad user/LLM input syntax in three
    # passes, then emit only MiniMax's official [Shot N] At MM:SS.mmm, form.
    for pattern in (
            _TIME_FIRST_RANGE_RE,
            _SHOT_INSIDE_RANGE_RE,
            _SHOT_OUTSIDE_RANGE_RE):
        text = pattern.sub(replace_range, text)

    def replace_at_alias(match: re.Match[str]) -> str:
        try:
            timestamp = _parse_input_time(match.group("time"))
        except (H3PromptContractError, TypeError, ValueError):
            return match.group(0)
        return _canonical_shot_marker(int(match.group("number")), timestamp)

    return _SHOT_AT_ALIAS_RE.sub(replace_at_alias, text)


def normalize_shot_declaration_syntax(description: str) -> str:
    """Convert supported input aliases to canonical H3 shot markers."""
    return _normalize_shot_declaration_syntax(
        description, reject_invalid_ranges=False)


_SHOT_REFERENCE_PREFIX_RE = re.compile(
    r"(?:\b(?:from|of|in|inside|during|across|through|throughout|between|"
    r"before|after|within)\s+|\bappears?\s+in\s+)$",
    re.IGNORECASE,
)


def _is_inline_shot_reference(text: str, match: re.Match[str]) -> bool:
    line_start = text.rfind("\n", 0, match.start("label")) + 1
    prefix = text[line_start:match.start("label")].rstrip()
    if not prefix:
        return False
    if prefix.rfind("(") > prefix.rfind(")"):
        return True
    return bool(_SHOT_REFERENCE_PREFIX_RE.search(prefix[-96:]))


def _shot_declarations_in_normalized(
        description: str) -> tuple[re.Match[str], ...]:
    text = str(description or "")
    declarations: list[re.Match[str]] = []
    for match in _SHOT_RE.finditer(text):
        line_start = text.rfind("\n", 0, match.start("label")) + 1
        starts_line = not text[line_start:match.start("label")].strip()
        has_cut_time = _shot_timestamp(match) is not None
        if _is_inline_shot_reference(text, match):
            continue
        # KursatAs 2026-08-24: A first inline Shot 1 may follow a style lead-in;
        # relationship labels such as (from [Shot 1]) remain cross-references.
        first_inline = (
            not declarations and int(match.group("number")) == 1)
        if has_cut_time or starts_line or first_inline:
            declarations.append(match)
    return tuple(declarations)


def shot_declarations(description: str) -> tuple[re.Match[str], ...]:
    """Return actual camera-shot headers, excluding prose cross-references."""
    text = normalize_shot_declaration_syntax(description)
    return _shot_declarations_in_normalized(text)


def renumber_shot_declarations(description: str) -> tuple[str, int]:
    """Renumber only actual shot headers and preserve prose references."""
    text = normalize_shot_declaration_syntax(description)
    matches = _shot_declarations_in_normalized(text)
    if not matches:
        return text, 0
    parts: list[str] = []
    cursor = 0
    for number, match in enumerate(matches, 1):
        start, end = match.span("number")
        parts.append(text[cursor:start])
        parts.append(str(number))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts), len(matches)


def validate_shot_timeline(description: str,
                           duration_seconds: float | None = None,
                           base_contract: bool = False) -> tuple[PromptIssue, ...]:
    """Validate H3 shot numbering and internal cut timestamps."""
    source = str(description or "")
    range_aliases = _range_aliases(source)
    issues: list[PromptIssue] = []
    previous_range_end: float | None = None
    for alias in range_aliases:
        if alias.end_seconds <= alias.start_seconds:
            issues.append(PromptIssue(
                PromptIssueLevel.WARNING,
                "invalid_shot_range",
                f"[Shot {alias.number}] range end must be after its start time.",
            ))
        if (previous_range_end is not None
                and alias.start_seconds < previous_range_end):
            issues.append(PromptIssue(
                PromptIssueLevel.WARNING,
                "overlapping_shot_ranges",
                f"[Shot {alias.number}] begins before the previous range ends.",
            ))
        if (duration_seconds is not None
                and alias.end_seconds > float(duration_seconds)):
            issues.append(PromptIssue(
                PromptIssueLevel.WARNING,
                "shot_range_end_out_of_range",
                "Shot range end times cannot exceed the target duration.",
            ))
        previous_range_end = alias.end_seconds
    text = _normalize_shot_declaration_syntax(
        source, reject_invalid_ranges=False)
    if text != source:
        issues.append(PromptIssue(
            PromptIssueLevel.WARNING,
            "normalized_shot_timeline_syntax",
            "Shot timing syntax was normalized to MiniMax's [Shot N] At "
            "MM:SS.mmm, format.",
        ))
    matches = list(_shot_declarations_in_normalized(text))
    if not matches:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "missing_shot_1",
            "The description must contain [Shot 1].",
        ))
        return tuple(issues)
    first = matches[0]
    if int(first.group("number")) != 1:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "invalid_first_shot",
            "The first target-video shot must be [Shot 1].",
        ))
    if _shot_timestamp(first) is not None:
        issues.append(PromptIssue(
            PromptIssueLevel.WARNING,
            "shot_1_timestamp",
            "[Shot 1] must begin at 00:00.000 without an At cut marker.",
        ))
    if base_contract and text[:first.start()].strip():
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "base_description_preamble",
            "Base prompts must establish style after the [Shot 1] marker.",
        ))
    expected = 1
    previous_time = -1.0
    for match in matches:
        number = int(match.group("number"))
        if number != expected:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "nonsequential_shots",
                f"Expected [Shot {expected}] but found [Shot {number}].",
            ))
            expected = number
        timestamp = _shot_timestamp(match)
        if number > 1 and timestamp is None:
            issues.append(PromptIssue(
                PromptIssueLevel.WARNING,
                "missing_cut_timestamp",
                f"[Shot {number}] has no At MM:SS.mmm cut time; generation "
                "will continue with the written shot order.",
            ))
        if timestamp is not None:
            if timestamp <= previous_time:
                issues.append(PromptIssue(
                    PromptIssueLevel.WARNING,
                    "nonincreasing_cut_time",
                    "Internal shot cut times must be strictly increasing.",
                ))
            if duration_seconds is not None and timestamp >= float(duration_seconds):
                issues.append(PromptIssue(
                    PromptIssueLevel.WARNING,
                    "cut_time_out_of_range",
                    "Internal shot cut times must fall before the target duration.",
                ))
            previous_time = timestamp
        expected += 1
    return tuple(issues)


def final_shot_number(description: str) -> int:
    """Return the actual final internal shot number in a target description."""
    matches = list(shot_declarations(str(description or "")))
    if not matches:
        raise H3PromptContractError(
            "missing_shot_1", "The description must contain [Shot 1].")
    return int(matches[-1].group("number"))


def _label_key(kind: str, index: str | int) -> str:
    return f"<{str(kind).capitalize()} {int(index)}>"


def _all_labels(text: str) -> set[str]:
    return {
        _label_key(match.group(1), match.group(2))
        for match in _LABEL_RE.finditer(str(text or ""))
    }


def _leading_labels(text: str) -> list[str]:
    labels: list[str] = []
    for line in str(text or "").splitlines():
        match = _LEADING_LABEL_RE.match(line)
        if match:
            labels.append(_label_key(match.group(1), match.group(2)))
    return labels


def _validate_task_types(summary: str) -> tuple[PromptIssue, ...]:
    match = _TASK_PREFIX_RE.match(str(summary or ""))
    if not match:
        return (PromptIssue(
            PromptIssueLevel.ERROR,
            "missing_task_type_prefix",
            "Full-reference summary must begin with a bracketed task-type prefix.",
        ),)
    task_types = [part.strip().casefold() for part in match.group(1).split("+")]
    issues: list[PromptIssue] = []
    if any(not item for item in task_types):
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "empty_task_type",
            "The full-reference task-type prefix contains an empty entry.",
        ))
    invalid = [item for item in task_types if item not in FULL_REFERENCE_TASK_TYPES]
    if invalid:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "invalid_task_type",
            "Unsupported full-reference task type(s): " + ", ".join(invalid) + ".",
        ))
    if len(task_types) != len(set(task_types)):
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "duplicate_task_type",
            "The full-reference task-type prefix must not repeat a type.",
        ))
    return tuple(issues)


def _validate_retention_markers(retention: str) -> tuple[PromptIssue, ...]:
    issues: list[PromptIssue] = []
    for line in str(retention or "").splitlines():
        leading = _LEADING_LABEL_RE.match(line)
        if not leading:
            continue
        match = _RETENTION_LINE_RE.match(line)
        label = _label_key(leading.group(1), leading.group(2))
        if not match:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "missing_retention_marker",
                f"{label} has no recognized retention relationship marker.",
            ))
            continue
        kind = match.group(1).casefold()
        marker = match.group(3).casefold()
        allowed = AUDIO_RETENTION_MARKERS if kind == "audio" else VISIBLE_RETENTION_MARKERS
        if marker not in allowed:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "invalid_retention_marker",
                f"{label} uses {marker!r}; allowed markers are "
                + ", ".join(sorted(allowed)) + ".",
            ))
    return tuple(issues)


def _validate_reference_labels(sections: Mapping[str, str]) -> tuple[PromptIssue, ...]:
    definitions = sections.get("subject_definitions", "")
    available = _all_labels(definitions)
    tracked = _leading_labels(definitions)
    retention_labels = set(_leading_labels(sections.get("retention_analysis", "")))
    issues: list[PromptIssue] = []
    duplicates = sorted(label for label in set(tracked) if tracked.count(label) > 1)
    if duplicates:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "duplicate_reference_definition",
            "Reference labels are defined more than once: " + ", ".join(duplicates) + ".",
        ))
    tracked_set = set(tracked)
    embedded_subjects = sorted(
        label for label in available - tracked_set
        if label.startswith("<Subject ")
    )
    embedded_audio = sorted(
        label for label in available - tracked_set
        if label.startswith("<Audio ")
    )
    if embedded_audio:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "missing_standalone_audio_definition",
            "Audio labels need their own subject_definitions lines: "
            + ", ".join(embedded_audio) + ".",
        ))
    missing_retention = sorted(set(tracked) - retention_labels)
    if missing_retention:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "missing_retention_entry",
            "Tracked reference labels need retention entries: "
            + ", ".join(missing_retention) + ".",
        ))
    undefined_subject_usage: dict[str, set[str]] = {
        label: {"subject_definitions"} for label in embedded_subjects
    }
    for section_name in (
            "summary", "retention_analysis", "detailed_description",
            "overall_soundscape", "non_diegetic_music"):
        section_labels = _all_labels(sections.get(section_name, ""))
        for label in section_labels:
            if label.startswith("<Subject ") and label not in tracked_set:
                undefined_subject_usage.setdefault(label, set()).add(section_name)
        unknown_runtime = sorted(
            label for label in section_labels - available
            if not label.startswith("<Subject ")
        )
        if unknown_runtime:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "undefined_reference_label",
                f"{section_name} uses labels not established in "
                f"subject_definitions: {', '.join(unknown_runtime)}.",
            ))
    if undefined_subject_usage:
        details = []
        for label, section_names in sorted(undefined_subject_usage.items()):
            details.append("%s in %s" % (
                label, ", ".join(sorted(section_names))))
        issues.append(PromptIssue(
            PromptIssueLevel.WARNING,
            "undefined_subject_reference",
            "Subject labels without standalone definitions were kept unchanged: "
            + "; ".join(details)
            + ". Rendering continues; verify the intended Subject numbers.",
        ))
    by_kind: dict[str, set[int]] = {}
    for match in _LABEL_RE.finditer(definitions):
        by_kind.setdefault(match.group(1).casefold(), set()).add(int(match.group(2)))
    for kind, indices in sorted(by_kind.items()):
        # KursatAs 2026-08-24: Subject numbers are semantic names, so gaps are
        # valid. Transport-backed Picture/Video/Audio labels stay contiguous.
        if kind == "subject":
            continue
        expected = set(range(1, max(indices) + 1))
        if indices != expected:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "noncontiguous_reference_labels",
                f"{kind.capitalize()} labels must be contiguous from 1.",
            ))
    return tuple(issues)


def _section_contract_issues(parsed: ParsedPrompt) -> list[PromptIssue]:
    issues: list[PromptIssue] = []
    if parsed.contract == PromptContract.BASE:
        expected = BASE_SECTION_ORDER
    elif parsed.contract == PromptContract.FULL_REFERENCE:
        expected = FULL_REFERENCE_SECTION_ORDER
    else:
        return issues
    missing = [name for name in expected if name not in parsed.sections]
    if missing:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "missing_sections",
            "Missing required section(s): " + ", ".join(missing) + ".",
        ))
    actual = tuple(name for name in parsed.section_order if name in expected)
    if not missing and actual != expected:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "section_order",
            "Sections are not in the canonical H3 order.",
        ))
    empty = [name for name in expected if name in parsed.sections
             and not parsed.sections[name].strip()]
    if empty:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "empty_sections",
            "Required section(s) are empty: " + ", ".join(empty) + ".",
        ))
    return issues


def collect_prompt_issues(parsed: ParsedPrompt,
                          include_parser_issues: bool = True) -> tuple[PromptIssue, ...]:
    """Return structural and semantic issues without mutating the prompt."""
    issues = list(parsed.issues) if include_parser_issues else []
    issues.extend(_section_contract_issues(parsed))
    if parsed.contract == PromptContract.UNKNOWN and not any(
            issue.code == "mixed_prompt_contract" for issue in issues):
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "unknown_prompt_contract",
            "The text does not contain a complete base or full-reference section family.",
        ))
    if parsed.preamble and parsed.contract != PromptContract.UNKNOWN:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "text_outside_sections",
            "Structured prompts cannot contain text outside their sections.",
        ))
    if parsed.legacy_sections:
        issues.append(PromptIssue(
            PromptIssueLevel.ERROR,
            "legacy_section_in_final_prompt",
            "Legacy sections can be imported but cannot appear in a final prompt: "
            + ", ".join(parsed.legacy_sections) + ".",
        ))
    if parsed.contract == PromptContract.BASE:
        if parsed.task_mode == BaseTaskMode.T2VA and parsed.alignment is not None:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "t2va_alignment",
                "T2VA must not contain an image-alignment instruction.",
            ))
        duration = parsed.alignment.duration_seconds if parsed.alignment else None
        issues.extend(validate_shot_timeline(
            parsed.sections.get("integrated_multimodal_description", ""),
            duration_seconds=duration,
            base_contract=True,
        ))
        if (parsed.alignment
                and parsed.alignment.mode in (
                    BaseTaskMode.FL2VA, BaseTaskMode.L2VA)):
            try:
                actual_final_shot = final_shot_number(
                    parsed.sections.get("integrated_multimodal_description", ""))
            except H3PromptContractError:
                actual_final_shot = None
            if (actual_final_shot is not None
                    and parsed.alignment.final_shot != actual_final_shot):
                issues.append(PromptIssue(
                    PromptIssueLevel.ERROR,
                    "alignment_final_shot_mismatch",
                    "The alignment instruction does not name the actual final internal shot.",
                ))
    elif parsed.contract == PromptContract.FULL_REFERENCE:
        if parsed.alignment is not None:
            issues.append(PromptIssue(
                PromptIssueLevel.ERROR,
                "base_alignment_in_full_reference",
                "Full-reference prompts cannot use the base images= alignment preamble.",
            ))
        issues.extend(_validate_task_types(parsed.sections.get("summary", "")))
        issues.extend(_validate_retention_markers(
            parsed.sections.get("retention_analysis", "")))
        issues.extend(_validate_reference_labels(parsed.sections))
        description = parsed.sections.get("detailed_description", "")
        issues.extend(validate_shot_timeline(description))
        shot_matches = shot_declarations(description)
        first_shot = shot_matches[0] if shot_matches else None
        if first_shot and not description[:first_shot.start()].strip():
            issues.append(PromptIssue(
                PromptIssueLevel.WARNING,
                "missing_full_reference_style_opening",
                "Full-reference detailed_description should establish style before [Shot 1].",
            ))
        task_match = _TASK_PREFIX_RE.match(parsed.sections.get("summary", ""))
        generation_task = bool(task_match and any(
            item.strip().casefold() in ("reference generation", "keyframe completion")
            for item in task_match.group(1).split("+")
        ))
        word_count = len(re.findall(r"\b[\w'-]+\b", description))
        if generation_task and word_count < 350:
            issues.append(PromptIssue(
                PromptIssueLevel.WARNING,
                "short_full_reference_description",
                "Generation-oriented full-reference descriptions are normally 350–500 English words.",
            ))
    unique: list[PromptIssue] = []
    seen: set[tuple[str, str, str]] = set()
    for issue in issues:
        key = (issue.level.value, issue.code, issue.message)
        if key not in seen:
            seen.add(key)
            unique.append(issue)
    return tuple(unique)


def validate_prompt(parsed: ParsedPrompt) -> tuple[PromptIssue, ...]:
    """Raise for structural errors and return non-blocking quality warnings."""
    parsed.issues = collect_prompt_issues(parsed, include_parser_issues=True)
    errors = [issue for issue in parsed.issues
              if issue.level == PromptIssueLevel.ERROR]
    if errors:
        detail = "; ".join(f"{issue.code}: {issue.message}" for issue in errors)
        raise H3PromptContractError("prompt_validation_failed", detail)
    return tuple(issue for issue in parsed.issues
                 if issue.level == PromptIssueLevel.WARNING)


def validate_prompt_registry(parsed: ParsedPrompt,
                             registry: ReferenceRegistry) -> None:
    """Require final prompt labels to match the runtime reference registry."""
    if parsed.contract != PromptContract.FULL_REFERENCE:
        raise H3PromptContractError(
            "registry_contract_mismatch",
            "Runtime reference labels require a full-reference prompt.",
        )
    expected = set(registry.labels())
    defined = {
        label for label in _all_labels(
            parsed.sections.get("subject_definitions", ""))
        if not label.startswith("<Subject ")
    }
    missing = sorted(expected - defined)
    extra = sorted(defined - expected)
    if missing or extra:
        details = []
        if missing:
            details.append("missing runtime labels: " + ", ".join(missing))
        if extra:
            details.append("labels without runtime items: " + ", ".join(extra))
        raise H3PromptContractError(
            "prompt_registry_mismatch",
            "Prompt/reference registry mismatch (" + "; ".join(details) + ").",
        )


def validate_reference_transport(
        contract: PromptContract | str,
        *,
        base_image_count: int = 0,
        full_reference_item_count: int = 0,
        full_reference_picture_count: int = 0,
        keyframe_latent_count: int = 0,
        task_mode: BaseTaskMode | str | None = None) -> None:
    """Prevent two independent Picture-label transports from sharing a clip."""
    prompt_contract = _contract(contract)
    base_images = _non_negative_count("base_image_count", base_image_count)
    ref_items = _non_negative_count(
        "full_reference_item_count", full_reference_item_count)
    ref_pictures = _non_negative_count(
        "full_reference_picture_count", full_reference_picture_count)
    keyframe_latents = _non_negative_count(
        "keyframe_latent_count", keyframe_latent_count)
    if ref_pictures > ref_items:
        raise H3PromptContractError(
            "invalid_transport_count",
            "full_reference_picture_count cannot exceed full_reference_item_count.",
        )
    if base_images and ref_items:
        raise H3PromptContractError(
            "picture_namespace_conflict",
            "Base images= keyframes and minimax_ref_items references cannot "
            "share one Picture label namespace. Use one transport, or compile "
            "the keyframes as full-reference keyframe completion items.",
        )
    if prompt_contract == PromptContract.BASE:
        if ref_items:
            raise H3PromptContractError(
                "full_reference_items_in_base",
                "Base prompts cannot carry minimax_ref_items references.",
            )
        if task_mode is None:
            raise H3PromptContractError(
                "missing_task_mode", "Base transport validation requires task_mode.")
        task = _task_mode(task_mode)
        expected = {
            BaseTaskMode.T2VA: (0, 0),
            BaseTaskMode.I2VA: (1, 1),
            BaseTaskMode.FL2VA: (2, 2),
            BaseTaskMode.L2VA: (1, 1),
        }[task]
        if (base_images, keyframe_latents) != expected:
            raise H3PromptContractError(
                "base_transport_shape",
                f"{task.value} requires {expected[0]} base image(s) and "
                f"{expected[1]} matching keyframe latent(s).",
            )
    elif prompt_contract == PromptContract.FULL_REFERENCE:
        if base_images:
            raise H3PromptContractError(
                "base_images_in_full_reference",
                "Full-reference prompts cannot use the independent images= label path.",
            )
        if task_mode is not None:
            raise H3PromptContractError(
                "base_task_in_full_reference",
                "Full-reference keyframes use task types and roles, not a base task mode.",
            )
        if ref_items <= 0:
            raise H3PromptContractError(
                "missing_full_reference_items",
                "Full-reference prompts require at least one minimax_ref_items item.",
            )
        if keyframe_latents > ref_pictures:
            raise H3PromptContractError(
                "unbound_full_reference_keyframe",
                "Each full-reference keyframe latent needs a Picture item in the same registry.",
            )
    else:
        raise H3PromptContractError(
            "unknown_transport_contract",
            "Reference transport cannot be validated for an unknown prompt contract.",
        )


def _clean_body(name: str, value: str, required: bool = True) -> str:
    body = str(value or "").strip()
    if required and not body:
        raise H3PromptContractError(
            "empty_section_body", f"{name} cannot be empty.")
    if any(_SECTION_HEADER_RE.match(line) for line in body.splitlines()):
        raise H3PromptContractError(
            "nested_section_header",
            f"{name} must contain a section body, not another H3 section header.",
        )
    return body


def _soundscape_body(value: str, complete_silence: bool) -> str:
    body = str(value or "").strip()
    if complete_silence:
        return body or "N/A"
    if not body:
        raise H3PromptContractError(
            "empty_soundscape",
            "overall_soundscape is required unless complete silence is explicit.",
        )
    if body.casefold() == "n/a":
        raise H3PromptContractError(
            "implicit_total_silence",
            "overall_soundscape may be N/A only when complete_silence=True.",
        )
    return body


def _render_sections(order: Iterable[str], sections: Mapping[str, str]) -> str:
    return "\n\n".join(f"{name}:\n{sections[name]}" for name in order)


def compile_base_prompt(
        mode: BaseTaskMode | str,
        integrated_multimodal_description: str,
        overall_soundscape: str,
        non_diegetic_music: str = "N/A",
        *,
        duration_seconds: float | None = None,
        complete_silence: bool = False) -> str:
    """Compile and validate a canonical T2VA/I2VA/FL2VA/L2VA prompt."""
    task = _task_mode(mode)
    description = _clean_body(
        "integrated_multimodal_description", integrated_multimodal_description)
    timeline_issues = validate_shot_timeline(
        description, duration_seconds=duration_seconds, base_contract=True)
    errors = [issue for issue in timeline_issues
              if issue.level == PromptIssueLevel.ERROR]
    if errors:
        raise H3PromptContractError(
            "invalid_shot_timeline",
            "; ".join(issue.message for issue in errors),
        )
    description = normalize_shot_declaration_syntax(description)
    soundscape = _soundscape_body(overall_soundscape, complete_silence)
    music = _clean_body(
        "non_diegetic_music", non_diegetic_music or "N/A")
    final_shot = final_shot_number(description)
    alignment = format_alignment(task, duration_seconds, final_shot)
    sections = {
        "integrated_multimodal_description": description,
        "overall_soundscape": soundscape,
        "non_diegetic_music": music,
    }
    body = _render_sections(BASE_SECTION_ORDER, sections)
    prompt = f"{alignment}\n\n{body}" if alignment else body
    parsed = parse_prompt(prompt)
    validate_prompt(parsed)
    return prompt


def compile_full_reference_prompt(
        subject_definitions: str,
        summary: str,
        retention_analysis: str,
        detailed_description: str,
        overall_soundscape: str,
        non_diegetic_music: str = "N/A",
        *,
        complete_silence: bool = False) -> str:
    """Compile and validate the canonical six-section full-reference prompt."""
    description = _clean_body("detailed_description", detailed_description)
    timeline_issues = validate_shot_timeline(description)
    errors = [issue for issue in timeline_issues
              if issue.level == PromptIssueLevel.ERROR]
    if errors:
        raise H3PromptContractError(
            "invalid_shot_timeline",
            "; ".join(issue.message for issue in errors),
        )
    description = normalize_shot_declaration_syntax(description)
    sections = {
        "subject_definitions": _clean_body(
            "subject_definitions", subject_definitions),
        "summary": _clean_body("summary", summary),
        "retention_analysis": _clean_body(
            "retention_analysis", retention_analysis),
        "detailed_description": description,
        "overall_soundscape": _soundscape_body(
            overall_soundscape, complete_silence),
        "non_diegetic_music": _clean_body(
            "non_diegetic_music", non_diegetic_music or "N/A"),
    }
    prompt = _render_sections(FULL_REFERENCE_SECTION_ORDER, sections)
    parsed = parse_prompt(prompt)
    validate_prompt(parsed)
    return prompt


__all__ = [
    "AUDIO_RETENTION_MARKERS",
    "AlignmentInstruction",
    "BASE_SECTION_ORDER",
    "BaseTaskMode",
    "FULL_REFERENCE_SECTION_ORDER",
    "FULL_REFERENCE_TASK_TYPES",
    "H3_PROMPT_CONTRACT_REVISION",
    "H3PromptContractError",
    "I2VA_ALIGNMENT",
    "LEGACY_SECTION_NAMES",
    "ParsedPrompt",
    "PromptContract",
    "PromptIssue",
    "PromptIssueLevel",
    "ReferenceBinding",
    "ReferenceKind",
    "ReferenceRegistry",
    "ReferenceRole",
    "VISIBLE_RETENTION_MARKERS",
    "canonicalize_full_reference_summary_body",
    "collect_prompt_issues",
    "compile_base_prompt",
    "compile_full_reference_prompt",
    "effective_duration_seconds",
    "final_shot_number",
    "format_alignment",
    "normalize_shot_declaration_syntax",
    "parse_prompt",
    "renumber_shot_declarations",
    "resolve_base_task_mode",
    "shot_declarations",
    "validate_prompt",
    "validate_prompt_registry",
    "validate_reference_transport",
    "validate_shot_timeline",
]

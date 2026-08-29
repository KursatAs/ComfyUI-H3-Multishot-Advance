# -*- coding: utf-8 -*-
"""Semantic per-Picture bindings shared by AI Director and Prompt Builder."""

from __future__ import annotations

from dataclasses import dataclass
import re


# KursatAs 2026-08-29: Centralize validated per-Picture targets and facet
# isolation so any Picture can drive a Subject detail, pose, scene, or style
# without inheriting unrelated properties or defaulting to Subject 1.
REFERENCE_IMAGE_USES = (
    "auto",
    "identity",
    "face",
    "hair",
    "skin",
    "body_shape",
    "wardrobe",
    "distinctive_features",
    "anatomy_detail",
    "pose",
    "expression",
    "gaze",
    "gesture",
    "movement",
    "object_identity",
    "environment",
    "composition",
    "subject_placement",
    "lighting",
    "colour_palette",
    "visual_style",
    "texture",
    "material",
    "scale",
    "ignore",
)

_USE_SET = frozenset(REFERENCE_IMAGE_USES)
_SUBJECT_ONLY_USES = frozenset((
    "identity",
    "face",
    "hair",
    "skin",
    "body_shape",
    "wardrobe",
    "distinctive_features",
    "anatomy_detail",
    "object_identity",
))
_USE_ALIASES = {
    "appearance": "identity",
    "identity_reference": "identity",
    "body": "body_shape",
    "bodyshape": "body_shape",
    "anatomy": "anatomy_detail",
    "hands": "anatomy_detail",
    "feet": "anatomy_detail",
    "position": "subject_placement",
    "placement": "subject_placement",
    "background": "environment",
    "scene": "environment",
    "color_palette": "colour_palette",
    "style": "visual_style",
    "object": "object_identity",
    "none": "ignore",
    "off": "ignore",
}
_HEAD_RE = re.compile(
    r"^\s*<?\s*(?:P|Picture)\s*(?P<picture>\d+)\s*>?\s*->\s*"
    r"<?\s*(?P<target>(?:S|Subject)\s*\d+|SCENE|GLOBAL|AUTO)\s*>?\s*$",
    re.IGNORECASE,
)


class H3ReferenceBindingError(ValueError):
    """A semantic Picture binding manifest is invalid."""


@dataclass(frozen=True)
class ImageReferenceBinding:
    picture_index: int
    target: str
    uses: tuple[str, ...]
    detail: str = ""
    selector: str = ""
    notes: str = ""
    excludes: tuple[str, ...] = ()

    @property
    def picture_label(self):
        return "<Picture %d>" % self.picture_index

    @property
    def subject_index(self):
        match = re.fullmatch(r"S(\d+)", self.target)
        return int(match.group(1)) if match else None

    @property
    def target_label(self):
        if self.subject_index is not None:
            return "<Subject %d>" % self.subject_index
        return self.target


def _token(value):
    clean = re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().casefold())
    clean = clean.strip("_")
    return _USE_ALIASES.get(clean, clean)


def _tokens(value, line_number, field):
    result = []
    for item in str(value or "").split(","):
        token = _token(item)
        if not token:
            continue
        if token not in _USE_SET:
            raise H3ReferenceBindingError(
                "reference_image_bindings line %d has unknown %s value %r" %
                (line_number, field, item.strip()))
        if token not in result:
            result.append(token)
    return tuple(result)


def _target(value):
    clean = re.sub(r"\s+", "", str(value or "").upper())
    if clean.startswith("SUBJECT"):
        clean = "S" + clean[len("SUBJECT"):]
    return clean


def _validate_binding(binding, line_number):
    subject_index = binding.subject_index
    if subject_index is not None and not 1 <= subject_index <= 8:
        raise H3ReferenceBindingError(
            "reference_image_bindings line %d targets Subject %d; Prompt "
            "Builder supports Subject 1 through Subject 8" %
            (line_number, subject_index))
    if not binding.uses:
        raise H3ReferenceBindingError(
            "reference_image_bindings line %d must define use=..." %
            line_number)
    if "ignore" in binding.uses and len(binding.uses) != 1:
        raise H3ReferenceBindingError(
            "reference_image_bindings line %d cannot combine ignore with "
            "another use" % line_number)
    if "auto" in binding.uses and len(binding.uses) != 1:
        raise H3ReferenceBindingError(
            "reference_image_bindings line %d cannot combine auto with "
            "another use" % line_number)
    if binding.target in {"SCENE", "GLOBAL"}:
        invalid = sorted(_SUBJECT_ONLY_USES.intersection(binding.uses))
        if invalid:
            raise H3ReferenceBindingError(
                "reference_image_bindings line %d assigns subject-only use(s) "
                "%s to %s" % (line_number, ", ".join(invalid), binding.target))
    conflict = sorted(set(binding.uses).intersection(binding.excludes))
    if conflict:
        raise H3ReferenceBindingError(
            "reference_image_bindings line %d both uses and excludes %s" %
            (line_number, ", ".join(conflict)))


def parse_reference_image_bindings(spec, image_count, fill_unbound=True):
    """Parse ``P1 -> S1 | use=face,...`` lines into validated bindings."""
    count = max(0, int(image_count))
    text = str(spec or "").strip()
    if not text:
        return []
    if count <= 0:
        raise H3ReferenceBindingError(
            "reference_image_bindings was supplied, but no Picture batch is connected")

    bindings = []
    seen = set()
    for line_number, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        pieces = [piece.strip() for piece in line.split("|")]
        match = _HEAD_RE.fullmatch(pieces[0])
        if not match:
            raise H3ReferenceBindingError(
                "reference_image_bindings line %d must start like "
                "'P1 -> S1' or 'P2 -> SCENE'" % line_number)
        picture_index = int(match.group("picture"))
        if not 1 <= picture_index <= count:
            raise H3ReferenceBindingError(
                "reference_image_bindings line %d names Picture %d, but the "
                "connected batch contains %d Picture(s)" %
                (line_number, picture_index, count))

        values = {}
        for piece in pieces[1:]:
            if not piece:
                continue
            if "=" not in piece:
                raise H3ReferenceBindingError(
                    "reference_image_bindings line %d segment %r must use key=value" %
                    (line_number, piece))
            key, value = piece.split("=", 1)
            key = _token(key)
            key = {
                "uses": "use",
                "role": "use",
                "roles": "use",
                "ignore": "exclude",
                "excludes": "exclude",
                "note": "notes",
            }.get(key, key)
            if key not in {"use", "detail", "selector", "notes", "exclude"}:
                raise H3ReferenceBindingError(
                    "reference_image_bindings line %d has unknown key %r" %
                    (line_number, key))
            if key in values:
                raise H3ReferenceBindingError(
                    "reference_image_bindings line %d repeats key %r" %
                    (line_number, key))
            values[key] = value.strip()

        binding = ImageReferenceBinding(
            picture_index=picture_index,
            target=_target(match.group("target")),
            uses=_tokens(values.get("use"), line_number, "use"),
            detail=" ".join(values.get("detail", "").split()),
            selector=" ".join(values.get("selector", "").split()),
            notes=" ".join(values.get("notes", "").split()),
            excludes=_tokens(values.get("exclude"), line_number, "exclude"),
        )
        _validate_binding(binding, line_number)
        identity = (
            binding.picture_index,
            binding.target,
            binding.uses,
            binding.detail.casefold(),
            binding.selector.casefold(),
            binding.notes.casefold(),
            binding.excludes,
        )
        if identity in seen:
            continue
        seen.add(identity)
        bindings.append(binding)

    if not bindings:
        raise H3ReferenceBindingError(
            "reference_image_bindings contains no binding lines")
    if fill_unbound:
        bound = {binding.picture_index for binding in bindings}
        for picture_index in range(1, count + 1):
            if picture_index not in bound:
                bindings.append(ImageReferenceBinding(
                    picture_index, "AUTO", ("auto",),
                    notes="No manual binding was supplied; infer conservatively."))
    return sorted(bindings, key=lambda item: item.picture_index)


def format_reference_image_bindings(bindings):
    lines = []
    for binding in bindings or ():
        parts = [
            "P%d -> %s" % (binding.picture_index, binding.target),
            "use=" + ",".join(binding.uses),
        ]
        if binding.detail:
            parts.append("detail=" + binding.detail)
        if binding.selector:
            parts.append("selector=" + binding.selector)
        if binding.excludes:
            parts.append("exclude=" + ",".join(binding.excludes))
        if binding.notes:
            parts.append("notes=" + binding.notes)
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def _legacy_subject_map(spec, image_count):
    text = str(spec or "").strip()
    if not text:
        return None, ""
    try:
        groups = [int(item.strip()) for item in text.split(",") if item.strip()]
    except ValueError as exc:
        raise H3ReferenceBindingError(
            "reference_image_groups must contain comma-separated integers") from exc
    if not groups or any(value <= 0 for value in groups):
        raise H3ReferenceBindingError(
            "reference_image_groups must contain positive group sizes")
    if sum(groups) != int(image_count):
        raise H3ReferenceBindingError(
            "reference_image_groups sums to %d, but the IMAGE batch contains %d" %
            (sum(groups), int(image_count)))
    mapping = []
    for subject_index, group_size in enumerate(groups, 1):
        mapping.extend([subject_index] * group_size)
    return mapping, ",".join(str(value) for value in groups)


def _legacy_use_and_target(role, subject_index):
    value = str(role or "identity_reference").strip().casefold()
    if value == "storyboard_reference":
        return "SCENE", ("composition", "subject_placement", "visual_style")
    if value in {"first_frame_anchor", "last_frame_anchor"}:
        return "SCENE", (
            "environment", "composition", "subject_placement", "lighting")
    return "S%d" % subject_index, ("identity",)


def resolve_reference_image_bindings(spec, image_count, legacy_groups="",
                                     legacy_role="identity_reference"):
    """Resolve manual bindings, legacy identity groups, or safe AUTO fallback."""
    count = max(0, int(image_count))
    if str(spec or "").strip():
        bindings = parse_reference_image_bindings(spec, count, fill_unbound=True)
        return bindings, "manual", ""
    mapping, normalised_groups = _legacy_subject_map(legacy_groups, count)
    if mapping is not None:
        bindings = []
        for picture_index, subject_index in enumerate(mapping, 1):
            target, uses = _legacy_use_and_target(legacy_role, subject_index)
            bindings.append(ImageReferenceBinding(picture_index, target, uses))
        return bindings, "legacy_groups", normalised_groups
    bindings = [
        ImageReferenceBinding(
            picture_index, "AUTO", ("auto",),
            notes="Infer target and purpose from scenario evidence and visible "
                  "content; Picture numbering carries zero Subject ownership.")
        for picture_index in range(1, count + 1)
    ]
    return bindings, ("auto" if bindings else "none"), ""


def bindings_for_picture(bindings, picture_index):
    return [
        binding for binding in bindings or ()
        if binding.picture_index == int(picture_index)
    ]


# KursatAs 2026-08-29: Render semantic isolation as positive source ownership so
# these internal bindings remain safe when Prompt Builder forwards them to H3.
def semantic_binding_lines(bindings):
    """Render positive source assignments that survive runtime normalization."""
    lines = []
    for binding in bindings or ():
        label = binding.picture_label
        target = binding.target_label
        if binding.uses == ("ignore",):
            sentence = (
                "Reference usage: %s contributes zero visual attributes to the "
                "target generation." %
                label)
        elif binding.uses == ("auto",):
            sentence = (
                "Reference usage: %s has target %s; infer its useful visual "
                "purpose conservatively. Every inferred entity remains distinct, "
                "and Subject assignment requires explicit scenario evidence." %
                (label, target))
        elif binding.target == "AUTO":
            uses = ", ".join(item.replace("_", " ") for item in binding.uses)
            sentence = (
                "Reference usage: %s supplies only %s; infer its target "
                "conservatively. Every inferred entity remains distinct, and "
                "Subject assignment requires explicit scenario evidence. Every "
                "remaining property follows the target scene or another explicit "
                "binding." % (label, uses))
        else:
            uses = ", ".join(item.replace("_", " ") for item in binding.uses)
            sentence = (
                "Reference usage: %s supplies only %s for %s; every remaining "
                "property follows the target scene or another explicit binding." %
                (label, uses, target))
        if binding.detail:
            sentence += " Detail scope: %s." % binding.detail
        if binding.selector:
            sentence += " Visible selector: %s." % binding.selector
        if binding.excludes:
            sentence += " The target scene or another explicit binding supplies: %s." % ", ".join(
                item.replace("_", " ") for item in binding.excludes)
        if binding.notes:
            sentence += " Binding note: %s" % binding.notes.rstrip(".") + "."
        lines.append(sentence)
    return lines


def reference_image_group_counts(bindings, image_count):
    """Return legacy contiguous subject counts only when lossless."""
    mapping = []
    for picture_index in range(1, max(0, int(image_count)) + 1):
        subjects = {
            binding.subject_index for binding in bindings_for_picture(
                bindings, picture_index)
            if binding.subject_index is not None
            and binding.uses not in {("ignore",), ("auto",)}
        }
        if len(subjects) != 1:
            return ""
        mapping.append(next(iter(subjects)))
    if not mapping or set(mapping) == {1}:
        return ""
    expected = 1
    counts = []
    for subject_index in mapping:
        if subject_index == expected:
            if len(counts) < expected:
                counts.append(0)
            counts[-1] += 1
            continue
        if subject_index == expected + 1:
            expected += 1
            counts.append(1)
            continue
        return ""
    return ",".join(str(value) for value in counts)

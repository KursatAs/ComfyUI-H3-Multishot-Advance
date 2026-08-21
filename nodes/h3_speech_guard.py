# -*- coding: utf-8 -*-
"""Structured foreground-speech detection and positive silent-shot policy."""

import re


_DIALOGUE_TAG_PATTERN = re.compile(
    r"<d(?:\s+[^>]*)?>\s*(?:\[[^\]\n]+\]\s*)?\S[\s\S]*?</d\s*>",
    re.IGNORECASE,
)
_SPEAKER_EVENT_PATTERN = re.compile(r"\(\s*S[1-9]\d*\s*\)", re.IGNORECASE)

_SPEECH_PATTERNS = [
    r"\[(?:speech|dialogue|spoken|voiceover|voice-over|narration)\]",
    r"\b(?:dialogue|spoken\s+dialogue|line|voiceover|voice-over|narration)\s*:",
    r"\b(?:says|speaks|talks|whispers|shouts|asks|replies|responds|answers|tells|murmurs|utters|narrates)\b",
    r"\b(?:starts|begins|continues)\s+(?:speaking|talking|saying)\b",
    r"\b(?:speaking|talking)\s+(?:directly|calmly|softly|loudly|to\s+camera|to\s+the\s+camera)\b",
    r"\blip[-\s]?sync(?:ed|ing)?\b",
    r"\bkonu[sş](?:ur|uyor|maya\s+ba[sş]lar)\b",
    r"\bs[öo]yler\b",
    r"\bdiyor\b",
    r"\bder\s*:",
    r"\bf[ıi]s[ıi]ldar\b",
    r"\bba[gğ][ıi]r[ıi]r\b",
    r"\bcevap\s+verir\b",
    r"\banlat[ıi]r\b",
]

_SILENT_PATTERNS = [
    r"\[(?:silent|no[_\s-]?speech|no[_\s-]?dialogue|no[_\s-]?voice)\]",
    r"\bno\s+(?:foreground\s+)?(?:dialogue|speech|spoken\s+words|voiceover|voice-over|talking)\b",
    r"\bwithout\s+(?:speaking|talking|dialogue|speech)\b",
    r"\b(?:does\s+not|do\s+not|don't|doesn't)\s+(?:speak|talk)\b",
    r"\b(?:lips|mouth)\s+(?:closed|remain\s+closed|stays\s+closed)\b",
    r"\bno\s+audible\s+(?:speech|dialogue|spoken\s+words)\b",
    r"\bambient\s+sound\s+only\b",
    r"\bnatural\s+environmental\s+sound\s+only\b",
    r"\bkonu[sş]ma\s+yok\b",
    r"\bdiyalog\s+yok\b",
    r"\bsessiz\b",
    r"\bkonu[sş]maz\b",
    r"\bkonu[sş]madan\b",
    r"\ba[gğ]z[ıi]\s+kapal[ıi]\b",
]

_SILENT_DESCRIPTION_POLICY = (
    "Every visible subject keeps a relaxed, naturally closed mouth while "
    "actions, gaze, posture, and facial expression carry the performance."
)
_SILENT_SOUNDSCAPE_POLICY = (
    "The soundtrack consists exclusively of synchronized environmental "
    "ambience and sounds produced by visible physical actions."
)


def _append_policy(text, policy):
    source = str(text or "").strip()
    if policy.casefold() in source.casefold():
        return source
    return source + (("\n\n" + policy) if source else policy)


def h3_detect_foreground_speech(prompt):
    """Return ``(has_speech, reason)`` for one target clip prompt."""
    text = str(prompt or "")
    compact = re.sub(r"\s+", " ", text.casefold())

    if _DIALOGUE_TAG_PATTERN.search(text):
        return True, "dialogue tag"
    if _SPEAKER_EVENT_PATTERN.search(text):
        return True, "speaker event"

    for pattern in _SPEECH_PATTERNS:
        if re.search(pattern, compact):
            return True, "speech cue"

    for pattern in _SILENT_PATTERNS:
        if re.search(pattern, compact):
            return False, "silent cue"

    return False, "no speech cue"


def h3_apply_silent_description_policy(description):
    return _append_policy(description, _SILENT_DESCRIPTION_POLICY)


def h3_apply_silent_soundscape_policy(soundscape):
    text = str(soundscape or "").strip()
    if text.casefold() == "n/a":
        return text
    return _append_policy(text, _SILENT_SOUNDSCAPE_POLICY)


def h3_silent_soundscape_policy():
    return _SILENT_SOUNDSCAPE_POLICY


def h3_apply_no_speech_guard(prompt):
    return h3_apply_silent_description_policy(prompt)

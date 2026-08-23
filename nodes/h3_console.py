"""Console output helpers for Multishot Advance."""

from __future__ import annotations

import builtins
import logging
import re
import sys

PREFIX = "[Multishot-Advance]"
CYAN = "\033[96m"
RESET = "\033[0m"

# KursatAs 2026-08-23: Per-shot save helpers historically used the node tag
# "MultishotAdvanceSampler" as their console prefix. Treat that tag family as
# legacy output too, so every pack-owned line is normalised to the same cyan
# Multishot-Advance prefix instead of leaking an uncoloured second identity.
_LEGACY_PREFIX_RE = re.compile(
    r"^\s*(?:\x1b\[[0-9;]*m)*\[(?:H3|MiniMax-H3|MultishotAdvance)[^\]]*\]\s*")
_CURRENT_PREFIX_RE = re.compile(r"^\s*(?:\x1b\[[0-9;]*m)*\[Multishot-Advance\]\s*")
_ORIGINAL_PRINT = None
_ORIGINAL_RECORD_FACTORY = None


def _format_message(message, *args):
    text = str(message)
    if args:
        try:
            text = text % args
        except Exception:
            text = " ".join([text, *[str(arg) for arg in args]])
    return text


def _normalise_text(text, force=False):
    text = str(text)
    if _CURRENT_PREFIX_RE.match(text):
        rest = _CURRENT_PREFIX_RE.sub("", text, count=1)
        return f"{CYAN}{PREFIX}{RESET} {rest}".rstrip()
    if _LEGACY_PREFIX_RE.match(text):
        rest = _LEGACY_PREFIX_RE.sub("", text, count=1)
        return f"{CYAN}{PREFIX}{RESET} {rest}".rstrip()
    if force:
        return f"{CYAN}{PREFIX}{RESET} {text}".rstrip()
    return text


def h3_console(message, *args):
    text = _normalise_text(_format_message(message, *args), force=True)
    (_ORIGINAL_PRINT or builtins.print)(text)


def h3_console_info(message, *args):
    h3_console(message, *args)


def h3_console_warning(message, *args):
    h3_console("warning: " + _format_message(message, *args))


def _raw_print_fallback(*args, **kwargs):
    sep = kwargs.get("sep", " ")
    end = kwargs.get("end", "\n")
    file = kwargs.get("file") or sys.stdout
    text = sep.join(str(arg) for arg in args) + end
    file.write(text)
    if kwargs.get("flush"):
        file.flush()


def patched_print(*args, **kwargs):
    if args and isinstance(args[0], str):
        normalised = _normalise_text(args[0])
        if normalised != args[0]:
            args = (normalised, *args[1:])
    target = _ORIGINAL_PRINT or getattr(patched_print, "_h3_original_print", None)
    if target is None or target is patched_print:
        return _raw_print_fallback(*args, **kwargs)
    return target(*args, **kwargs)


patched_print._h3_multishot_advance_print = True


def install_console_patch():
    global _ORIGINAL_PRINT, _ORIGINAL_RECORD_FACTORY
    if getattr(builtins.print, "_h3_multishot_advance_print", False):
        if builtins.print is not patched_print:
            _ORIGINAL_PRINT = getattr(builtins.print, "_h3_original_print", None)
            if _ORIGINAL_PRINT is not None:
                patched_print._h3_original_print = _ORIGINAL_PRINT
                builtins.print = patched_print
        return

    _ORIGINAL_PRINT = builtins.print
    patched_print._h3_original_print = _ORIGINAL_PRINT
    builtins.print = patched_print

    if not getattr(logging, "_h3_multishot_advance_record_factory", False):
        _ORIGINAL_RECORD_FACTORY = logging.getLogRecordFactory()

        def record_factory(*args, **kwargs):
            record = _ORIGINAL_RECORD_FACTORY(*args, **kwargs)
            if isinstance(record.msg, str):
                record.msg = _normalise_text(record.msg)
            return record

        logging.setLogRecordFactory(record_factory)
        logging._h3_multishot_advance_record_factory = True

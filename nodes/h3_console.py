"""Console output helpers for Multishot Advance."""

from __future__ import annotations

import builtins
import logging
import re
import sys

PREFIX = "[Multishot-Advance]"
CYAN = "\033[96m"
RESET = "\033[0m"

# KursatAs 2026-08-24: Color only this package's exact prefix; broad H3
# matching can incorrectly relabel console output from unrelated node packs.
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


def h3_console_banner(*lines):
    # KursatAs 2026-08-24: Keep startup identity aligned and fully cyan without
    # routing banner rows through the normal per-message prefix.
    content = [str(line) for line in lines]
    if not content:
        return
    text_width = max(len(line) for line in content)
    side_padding = 4
    border = "━" * (text_width + (side_padding * 2) + 2)
    rows = [border]
    rows.extend(
        f"━{' ' * side_padding}{line.ljust(text_width)}"
        f"{' ' * side_padding}━"
        for line in content
    )
    rows.append(border)
    (_ORIGINAL_PRINT or builtins.print)(f"{CYAN}{chr(10).join(rows)}{RESET}")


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

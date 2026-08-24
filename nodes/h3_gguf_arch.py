"""Register the MiniMax H3 architecture in ComfyUI-GGUF at runtime."""

import sys

from .h3_console import h3_console_info, h3_console_warning

ARCH = "minimax_h3"
_done = False


def _find_gguf_loader():
    """The ComfyUI-GGUF loader module, whatever mangled name it loaded under."""
    for mod in list(sys.modules.values()):
        if mod is None:
            continue
        try:
            if (hasattr(mod, "IMG_ARCH_LIST") and hasattr(mod, "TXT_ARCH_LIST")
                    and isinstance(getattr(mod, "IMG_ARCH_LIST"), set)):
                return mod
        except Exception:
            continue
    return None


def ensure_minimax_arch(quiet=False):
    """Add `minimax_h3` to ComfyUI-GGUF's IMG_ARCH_LIST. Safe to call repeatedly."""
    global _done
    if _done:
        return True
    mod = _find_gguf_loader()
    if mod is None:
        if not quiet:
            h3_console_info(
                "ComfyUI-GGUF not loaded yet - deferring the minimax_h3 "
                "architecture patch until a GGUF is actually loaded.")
        return False
    try:
        if ARCH not in mod.IMG_ARCH_LIST:
            mod.IMG_ARCH_LIST.add(ARCH)
            h3_console_info(
                "taught ComfyUI-GGUF the '%s' architecture (in memory; "
                "no files modified)", ARCH)
        _done = True
        return True
    except Exception as e:
        h3_console_warning(
            "could not patch ComfyUI-GGUF's architecture list (%s). "
            "MiniMax-H3 DiT GGUFs will fail to load with \"Unexpected "
            "architecture type\"; as a fallback run apply_gguf_arch_patch.py "
            "from this pack's folder.", e)
        return False


ensure_minimax_arch(quiet=True)

"""MiniMax-H3 Multishot Advance node pack.

Every optional module is imported defensively. One module failing (a
missing third-party dependency, a ComfyUI API change) must not take the
whole pack down with it - otherwise every node vanishes from the menu at
once and saved workflows open as a wall of red boxes.
"""

from .nodes.h3_console import (h3_console_info, h3_console_warning,
                               install_console_patch)

install_console_patch()
from .nodes import h3_multishot_sampler as _core

# KursatAs 2026-08-23: keep the runtime version aligned with package metadata.
__version__ = "1.2.1"
VERSION = __version__
WEB_DIRECTORY = "web/js"
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS",
           "WEB_DIRECTORY", "__version__", "VERSION"]


def _advance_key(key):
    key = str(key)
    # KursatAs 2026-08-19: allow new Advance-native nodes to keep their
    # exact public node id instead of receiving a second Advance suffix.
    return key if (key.endswith("Advance")
                   or key.startswith("MultishotAdvance")) else f"{key}Advance"


def _advance_display(key, name):
    name = str(name or key)
    if name.startswith("[deprecated]"):
        return None
    # KursatAs 2026-08-20: nodes with a product-level Multishot Advance name
    # own their exact menu label.
    if name.startswith("Multishot Advance "):
        return name
    # KursatAs 2026-08-18: allow nodes to opt into an exact Advance
    # display name instead of the package-wide "Multishot Advance ..." prefix.
    if name.endswith(" Advance"):
        return name
    if name.startswith("H3 "):
        return "Multishot Advance " + name[3:]
    return "Multishot Advance " + name


def _advance_class(name, cls):
    return type(name, (cls,), {
        "__module__": cls.__module__,
        "__doc__": cls.__doc__,
    })


def _register(mapping, display_mapping):
    for key, cls in (mapping or {}).items():
        adv_key = _advance_key(key)
        if adv_key is None:
            continue
        display = _advance_display(key, (display_mapping or {}).get(key))
        if display is None:
            continue
        NODE_CLASS_MAPPINGS[adv_key] = _advance_class(adv_key, cls)
        NODE_DISPLAY_NAME_MAPPINGS[adv_key] = display


def _merge(modname):
    try:
        mod = __import__(f"{__name__}.nodes.{modname}", fromlist=["*"])
    except Exception as e:                                # pragma: no cover
        h3_console_warning("%s not loaded (%s) - its nodes are unavailable; "
                           "the rest of the pack still works", modname, e)
        return
    _register(getattr(mod, "NODE_CLASS_MAPPINGS", {}),
              getattr(mod, "NODE_DISPLAY_NAME_MAPPINGS", {}))


_register(_core.NODE_CLASS_MAPPINGS, _core.NODE_DISPLAY_NAME_MAPPINGS)


for _m in ("h3_multiloader",     # complete MiniMax-H3 stack loader
           "h3_prompt_builder",  # reusable subject/retention prompt builder
           "h3_markdown_preview",# markdown/text preview display
           "h3_video_save_player",# stable H3 video save/player output
           "h3_project",         # project manifest and future cache workspace
           "h3_cartridge",       # portable character cartridges
           "h3_episode_tools",   # Multishot Advance Controls
           "h3_speed_boosters"): # switch panel for optional accelerators
    _merge(_m)

# Teaches ComfyUI-GGUF the minimax_h3 architecture, in memory, at startup.
# apply_gguf_arch_patch.py is the on-disk fallback for installs where this
# import cannot reach ComfyUI-GGUF. Harmless when GGUF is not installed.
try:
    from .nodes import h3_gguf_arch          # noqa: F401
except Exception as _e:                                   # pragma: no cover
    h3_console_info("GGUF arch hook not installed (%s). Safetensors "
                    "checkpoints are unaffected; for GGUF, install "
                    "ComfyUI-GGUF and run apply_gguf_arch_patch.py once.", _e)

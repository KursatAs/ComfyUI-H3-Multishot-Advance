"""Defensively registered MiniMax H3 Multishot Advance node pack."""

from .nodes.h3_console import (h3_console_banner, h3_console_info,
                               h3_console_warning, install_console_patch)

install_console_patch()
from .nodes import h3_multishot_sampler as _core

# KursatAs 2026-09-01: keep the runtime version aligned for the DOM overlay fix.
__version__ = "1.3.3"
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
        wrapped = _advance_class(adv_key, cls)
        if display is None:
            # KursatAs 2026-08-28: Keep renamed node ids readable by existing
            # workflows without advertising a duplicate in the add-node menu.
            wrapped.DEPRECATED = True
            NODE_CLASS_MAPPINGS[adv_key] = wrapped
            continue
        NODE_CLASS_MAPPINGS[adv_key] = wrapped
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


for _m in ("h3_multiloader",
           "h3_prompt_builder",
           "h3_ai_scenario_director",
           "h3_markdown_preview",
           "h3_video_save_player",
           "h3_project",
           "h3_project_cache_preview",
           "h3_cartridge",
           "h3_episode_tools",
           "h3_speed_boosters"):
    _merge(_m)

# KursatAs 2026-08-23: Register MiniMax H3 with ComfyUI-GGUF at startup;
# apply_gguf_arch_patch.py remains the fallback for unreachable imports.
try:
    from .nodes import h3_gguf_arch          # noqa: F401
except Exception as _e:                                   # pragma: no cover
    h3_console_info("GGUF arch hook not installed (%s). Safetensors "
                    "checkpoints are unaffected; for GGUF, install "
                    "ComfyUI-GGUF and run apply_gguf_arch_patch.py once.", _e)


# KursatAs 2026-08-24: Announce only after every available node module has
# completed registration, so the displayed total reflects the active pack.
h3_console_banner(
    "H3-Multishot-Advance  ->  %d Nodes Loaded" % sum(
        not getattr(cls, "DEPRECATED", False)
        for cls in NODE_CLASS_MAPPINGS.values()),
    "https://github.com/KursatAs/ComfyUI-H3-Multishot-Advance",
)

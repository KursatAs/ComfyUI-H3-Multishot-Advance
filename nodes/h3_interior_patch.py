"""Resolve interior MiniMax H3 keyframe support without patching ComfyUI."""

import inspect

from .h3_console import h3_console_info


_LEGACY_PATCH_MARK = "_h3_interior_keyframes_patched"
_MOTION_CONTEXT_LAYOUT_MARK = "_h3_motion_context_layout_patch"
_state = {"done": False, "ok": False, "msg": ""}


class _ShapeProbe:
    """Minimal latent stand-in; PackedLayout only needs its shape."""

    shape = (1, 24, 1, 4, 4)


def _motion_context_status():
    """Report Motion-Context registration separately from layout ownership."""
    registered = None
    layout_owner = None
    try:
        import nodes

        mappings = getattr(nodes, "NODE_CLASS_MAPPINGS", {}) or {}
        cls = mappings.get("MiniMaxH3MotionContext")
        if cls is not None:
            registered = (getattr(cls, "__module__", None)
                          or "MiniMaxH3MotionContext")
    except Exception:
        pass

    try:
        import comfy.ldm.minimax.model as minimax_model

        layout_cls = getattr(minimax_model, "PackedLayout", None)
        init = getattr(layout_cls, "__init__", None)
        if (getattr(init, _MOTION_CONTEXT_LAYOUT_MARK, False)
                or getattr(layout_cls,
                           _MOTION_CONTEXT_LAYOUT_MARK, False)):
            layout_owner = (getattr(init, "__module__", None)
                            or "Motion-Context runtime patch")
    except Exception:
        pass
    return {"registered": registered, "layout": layout_owner}


def _motion_context_present():
    """Return the active Motion-Context layout owner, if one exists."""
    return _motion_context_status()["layout"]


def _probe_core_interior_anchors(layout_cls):
    """Exercise one non-endpoint keyframe against the live PackedLayout."""
    try:
        params = inspect.signature(layout_cls.__init__).parameters
    except Exception as err:
        return False, "PackedLayout signature is unavailable (%s)" % err

    kwargs = {
        "keyframes": [{
            "resolved_frame_index": 3,
            "latent": _ShapeProbe(),
        }],
    }
    # KursatAs 2026-08-28: Legacy layouts expose frame_count. Passing a real
    # count lets an already-installed compatible owner prove itself, while an
    # unmodified first/last-only layout rejects the interior frame normally.
    if "frame_count" in params:
        kwargs["frame_count"] = 17

    try:
        layout = layout_cls(7, 4, 4, 4, 2, **kwargs)
    except Exception as err:
        return False, "interior keyframe probe was rejected (%s)" % err

    segments = getattr(layout, "segments", None)
    if segments is not None:
        has_condition = any(
            len(segment) >= 3 and segment[2] == "cond"
            for segment in segments
        )
        if not has_condition:
            return False, "PackedLayout accepted the probe but emitted no condition rows"
    return True, "live PackedLayout accepted an interior keyframe"


def ensure_interior_keyframes(verbose=True):
    """Return the live capability status without modifying the H3 runtime."""
    if _state["done"]:
        return _state["ok"], _state["msg"]
    _state["done"] = True

    motion_context = _motion_context_status()
    if motion_context["layout"]:
        _state["ok"] = True
        _state["msg"] = (
            "interior anchors are provided by %s; no Multishot Advance "
            "runtime patch is needed" % motion_context["layout"])
        if verbose:
            h3_console_info(_state["msg"])
        return _state["ok"], _state["msg"]

    try:
        import comfy.ldm.minimax.model as minimax_model
    except Exception as err:                                 # pragma: no cover
        _state["msg"] = "MiniMax H3 layout is unavailable (%s)" % err
        return _state["ok"], _state["msg"]

    layout_cls = getattr(minimax_model, "PackedLayout", None)
    if layout_cls is None:
        _state["msg"] = "MiniMax H3 PackedLayout is unavailable"
        return _state["ok"], _state["msg"]

    if (getattr(layout_cls, _LEGACY_PATCH_MARK, False)
            or getattr(getattr(layout_cls, "__init__", None),
                       _LEGACY_PATCH_MARK, False)):
        _state["ok"] = True
        _state["msg"] = (
            "interior anchors are provided by an existing layout owner; "
            "no Multishot Advance runtime patch is needed")
    else:
        _state["ok"], detail = _probe_core_interior_anchors(layout_cls)
        if _state["ok"]:
            _state["msg"] = (
                "ComfyUI provides native interior keyframe anchors; "
                "capability probe passed")
        else:
            _state["msg"] = (
                "%s. Update ComfyUI to a build with native MiniMax H3 "
                "interior anchors, or install a compatible Motion-Context "
                "provider. First/last anchors remain available." % detail)

    if verbose:
        h3_console_info(_state["msg"])
    return _state["ok"], _state["msg"]

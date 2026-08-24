# -*- coding: utf-8 -*-
"""Safe backend route registration for Multishot Advance."""

from __future__ import annotations


try:
    from .h3_console import h3_console_warning as _h3_console_warning
except Exception:
    try:
        from h3_console import h3_console_warning as _h3_console_warning
    except Exception:
        def _h3_console_warning(message, *args):
            try:
                message = str(message) % args if args else str(message)
            except Exception:
                message = " ".join([str(message), *map(str, args)])
            print("[Multishot-Advance] WARNING: " + message, flush=True)

try:
    from .h3_notify import h3_warning as _h3_warning
except Exception:
    try:
        from h3_notify import h3_warning as _h3_warning
    except Exception:
        def _h3_warning(*_args, **_kwargs):
            return False


_H3_ROUTE_WARNED_GROUPS = set()
_H3_ROUTE_GROUP_STATUS = {}


def _h3_route_group_key(group):
    return str(group or "backend").strip() or "backend"


def _h3_route_handler_name(handler):
    module = str(getattr(handler, "__module__", "") or "")
    name = str(
        getattr(handler, "__qualname__", "")
        or getattr(handler, "__name__", "")
        or type(handler).__name__)
    return "%s.%s" % (module, name) if module else name


def _h3_route_same_handler(left, right):
    if left is right:
        return True
    return (
        str(getattr(left, "__module__", "") or "")
        == str(getattr(right, "__module__", "") or "")
        and str(getattr(left, "__qualname__", "") or "")
        == str(getattr(right, "__qualname__", "") or "")
    )


def _h3_route_definition(item):
    method = str(getattr(item, "method", "") or "").upper()
    path = str(getattr(item, "path", "") or "")
    handler = getattr(item, "handler", None)
    if not path:
        resource = getattr(item, "resource", None)
        path = str(getattr(resource, "canonical", "") or "")
    if not method or not path:
        return None
    return method, path, handler


def _h3_route_existing(prompt_server, route_table):
    found = {}
    try:
        route_entries = list(route_table)
    except Exception as exc:
        raise RuntimeError(
            "ComfyUI route table cannot be inspected: %s" % exc) from exc
    sources = [route_entries]
    app = getattr(prompt_server, "app", None)
    router = getattr(app, "router", None)
    routes = getattr(router, "routes", None)
    if callable(routes):
        try:
            sources.append(routes())
        except Exception:
            pass
    for source in sources:
        try:
            entries = list(source)
        except Exception:
            continue
        for item in entries:
            definition = _h3_route_definition(item)
            if definition is None:
                continue
            method, path, handler = definition
            found.setdefault((method, path), []).append(handler)
    return found


def h3_route_warning_once(group, detail):
    """Report one non-fatal route warning per feature group."""
    key = _h3_route_group_key(group)
    if key in _H3_ROUTE_WARNED_GROUPS:
        return False
    _H3_ROUTE_WARNED_GROUPS.add(key)
    detail = str(detail or "unknown backend route error").strip()
    message = (
        "%s backend routes are unavailable: %s. Related browser controls "
        "may not work until ComfyUI is restarted after the conflict or API "
        "problem is resolved." % (key, detail))
    _h3_console_warning(message)
    _h3_warning(
        message,
        title="Multishot Advance: backend route unavailable",
        tag="H3Routes:" + "".join(
            char.lower() if char.isalnum() else "-" for char in key
        ).strip("-"),
    )
    return True


def _h3_route_specs(route_specs):
    normalized = []
    requested = {}
    for spec in route_specs or ():
        if not isinstance(spec, (list, tuple)) or len(spec) != 3:
            raise ValueError("route entries must be (method, path, handler)")
        method = str(spec[0] or "").strip().upper()
        path = str(spec[1] or "").strip()
        handler = spec[2]
        if not method or not path.startswith("/") or not callable(handler):
            raise ValueError("route method, absolute path and handler are required")
        key = method, path
        previous = requested.get(key)
        if previous is not None:
            if _h3_route_same_handler(previous, handler):
                continue
            raise ValueError(
                "route group declares %s %s more than once" % key)
        requested[key] = handler
        normalized.append((method, path, handler))
    if not normalized:
        raise ValueError("route group contains no routes")
    return normalized


def h3_register_route_group(group, route_specs):
    """Register a route group without making node import a hard failure."""
    key = _h3_route_group_key(group)
    try:
        specs = _h3_route_specs(route_specs)
        from server import PromptServer

        prompt_server = getattr(PromptServer, "instance", None)
        route_table = getattr(prompt_server, "routes", None)
        if prompt_server is None or route_table is None:
            raise RuntimeError("ComfyUI PromptServer route table is unavailable")

        existing = _h3_route_existing(prompt_server, route_table)
        pending = []
        duplicates = []
        conflicts = []
        for method, path, handler in specs:
            owners = existing.get((method, path), [])
            if not owners:
                pending.append((method, path, handler))
                continue
            if all(owner is not None
                   and _h3_route_same_handler(owner, handler)
                   for owner in owners):
                duplicates.append((method, path))
                continue
            owner_names = sorted({
                _h3_route_handler_name(owner)
                for owner in owners if owner is not None
            })
            conflicts.append((method, path, owner_names))

        registrars = {}
        for method, _path, _handler in pending:
            registrar = getattr(route_table, method.lower(), None)
            if not callable(registrar):
                raise RuntimeError(
                    "ComfyUI route table has no '%s' registrar" % method.lower())
            registrars[method] = registrar

        # KursatAs 2026-08-24: RouteTableDef stores pending definitions in a
        # list. If a future registrar fails mid-group, remove only this call's
        # additions so ComfyUI never receives a half-registered feature API.
        route_items = getattr(route_table, "_items", None)
        checkpoint = len(route_items) if isinstance(route_items, list) else None
        try:
            for method, path, handler in pending:
                registrars[method](path)(handler)
        except Exception:
            if checkpoint is not None:
                del route_items[checkpoint:]
            raise

        if conflicts:
            detail = "; ".join(
                "%s %s is already owned by %s" % (
                    method, path, ", ".join(owners) or "another handler")
                for method, path, owners in conflicts)
            h3_route_warning_once(key, detail)

        status = {
            "ok": not conflicts,
            "registered": len(pending),
            "duplicates": len(duplicates),
            "conflicts": len(conflicts),
        }
        _H3_ROUTE_GROUP_STATUS[key] = status
        return dict(status)
    except Exception as exc:
        status = {
            "ok": False,
            "registered": 0,
            "duplicates": 0,
            "conflicts": 0,
            "error": str(exc),
        }
        _H3_ROUTE_GROUP_STATUS[key] = status
        h3_route_warning_once(key, str(exc))
        return dict(status)


def h3_route_group_status(group):
    return dict(_H3_ROUTE_GROUP_STATUS.get(_h3_route_group_key(group), {}))

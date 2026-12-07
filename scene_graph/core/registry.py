"""Name-based lookup for interchangeable methods (for example merge methods).

    from scene_graph.core.registry import register, get

    @register("merge", "text_basic")
    class TextBasic: ...

    method_class = get("merge", "text_basic")
"""

_REGISTRY = {}


def register(kind, name):
    """Class or function decorator that records an implementation under (kind, name)."""
    def decorator(target):
        entries = _REGISTRY.setdefault(kind, {})
        if name in entries and entries[name] is not target:
            raise ValueError(f"{kind} '{name}' is already registered")
        entries[name] = target
        return target
    return decorator


def get(kind, name):
    try:
        return _REGISTRY[kind][name]
    except KeyError:
        known = ", ".join(names(kind)) or "none"
        raise KeyError(f"Unknown {kind} '{name}'. Registered: {known}") from None


def names(kind):
    return sorted(_REGISTRY.get(kind, {}))

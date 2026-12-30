"""Wiring check: plain code, no model. Every rule name, definition name and card name that a ticket mentions must resolve to text
inside that same ticket. A name that does not is a wiring fault, not a spec gap: the ticket was built without it."""
import re

_WORD = {}


def _rx(names):
    key = tuple(sorted(names))
    if key not in _WORD:
        _WORD[key] = re.compile(r"(?<![A-Za-z0-9_])(%s)(?![A-Za-z0-9_])" % "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))) if names else None
    return _WORD[key]


def universe(W, shapes):
    """The names a spec defines: rule ids, definition names, card names."""
    return {"rule": set(W.get("rule_cards", {})), "definition": set(((shapes or {}).get("definitions")) or {}),
            "card": set((W.get("scopes") or {}).get("cards", []))}


def _walk(x, f):
    if isinstance(x, dict):
        for v in x.values():
            _walk(v, f)
    elif isinstance(x, (list, tuple)):
        for v in x:
            _walk(v, f)
    elif isinstance(x, str):
        f(x)


def _find(x, key, out):
    if isinstance(x, dict):
        for k, v in x.items():
            if k == key:
                out.append(v)
            _find(v, key, out)
    elif isinstance(x, (list, tuple)):
        for v in x:
            _find(v, key, out)


def resolved(frame):
    """Names whose text this frame carries."""
    r = {"rule": set(), "definition": set(), "card": set()}
    loaded = frame.get("loaded") or {}
    for k in ("rules", "reference_rules"):
        if isinstance(loaded.get(k), dict):
            r["rule"] |= set(loaded[k])
    found = []
    _find(frame, "definitions", found)
    for d in found:
        if isinstance(d, dict):
            r["definition"] |= set(d)
    if isinstance(loaded.get("cards"), list):
        r["card"] |= set(loaded["cards"])
    if isinstance(loaded.get("modules"), dict):
        r["card"] |= set(loaded["modules"])
    return r


def dangling(frame, uni):
    """[(kind, name)] mentioned in the frame's text and not resolved in it."""
    have, seen = resolved(frame), {k: set() for k in uni}
    for kind, names in uni.items():
        rx = _rx(names)
        if rx is None:
            continue
        _walk(frame, lambda s, rx=rx, kind=kind: seen[kind].update(m.group(1) for m in rx.finditer(s)))
    return sorted((k, n) for k, ns in seen.items() for n in ns - have[k])

"""Lovelace, V1 part: plain code, no model, one place per kind of switch. She is consulted before a slice moves and before a
healing dispatch. She answers two things: did the step do its own job (the charge), and did it move the whole forward.
Flow = yes and yes. She never overrules a false charge, never ends a run, never starts or stops anything but the move it was asked about."""


def _empty(v):
    return v is None or v == "" or v == [] or v == {}


def present(value, port):
    """Is this slice a usable supply for a receiver's port?"""
    if _empty(value):
        return False
    if port == "shapes":
        inner = value.get("shapes") if isinstance(value, dict) else None
        return isinstance(inner, dict) and not _empty(inner.get("definitions"))
    return True


def at_switch(charge, receivers, value, remaining_after, remaining_before, repeat):
    """charge: the box's computed charge. receivers: [(node, port)] that need this slice. Returns (verdict, failed questions)."""
    failed = []
    if charge is not True:
        failed.append("own job: charge is not true")
    unmet = [(m, p) for m, p in receivers if not present(value, p)]
    if unmet:
        failed.append("moved the whole forward: %s needs %s and it is not in this slice" % unmet[0])
    if repeat:
        failed.append("moved the whole forward: identical slice hash was refused already")
    elif not (remaining_after < remaining_before):
        failed.append("moved the whole forward: no fewer nodes to charge")
    return ("flow" if not failed else "trough"), failed


def at_heal(slice_hash, why, inputs, last):
    """last: what the previous dispatch to this node was, (slice_hash, why, inputs) or None. Identical = skip to the next level."""
    if last is not None and last == (slice_hash, why, inputs):
        return "trough", ["moved the whole forward: slice, finding and inputs are identical to the last attempt"]
    return "flow", []

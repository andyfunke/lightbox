"""Shape definitions of the cross-card boundaries: plain code, no model.

definition = {"fields": [{"name", "type", "required"}], "example": {...}}   type: string number boolean list object any
"""
TYPES = {"string": str, "number": (int, float), "boolean": bool, "list": list, "object": dict, "any": object}


def example_problems(name, d):
    if not isinstance(d, dict) or not isinstance(d.get("fields"), list) or not isinstance(d.get("example"), dict):
        return ["%s: needs fields (list) and example (object)" % name]
    out, seen = [], set()
    for f in d["fields"]:
        if not isinstance(f, dict) or f.get("type") not in TYPES or not isinstance(f.get("name"), str):
            out.append("%s: bad field %r" % (name, f)); continue
        seen.add(f["name"])
        if f["name"] not in d["example"]:
            if f.get("required", True):
                out.append("%s: example lacks required field %s" % (name, f["name"]))
            continue
        v = d["example"][f["name"]]
        if f["type"] == "number" and isinstance(v, bool) or not isinstance(v, TYPES[f["type"]]):
            out.append("%s: example field %s is not %s" % (name, f["name"], f["type"]))
    out += ["%s: example has undeclared field %s" % (name, k) for k in d["example"] if k not in seen]
    return out


def problems(shapes, cards, edges, outputs=None):
    """shapes = {"definitions": {name: def}, "edges": {"A>B": [names]}}. outputs = {card: definition name its export returns}:
    every edge out of a card must carry that card's output definition (one definition where an output feeds an input)."""
    defs, em = (shapes or {}).get("definitions") or {}, (shapes or {}).get("edges") or {}
    out = []
    for n, d in defs.items():
        out += example_problems(n, d)
    calls = (shapes or {}).get("calls")
    if calls is not None:
        for c in cards:
            e = calls.get(c)
            if not isinstance(e, dict) or not e.get("function") or e.get("form") not in ("positional", "single_object") or not isinstance(e.get("args"), list):
                out.append("calls: %s needs function, form (positional or single_object) and args" % c)
                continue
            out += ["calls: %s arg names undefined shape %s" % (c, a.get("definition")) for a in e["args"] if a.get("definition") not in defs and a.get("definition") not in TYPES]
            if e.get("returns") not in defs:
                out.append("calls: %s returns undefined shape %s" % (c, e.get("returns")))
    for r, rc in ((shapes or {}).get("recipes") or {}).items():
        if not isinstance(rc, dict) or not rc.get("text") or "example" not in rc:
            out.append("recipes: %s needs text and example" % r)
    for a, b in edges:
        k = "%s>%s" % (a, b)
        names = em.get(k) or []
        if not names:
            out.append("edge %s has no shape" % k)
        out += ["edge %s names undefined shape %s" % (k, x) for x in names if x not in defs]
        if outputs and outputs.get(a) and outputs[a] not in names:
            out.append("edge %s does not carry %s's output shape %s" % (k, a, outputs[a]))
    return out

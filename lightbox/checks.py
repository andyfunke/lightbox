"""Computed checks: the charge. A check returns None (charged) or a reason (not charged).

A charge is computed by the box from the ticket, the rules, the frozen tests or the host's own runs,
never from a copy of the slice and never from the worker's word. A worker's own `charge` field is ignored.
"""
import ast

GATES = ["G1", "G2", "G3", "G4", "G5", "G6"]


def _s(x):
    return isinstance(x, str) and x.strip() != ""


def _tree(t):
    return isinstance(t, dict) and _s(t.get("title")) and all(_tree(x) for x in t.get("children", []))


def shape_problem(shape, payload):
    """shape: {field: type}. Types: str, nonempty_str, list, dict, true, any, tree."""
    if not shape:
        return None
    for k, t in shape.items():
        if k not in payload:
            return "shape: %s is missing" % k
        v = payload[k]
        ok = {"str": isinstance(v, str), "nonempty_str": _s(v), "list": isinstance(v, list), "dict": isinstance(v, dict),
              "true": v is True, "any": True, "tree": _tree(v)}.get(t)
        if ok is None:
            return "shape: unknown type %s" % t
        if not ok:
            return "shape: %s is not a %s" % (k, t)


def r_bound(c):
    p = c.payload
    if p.get("ticket") != c.frame["ticket"]:
        return "ticket is not the one issued"
    if not _s(p.get("evidence")):
        return "no evidence"
    if p.get("consumed") is not True:
        return "consumed is not true"


def r_output(c):
    if c.payload.get("output") != c.spec["output"]:
        return "output name is not the frame's"
    if c.payload.get("value") in (None, "", [], {}):
        return "no value"


def r_revision(c):
    if c.payload.get("revision") != c.frame["revision"]:
        return "revision is not the frame's"


def r_current(c):
    return None if c.payload.get("current") is True else "current is not true"


def leaves(t):
    if not t.get("children"):
        return [t]
    return [x for ch in t["children"] for x in leaves(ch)]


def _v(c):
    return c.payload.get("value") or {}


def admit_ok(c):
    e = _v(c).get("errors")
    return None if e == [] else "spec not admitted: %s" % (e,)


def _empty(v):
    return v is None or v == "" or v == [] or v == {}


def in_fields(c):
    """Charge gate on the receiving wire: every field the receiver needs is present and valid in what arrives."""
    got = c.frame.get("needs", {})
    for p in c.spec.get("require", ()):
        v = got.get(p)
        if p not in got or _empty(v) or (isinstance(v, dict) and v and all(_empty(x) for x in v.values())):
            return "missing field %s on the wire into %s" % (p, c.node)
        inner = v.get("shapes") if isinstance(v, dict) else None
        if p == "shapes" and _empty((inner or {}).get("definitions") if isinstance(inner, dict) else None):
            return "missing field shapes (no definitions) on the wire into %s" % c.node


def r_missing(c):
    """A missing item must name the rule it blocks (a rule id of this run). An item with none is a wish: dropped and logged."""
    m = c.payload.get("missing")
    if not isinstance(m, list) or not all(isinstance(x, str) and x for x in m):
        return "reply lacks the `missing` list (use [] when nothing is missing)"
    import re
    ids = set(c.box.W.get("rule_cards", {}))
    real, wish = [], []
    for x in m:
        (real if any(t in ids for t in re.findall(r"[A-Za-z]+\d+", x)) else wish).append(x)
    if wish:
        c.box._w({"t": "wish", "node": c.node, "items": wish})
    if real:
        return "missing: %s" % (real,)


def ports_ok(c):
    m = _v(c).get("missing")
    return None if m == [] else "shapes not usable: %s" % (m,)


def cases_cover(c):
    v = _v(c)
    if not v.get("sentences"):
        return "no sentences"
    if v.get("missing"):
        return "rules with no case: %s" % ",".join(v["missing"])


def tests_frozen(c):
    p = _v(c).get("problems")
    return None if p == [] else "tests not frozen: %s" % (p,)


def code_ok(c):
    files = _v(c).get("files")
    allowed = c.spec["loaded"]["allowed_files"]
    if not isinstance(files, dict) or sorted(files) != sorted(allowed):
        return "files are not exactly the allowed files"
    for path, src in files.items():
        try:
            ast.parse(src)
        except SyntaxError as ex:
            return "%s does not compile: %s" % (path, ex.msg)


def wire_ok(c):
    p = _v(c).get("problems")
    return None if p == [] else "crossing problems: %s" % (p,)


def suite_green(c):
    v = _v(c)
    if not v.get("total"):
        return "no tests ran"
    if v.get("failed") or v.get("errors"):
        return "%d red" % (v.get("failed", 0) + v.get("errors", 0))


def gates_pass(c):
    v = _v(c)
    bad = [g for g in GATES if not (isinstance(v.get(g), dict) and v[g].get("verdict") == "PASS")]
    return "gates not PASS: " + ",".join(bad) if bad else None


def findings_ok(c):
    f = _v(c).get("findings")
    if not isinstance(f, list):
        return "findings is not a list"
    if f:
        return "findings: %s" % ",".join(str(x.get("rule")) for x in f if isinstance(x, dict))


def root_green(c):
    return None if _v(c).get("green") is True else "root is not green"


CHECKS = {"R.bound": r_bound, "R.output": r_output, "R.revision": r_revision, "R.current": r_current,
          "shape": lambda c: None, "admit.ok": admit_ok, "ports.ok": ports_ok, "in.fields": in_fields, "R.missing": r_missing, "cases.cover": cases_cover, "tests.frozen": tests_frozen,
          "code.ok": code_ok, "wire.ok": wire_ok, "suite.green": suite_green, "gates.pass": gates_pass,
          "findings.ok": findings_ok, "root.green": root_green}


# ---- who owns a failure: code decides ----
def _first_card(box, text):
    cards = box.W["scopes"]["cards"]
    hit = [c for c in cards if box.nodes["code:" + c]["loaded"]["allowed_files"][0][:-3] in text]
    return ("code:" + hit[-1]) if hit else None      # downstream-most card named in the failure text


def red_owner(c):
    """Each red goes to the card its test file belongs to. A red in the ROOT test goes to the cards named in its text
    (the modules whose interface it crosses), or to every card when none is named. Every such card is healed."""
    v = (c.payload or {}).get("value") or {}
    cards = c.box.W["scopes"]["cards"]
    own = set()
    for r in v.get("red", []):
        f = r.get("file", "")
        card = next((k for k in cards if f.endswith("test_%s.py" % k.lower())), None)
        if card:
            own.add(card)
            continue
        text = r.get("text", "")
        hit = [k for k in cards if c.box.nodes["code:" + k]["loaded"]["allowed_files"][0][:-3] in text]
        own.update(hit or cards)
    out = ["code:" + k for k in cards if k in own]
    return out or None


def gate_owner(c):
    for g in GATES:
        x = ((c.payload or {}).get("value") or {}).get(g) or {}
        if x.get("verdict") != "PASS" and x.get("owner") in c.box.W["scopes"]["cards"]:
            return "code:" + x["owner"]
    return None


def rule_owner(c):
    for f in ((c.payload or {}).get("value") or {}).get("findings", []):
        card = c.box.W["rule_cards"].get(f.get("rule"))
        if card in c.box.W["scopes"]["cards"]:
            return "code:" + card
    return None


OWNERS = {"red_owner": red_owner, "gate_owner": gate_owner, "rule_owner": rule_owner}

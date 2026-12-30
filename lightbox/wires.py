"""What each wire node computes. Pure code over the content the box handed it. No model."""
import ast, hashlib, json
from .checks import leaves


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def topo(cards, edges):
    indeg = {c: 0 for c in cards}
    for a, b in edges:
        indeg[b] += 1
    out, q = [], [c for c in cards if indeg[c] == 0]
    while q:
        c = q.pop(0); out.append(c)
        for a, b in edges:
            if a == c:
                indeg[b] -= 1
                if indeg[b] == 0:
                    q.append(b)
    return out if len(out) == len(cards) else None


def install(f, h):
    return {"universe": sha(json.dumps(f["loaded"]["spec"], sort_keys=True))}


def admit(f, h):
    s, e = f["loaded"]["spec"], []
    cards = s["cards"]
    if len(set(cards)) != len(cards): e.append("duplicate cards")
    for r, v in s["rules"].items():
        if v.get("card") not in (None, "ROOT", *cards): e.append("rule %s names an unknown card" % r)
    for a, b in s["edges"]:
        if a not in cards or b not in cards: e.append("edge %s>%s names an unknown card" % (a, b))
    if any(c not in s["modules"] for c in cards): e.append("a card has no module")
    if not e and topo(cards, [tuple(x) for x in s["edges"]]) is None: e.append("crossings form a cycle")
    return {"errors": e, "commission": f["needs"]["universe"]["universe"]}


def port_contract(f, h):
    """Extract the shapes section of the spec; plain code checks it. Every cross-card edge needs named, valid definitions."""
    from .shapes import problems
    s = f["loaded"]["spec"]
    sh = s.get("shapes") or {}
    edges = [tuple(e) for e in f["loaded"]["crossings"]]
    missing = problems(sh, s["cards"], edges, sh.get("outputs")) if edges else []
    return {"ports": ["%s>%s" % e for e in edges], "shapes": {"definitions": sh.get("definitions") or {}, "edges": sh.get("edges") or {}}, "missing": missing}


def epochs(f, h):
    s = f["loaded"]["spec"]
    return {"order": topo(s["cards"], [tuple(e) for e in s["edges"]]), "ports": f["needs"]["expected_ports"]["ports"]}


def born_cases(f, h):
    tree = f["needs"]["case_list"]
    ls = leaves(tree)
    sent = {str(i + 1): {k: x.get(k) for k in ("title", "spec", "given", "when", "then")} for i, x in enumerate(ls)}
    have = {x.get("spec") for x in ls}
    return {"sentences": sent, "missing": [r for r in f["loaded"]["rules"] if r not in have]}


def born_tests(f, h):
    t, sent, scope = f["needs"]["test_candidate"], f["needs"]["sentences"]["sentences"], f["loaded"]["scope"]
    files, covers, problems = t.get("files") or {}, t.get("covers") or {}, []
    want = "tests/test_%s.py" % scope.lower()
    if sorted(files) != [want]: problems.append("test file must be exactly " + want)
    names = set()
    for p, src in files.items():
        try:
            names |= {n.name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef)}
        except SyntaxError as ex:
            problems.append("%s does not parse: %s" % (p, ex.msg))
    if sorted(covers) != sorted(sent): problems.append("covers must name exactly the sentences")
    if any(v not in names for v in covers.values()): problems.append("a covered test is not defined")
    if not problems:   # red against blank: with no code at all, nothing may pass
        r = h.run_pytest({}, files)
        if r["passed"]: problems.append("%d tests pass against blank code" % r["passed"])
    return {"files": files, "frozen": {p: sha(s) for p, s in files.items()}, "problems": problems}


def join(f, h):
    return dict(f["needs"]["code"])


def qualify(f, h):
    return {"files": f["needs"]["candidate"]["files"], "tests": f["needs"]["frozen_tests"]["files"]}


def wire(f, h):
    d = f["needs"]["deliveries"]
    return {"problems": [] if len(d) == 2 and all(v.get("files") for v in d.values()) else ["a crossing side delivered no files"]}


def collect(f, h):
    files = {}
    for v in f["needs"]["deliveries"].values():
        files.update(v["files"])
    return {"files": files}


def run_suite(f, h):
    tests = {}
    for v in f["needs"]["frozen_tests"].values():
        tests.update(v["files"])
    return h.run_pytest(f["needs"]["app"]["files"], tests)


def root_join(f, h):
    n = f["needs"]
    g = all(isinstance(n["gates"].get(k), dict) and n["gates"][k].get("verdict") == "PASS" for k in ("G1", "G2", "G3", "G4", "G5", "G6"))
    return {"green": bool(n["report"].get("total")) and not n["report"].get("failed") and not n["report"].get("errors") and g
            and n["examiner"].get("findings") == []}


def reduce(f, h):
    return {"snapshot": {p: sha(s) for p, s in f["needs"]["app"]["files"].items()}, "files": f["needs"]["app"]["files"]}


def deliver(f, h):
    return {"artifact": f["needs"]["snapshot"]["files"]}


WIRES = {"install": install, "admit": admit, "port_contract": port_contract, "epochs": epochs, "born_cases": born_cases,
         "born_tests": born_tests, "join": join, "qualify": qualify, "wire": wire, "collect": collect, "run_suite": run_suite,
         "root_join": root_join, "reduce": reduce, "deliver": deliver}

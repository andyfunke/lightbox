"""The V1 track, as data: the 20 kinds of the rail, in order.

mode model = a model fills the node; wire = code only. needs name the port and where it comes from:
  loaded            held by the box from the start (rules of the scope, crossings, modules)
  kind@same         that kind at the same scope        kind@cards  every card's instance
  kind@all          every instance (cards and ROOT)    kind@edges  every edge's instance
  kind@up           the cards upstream of this card    kind@root   the ROOT instance
Dispatch and settle are the box itself (a node's ticket opens when its wire fires; the run ends only
when nothing is open), so they are not kinds.
"""
ENV = ("Reply one JSON object: ticket (copy it exactly), evidence (one sentence on what you did), consumed true, "
       "output (the output name below), revision (copy it), current true, value (as described), missing (a list of what you needed "
       "and were not given; [] when nothing). Begin each item with the rule id it blocks (for example \"R05: ...\"): an item that names no rule is a wish and is dropped. Never guess a missing item; list it.")
M, W = "model", "wire"
REFS = " `loaded.reference_rules` holds the other rules, for reading only: the rule you are given may refer to them; write nothing that covers them."
SHAPES = (" `needs.shapes` fixes the JSON layout of every boundary between cards (fields, types, an example). Follow it exactly; "
          "never invent another layout.")
STD = ["R.bound", "R.output", "R.revision", "R.current", "R.missing"]

KINDS = [
 dict(id="install", op="chiron.install", scope="root", mode=W, needs={"spec": "loaded"}, out="universe", checks=["shape"]),
 dict(id="admit", op="horus.admit", scope="root", mode=W, needs={"universe": "install@same", "spec": "loaded"}, out="commission", checks=["admit.ok"]),
 dict(id="port_contract", op="horus.port_contract", scope="root", mode=W, needs={"commission": "admit@same", "spec": "loaded"}, out="expected_ports", checks=["ports.ok"]),
 dict(id="epochs", op="horus.epochs", scope="root", mode=W, needs={"commission": "admit@same", "expected_ports": "port_contract@same", "spec": "loaded"}, out="epoch", checks=["shape"]),
 dict(id="hecate", op="hecate.enumerate", scope="each+root", mode=M, needs={"rules": "loaded", "epoch": "epochs@root"}, out="case_list",
      shape={"value": "tree"}, checks=STD,
      doc="Write the test cases for these rules from the rules only. value = a tree {title, children}; each leaf is "
          "{title, spec (the rule id it comes from), given, when, then}. Every rule id needs at least one leaf. Write no code."),
 dict(id="born_cases", op="horus.born", scope="each+root", mode=W, needs={"case_list": "hecate@same", "rules": "loaded"}, out="born_marks",
      checks=["cases.cover"], heals="hecate"),
 dict(id="testgen", op="megistus.testgen / megistus.root_integration_testgen", scope="each+root", mode=M,
      needs={"rules": "loaded", "sentences": "born_cases@same", "modules": "loaded", "shapes": "port_contract@root"}, out="test_candidate",
      shape={"value": "dict"}, checks=STD,
      doc="Lower each numbered sentence into one executable pytest test. value = {\"files\": {path: source}, \"covers\": "
          "{sentence number: test function name}}. Exactly one test file, at the path in `loaded.test_path`. Import the code "
          "under test by the module names in `loaded.modules`. Every sentence number needs a test."),
 dict(id="born_tests", op="horus.born", scope="each+root", mode=W, needs={"test_candidate": "testgen@same", "sentences": "born_cases@same"}, out="frozen_tests",
      checks=["tests.frozen"], heals="testgen"),
 dict(id="plan", op="megistus.lower_plan", scope="card", mode=M,
      needs={"rules": "loaded", "frozen_tests": "born_tests@same", "interfaces": "plan@up", "shapes": "port_contract@root"}, out="plan_candidate",
      shape={"value": "dict"}, checks=STD,
      doc="Write the plan for this card's code. value = {\"rules\": [every rule id of this card], \"interface\": the functions and classes "
          "this card exposes with signatures, \"steps\": [..]}. The interfaces of the upstream cards are in needs."),
 dict(id="code", op="megistus.lower_code", scope="card", mode=M,
      needs={"rules": "loaded", "plan_candidate": "plan@same", "frozen_tests": "born_tests@same", "interfaces": "plan@up", "modules": "loaded", "shapes": "port_contract@root"}, out="implementation_candidate",
      shape={"value": "dict"}, checks=STD + ["code.ok"],
      doc="Write the code that makes the frozen tests pass. Change no test. value = {\"files\": {path: source}} with only the "
          "paths in `loaded.allowed_files`."),
 dict(id="join", op="horus.epoch_join", scope="card", mode=W, needs={"code": "code@same"}, out="epoch_candidate", checks=["shape"]),
 dict(id="qualify", op="horus.epoch_qualify", scope="card", mode=W, needs={"candidate": "join@same", "frozen_tests": "born_tests@same"}, out="epoch_delivery", checks=["shape"]),
 dict(id="wire", op="horus.wire", scope="edge", mode=W, needs={"deliveries": "qualify@pair", "crossings": "loaded"}, out="wired_candidate", checks=["wire.ok"]),
 dict(id="collect", op="horus.swarm_collect", scope="root", mode=W, needs={"deliveries": "qualify@cards", "wired": "wire@edges"}, out="swarm_deliveries", checks=["shape"]),
 dict(id="run_suite", op="horus.run_suite", scope="root", mode=W, needs={"app": "collect@same", "frozen_tests": "born_tests@all"}, out="suite_run",
      checks=["suite.green"], owner_of="red_owner"),
 dict(id="gates", op="megistus.gates", scope="root", mode=M, needs={"rules": "loaded", "app": "collect@same", "report": "run_suite@same", "shapes": "port_contract@root"}, out="six_current_passes",
      shape={"value": "dict"}, checks=STD + ["gates.pass"], owner_of="gate_owner",
      doc="Judge the app against the rules on six gates G1..G6. value = {\"G1\": {\"verdict\": \"PASS\" or \"FAIL\", \"ground\": a sentence, "
          "\"owner\": the card to blame when FAIL, or null}, ...}. Judge from the report and the app."),
 dict(id="examiner", op="examiner.independent", scope="root", mode=M, needs={"rules": "loaded", "app": "collect@same", "shapes": "port_contract@root"}, out="examiner_report",
      shape={"value": "dict"}, checks=STD + ["findings.ok"], owner_of="rule_owner",
      doc="Examine the app against the rules, independent of its writers. value = {\"findings\": [{\"rule\": rule id, \"why\": text}], "
          "\"witness\": a sentence}. An empty list means every rule is met."),
 dict(id="root_join", op="horus.root_join", scope="root", mode=W, needs={"report": "run_suite@same", "gates": "gates@same", "examiner": "examiner@same"}, out="root_qualified", checks=["root.green"]),
 dict(id="reduce", op="horus.reduce", scope="root", mode=W, needs={"qualified": "root_join@same", "app": "collect@same"}, out="release_snapshot", checks=["shape"]),
 dict(id="deliver", op="horus.deliver", scope="root", mode=W, needs={"snapshot": "reduce@same"}, out="artifact", checks=["shape"]),
]
ARIADNE = dict(doc="Name the first cause of the red row from the red row, what was tried and the code. value = {\"cause\": text}. Repair nothing.")


# Worker effort by attempt: first try, healing 1 low; healing 2 normal (reasoning on). Read by the carrier from the ticket.
EFFORT = ["low", "low", "normal"]


def _select(shapes, card, cards, extra=()):
    """Plain code: the definitions and recipes a card's own edges, output and calls reach (ROOT: every edge, output and call),
    then whatever those mention, until nothing new. Returns (definitions, recipes) names."""
    from .wiring import _rx, _walk
    defs, rec = shapes.get("definitions") or {}, shapes.get("recipes") or {}
    rx = _rx(set(defs))
    seed = set()
    for e, names in (shapes.get("edges") or {}).items():
        if card == "ROOT" or card in e.split(">"):
            seed |= set(names)
    for c, d in (shapes.get("outputs") or {}).items():
        if card == "ROOT" or c == card:
            seed.add(d)
    for c, call in (shapes.get("calls") or {}).items():
        if card == "ROOT" or c == card:
            seed |= {a["definition"] for a in call.get("args", [])} | {call.get("returns")}
    sel, rsel = {d for d in seed | set(extra) if d in defs}, set()
    def ments(x):
        got = set()
        if rx:
            _walk(x, lambda s: got.update(m.group(1) for m in rx.finditer(s)))
        return got
    while True:
        n = (len(sel), len(rsel))
        for d in list(sel):
            sel |= ments(defs[d])
        for r, v in rec.items():
            if r not in rsel and (ments(v) & sel):
                rsel.add(r)
        for r in list(rsel):
            sel |= ments(rec[r])
        if (len(sel), len(rsel)) == n:
            return sel, rsel


def build(spec, kinds=KINDS):
    """spec: {cards, edges, modules{card: file}, rules{id: {text, card|None}}}. Returns the wiring."""
    cards, edges, rules = spec["cards"], [tuple(e) for e in spec.get("edges", [])], spec["rules"]
    nodes, wires = {}, []
    inst = {}
    for k in kinds:
        sc = {"root": ["ROOT"], "card": list(cards), "each+root": list(cards) + ["ROOT"], "edge": ["%s>%s" % e for e in edges]}[k["scope"]]
        inst[k["id"]] = sc
        for s in sc:
            n = "%s:%s" % (k["id"], s)
            loaded = {"scope": s}
            mine = {r: v["text"] for r, v in rules.items() if v.get("card") == s or (s == "ROOT" and v.get("card") in (None, "ROOT"))}
            if k["id"] in ("gates", "examiner"):
                mine = {r: v["text"] for r, v in rules.items()}
            if "rules" in k["needs"]:
                loaded["rules"] = mine
                if s == "ROOT" and k["id"] not in ("gates", "examiner"):    # the root rule may refer to the cards' rules: they travel as read-only background
                    ref = {r: v["text"] for r, v in rules.items() if r not in mine}
                    if ref:
                        loaded["reference_rules"] = ref
            if k["mode"] == M and spec.get("context"):
                loaded["context"] = spec["context"]           # the commission text, so each ticket holds everything its worker needs
            if "modules" in k["needs"]:
                loaded["modules"] = {c: m[:-3] for c, m in spec["modules"].items()}
            if k["id"] == "testgen":
                loaded["test_path"] = "tests/test_%s.py" % s.lower()
            if k["id"] == "code":
                loaded["allowed_files"] = [spec["modules"][s]]
            if "crossings" in k["needs"] or "spec" in k["needs"]:
                loaded["crossings"] = [list(e) for e in edges]
                loaded["spec"] = {"cards": cards, "edges": [list(e) for e in edges], "rules": rules, "modules": spec["modules"], "shapes": spec.get("shapes") or {}}
            nodes[n] = dict(kind=k["id"], op=k["op"], scope=s, mode=k["mode"], output=k["out"], checks=list(k["checks"]), loaded=loaded, needs={},
                            shape=k.get("shape"), owner_of=k.get("owner_of"), heals_kind=k.get("heals"),
                            instruction=(k.get("doc", "") + (SHAPES if "shapes" in k["needs"] else "") + (REFS if s == "ROOT" and k["mode"] == M and k["id"] not in ("gates", "examiner") else "") + " Output name: " + k["out"] + ". " + ENV) if k["mode"] == M else "")
    for k in kinds:
        for s in inst[k["id"]]:
            n = "%s:%s" % (k["id"], s)
            src = []
            for port, frm in k["needs"].items():
                if frm == "loaded":
                    continue
                kind, how = frm.split("@")
                ids = {"same": ["%s:%s" % (kind, s)], "root": ["%s:ROOT" % kind], "cards": ["%s:%s" % (kind, c) for c in cards],
                       "all": ["%s:%s" % (kind, c) for c in inst[kind]], "edges": ["%s:%s>%s" % ((kind,) + e) for e in edges],
                       "up": ["%s:%s" % (kind, a) for a, b in edges if b == s],
                       "pair": ["%s:%s" % (kind, c) for c in s.split(">")]}[how]
                ids = [i for i in ids if i in nodes]
                nodes[n]["needs"][port] = ids
                src += ids
            if nodes[n]["heals_kind"]:
                nodes[n]["heals_node"] = "%s:%s" % (nodes[n]["heals_kind"], s)
            if src:
                wires.append({"id": "w:" + n, "lights": sorted(set(src)), "releases": [n]})
    for n in [x for x, v in nodes.items() if v["kind"] == "code"]:
        a = "ariadne:" + n
        nodes[a] = dict(kind="ariadne", op="ariadne.audit", scope=nodes[n]["scope"], mode=M, output="cause", side=True, heals=n,
                        instruction=ARIADNE["doc"] + " Output name: cause. " + ENV, shape={"value": "dict"}, checks=STD, loaded={}, needs={})
        nodes[n]["ariadne"] = a
    sh = spec.get("shapes") or {}
    full = {k: sh[k] for k in ("definitions", "edges", "calls", "recipes") if k in sh}
    from .wiring import _rx, _walk
    rrx = _rx(set(rules))
    def rule_ments(x):
        got = set()
        if rrx:
            _walk(x, lambda t: got.update(m.group(1) for m in rrx.finditer(t)))
        return got
    full_rules = rule_ments(full)
    for v in nodes.values():
        if v["mode"] == M and not v.get("side"):
            ld = v["loaded"]
            ld["cards"] = list(cards)
            if v["kind"] == "hecate" and sh.get("definitions"):
                extra, rrx2, drx = set(), _rx(set(sh["definitions"])), _rx(set(sh["definitions"]))
                while True:
                    ds, rs = _select(sh, v["scope"], cards, extra)
                    texts = [ld.get("rules"), ld.get("reference_rules"), ld.get("context"), v["instruction"]]
                    for r_ in rule_ments(texts + [sh["definitions"][d] for d in ds]) - set(ld.get("rules", {})) - set(ld.get("reference_rules", {})):
                        ld.setdefault("reference_rules", {})[r_] = rules[r_]["text"]
                    got = set()
                    _walk(texts, lambda t: got.update(m.group(1) for m in drx.finditer(t)))
                    if got <= ds:
                        break
                    extra |= got
                own = {"definitions": {d: sh["definitions"][d] for d in sh["definitions"] if d in ds},
                       "recipes": {r: sh["recipes"][r] for r in (sh.get("recipes") or {}) if r in rs},
                       "edges": {e: n for e, n in (sh.get("edges") or {}).items() if v["scope"] == "ROOT" or v["scope"] in e.split(">")}}
                if (sh.get("calls") or {}):
                    own["calls"] = {c: x for c, x in sh["calls"].items() if v["scope"] in ("ROOT", c)}
                ld["shapes"] = own
                v["instruction"] += " `loaded.shapes` fixes the JSON layout of the boundaries this card touches (fields, types, an example); where a case names a field or a value, take it from there."
            have = set(ld.get("rules", {})) | set(ld.get("reference_rules", {}))
            full_shapes = "shapes" in v["needs"] and bool(full)
            while True:
                found = rule_ments([ld.get("rules"), ld.get("reference_rules"), ld.get("context"), ld.get("shapes"), v["instruction"]]) | (full_rules if full_shapes else set())
                new = found - have
                if not new:
                    break
                ld.setdefault("reference_rules", {}).update({r: rules[r]["text"] for r in new})
                have |= new
    for v in nodes.values():
        if v["mode"] == M:
            v["effort"] = list(EFFORT)
            v["require"] = [p for p, ids in v["needs"].items() if ids]      # fields this receiver needs from its wires
            if not v.get("side"):
                v["in"] = list(v.get("in", [])) + ["in.fields"]
    return {"nodes": nodes, "wires": wires, "deliver": ["deliver:ROOT"], "rule_cards": {r: v.get("card") for r, v in rules.items()}, "shapes": full, "scopes": {"cards": cards, "edges": ["%s>%s" % e for e in edges]}}

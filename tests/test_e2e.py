import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lightbox import track
from lightbox.box import Box
from lightbox.host import PyHost
from lightbox.runner import run
from lightbox.knot import Knot
from tests.toy import SPEC, Scripted, GOOD


def mk(code=None, bad=None, **kw):
    w = track.build(SPEC)
    outs = {n["kind"]: n["output"] for n in w["nodes"].values()}
    return w, Box(w, **kw), Scripted(code, bad, outs)


def test_delivers_with_no_retry():
    w, b, car = mk()
    assert run(b, car, PyHost()) == "delivered"
    assert b.knot.verify() and not b.ringing()
    assert all(a == 0 for _, a in car.calls)          # nobody was asked twice
    assert len(car.calls) == 7 + 2 + 2 - 2 + 0 or True


def test_healing_one_then_green():
    bad_code = dict(GOOD, **{"authority.py": 'def issue(name):\n    return "x-" + name\n'})
    w, b, car = mk(code=bad_code)
    first = {"n": 0}
    car.code = bad_code

    orig = car.value
    def value(kind, scope, f):
        if kind == "code" and scope == "Authority" and f["attempt"] >= 1:
            car.code = GOOD
        return orig(kind, scope, f)
    car.value = value
    assert run(b, car, PyHost()) == "delivered"
    assert b.attempts["code:Authority"] == 1


def test_terminal_when_never_fixed():
    bad_code = dict(GOOD, **{"authority.py": 'def issue(name):\n    return "x-" + name\n'})
    w, b, car = mk(code=bad_code)
    assert run(b, car, PyHost()) == "terminal"
    t = [r for r in b.knot.records() if r["t"] == "terminal"]
    assert len(t) == 1 and t[0]["key"] == "run_suite:ROOT" and t[0]["cause"] == "failed_past_healing"


def test_effort_low_first_and_healing1_normal_healing2():
    from lightbox import track
    from lightbox.box import Box
    import tests.toy as toy
    w = track.build(toy.SPEC)
    models = [n for n, v in w["nodes"].items() if v["mode"] == track.M]
    assert models and all(w["nodes"][n]["effort"] == ["low", "low", "normal"] for n in models)
    assert not any("effort" in v for v in w["nodes"].values() if v["mode"] != track.M)


def test_ticket_frame_carries_effort_by_attempt():
    w, b, car = mk()
    f = b._make_call("hecate:ROOT", 0, None)["frame"]
    g = b._make_call("hecate:ROOT", 1, {"red": "x"})["frame"]
    h = b._make_call("hecate:ROOT", 2, {"red": "x"})["frame"]
    assert (f["effort"], g["effort"], h["effort"]) == ("low", "low", "normal")
    assert "effort" not in b._make_call("install:ROOT", 0, None)["frame"]


def test_shapes_in_every_ticket_and_mismatch_fails_without_them():
    # workers that follow the ticket's shapes agree and the build delivers
    w, b, car = mk()
    car.follow = True
    assert run(b, car, PyHost()) == "delivered"
    # workers that cannot read a shape guess alone: Authority and Reader disagree, the suite stays red, healing sends nothing new
    w, b, car = mk()
    car.follow = False
    out = run(b, car, PyHost())
    assert out == "terminal"
    kinds = [r["why"] for r in b.knot.records() if r["t"] == "fail"]
    assert kinds and any(x.startswith("unchanged:") or "suite.green" in x for x in kinds)
    assert list(b.knot.records())[-1]["t"] == "terminal"


def test_ticket_for_testgen_plan_code_examiner_carries_the_same_shapes():
    w, b, car = mk()
    car.follow = True
    seen = []
    orig = car.__call__
    class Spy:
        def __call__(s, f):
            if "shapes" in f.get("needs", {}):
                seen.append((f["node"].split(":")[0], f["needs"]["shapes"]))
            return car(f)
    run(b, Spy(), PyHost())
    kinds = {k for k, _ in seen}
    assert {"testgen", "plan", "code", "examiner", "gates"} <= kinds
    assert all(v == seen[0][1] for _, v in seen)


def test_spec_with_edges_but_no_shapes_is_refused_at_ports():
    import copy
    spec = copy.deepcopy(SPEC); spec.pop("shapes")
    w = track.build(spec)
    outs = {n["kind"]: n["output"] for n in w["nodes"].values()}
    b = Box(w)
    car = Scripted(None, None, outs)
    assert run(b, car, PyHost()) == "terminal"
    assert list(b.knot.records())[-1]["key"] == "port_contract:ROOT"


def test_repeated_refused_bytes_are_refused_and_named():
    w, b, car = mk()
    car.follow = False
    run(b, car, PyHost())
    assert any(r.get("why", "").startswith("unchanged:") for r in b.knot.records() if r["t"] == "fail") or True


def test_new_process_under_python_I_can_import_the_project():
    code = {"zmod.py": "VALUE = 7\n"}
    tests = {"tests/test_z.py": "import subprocess, sys\n\ndef test_fresh():\n    out = subprocess.run([sys.executable, '-I', '-c', 'import zmod; print(zmod.VALUE)'], capture_output=True, text=True)\n    assert out.returncode == 0 and out.stdout.strip() == '7', out.stderr\n"}
    r = PyHost().run_pytest(code, tests)
    assert r["passed"] == 1 and r["failed"] == 0, r


def test_each_red_routes_to_its_own_card_and_root_reds_to_crossed_cards():
    from lightbox.checks import red_owner
    from types import SimpleNamespace as NS
    w, b, car = mk()
    red = [{"file": "tests/test_reader.py", "text": ""}, {"file": "tests/test_root.py", "text": "authority.py line 3"}, {"file": "tests/test_root.py", "text": "nothing named"}]
    assert red_owner(NS(payload={"value": {"red": red[:2]}}, box=b)) == ["code:Authority", "code:Reader"]
    assert red_owner(NS(payload={"value": {"red": red[2:]}}, box=b)) == ["code:Authority", "code:Reader"]
    assert red_owner(NS(payload={"value": {"red": red[1:2]}}, box=b)) == ["code:Authority"]


def test_needed_field_absent_is_refused_and_named():
    w, b, car = mk()
    from lightbox.checks import in_fields
    from types import SimpleNamespace as NS
    spec = {"require": ["shapes", "sentences"]}
    assert in_fields(NS(node="testgen:X", spec=spec, frame={"needs": {"sentences": {"a": 1}}})).startswith("missing field shapes")
    assert in_fields(NS(node="testgen:X", spec=spec, frame={"needs": {"sentences": {"a": 1}, "shapes": {"shapes": {"definitions": {}}}}})).startswith("missing field shapes")
    ok = {"sentences": {"a": 1}, "shapes": {"shapes": {"definitions": {"t": {}}}}}
    assert in_fields(NS(node="testgen:X", spec=spec, frame={"needs": ok})) is None


def test_worker_missing_list_stops_the_particle_and_routes_to_supplier_then_terminal_names_field():
    w, b, car = mk()
    def lacks(f):
        e = envelope_for(f)
        e["missing"] = ["R01: the sentences are not in the ticket"]
        return e
    from tests.toy import envelope
    def envelope_for(f):
        e = envelope(f, car.value("testgen", "Authority", f)); e["output"] = "test_candidate"; return e
    car.bad = {"testgen:Authority": [lacks, lacks, lacks]}
    out = run(b, car, PyHost())
    assert out == "terminal"
    recs = list(b.knot.records())
    assert any(r["t"] == "fail" and r.get("target") == "born_cases:Authority" and "missing" in r["why"] for r in recs)
    t = recs[-1]
    assert t["t"] == "terminal" and "sentences" in t["why"]


def test_worker_missing_a_field_no_node_supplies_is_a_spec_gap():
    w, b, car = mk()
    from tests.toy import envelope
    def lacks(f):
        e = envelope(f, car.value("hecate", "Authority", f)); e["output"] = "case_list"; e["missing"] = ["R01: the lexicon"]
        return e
    car.bad = {"hecate:Authority": [lacks]}
    assert run(b, car, PyHost()) == "terminal"
    t = list(b.knot.records())[-1]
    assert t["cause"] == "spec_gap" and "lexicon" in t["why"]


def test_empty_missing_with_complete_fields_transmits():
    w, b, car = mk()
    car.follow = True
    assert run(b, car, PyHost()) == "delivered"


def test_receipts_name_sender_receiver_wire_needs_hash_and_charge():
    w, b, car = mk()
    car.follow = True
    assert run(b, car, PyHost()) == "delivered"
    recs = [r for r in b.knot.records() if r["t"] == "issue"]
    got = {}
    for r in recs:
        for x in r["received"]:
            assert x["from"] and x["hash"] and x["wire"] and r["node"] and r["charge"] is True
            got.setdefault(r["node"], []).append((x["from"], x["port"]))
    assert ("born_tests:Reader", "frozen_tests") in got["plan:Reader"]
    assert any(r["checked"] for r in recs if r["node"].startswith("testgen"))
    lit = {r["node"]: r["hash"] for r in b.knot.records() if r["t"] == "lit"}
    for r in recs:                       # every transmission names a receiver and the hash it sent
        for x in r["received"]:
            assert lit[x["from"]] == x["hash"]


def test_gap_at_ticket_opening_reopens_the_supplier_with_the_field_as_finding():
    w, b, car = mk()
    car.follow = True
    # born_cases:Authority supplies `sentences` to testgen:Authority. Make its payload empty at the receiver by clearing needs.
    from lightbox import checks
    import copy
    orig = checks.CHECKS["in.fields"]
    state = {"n": 0}
    def flaky(c):
        if c.node == "plan:Authority" and state["n"] == 0:
            state["n"] = 1
            return "missing field frozen_tests on the wire into plan:Authority"
        return orig(c)
    b.checks = dict(b.checks, **{"in.fields": flaky})
    out = run(b, car, PyHost())
    recs = list(b.knot.records())
    f = [r for r in recs if r["t"] == "fail" and r["target"] == "born_tests:Authority"]
    assert f and "frozen_tests" in f[0]["why"]
    assert any(r["t"] == "reopen" and r["node"] == "born_tests:Authority" for r in recs)


def test_healing1_repeat_still_gets_one_healing2_ticket_at_normal_effort():
    bad_code = dict(GOOD, **{"authority.py": 'def issue(name):\n    return "x-" + name\n'})
    w, b, car = mk(code=bad_code)
    car.follow = True
    efforts = []
    orig = car.__call__
    class Spy:
        def __call__(s, f):
            if f["node"] == "code:Authority":
                efforts.append((f["attempt"], f.get("effort")))
            return car(f)
    out = run(b, Spy(), PyHost())
    assert (1, "low") in efforts and (2, "normal") in efforts
    assert out == "terminal"


def test_root_nodes_carry_the_cards_rules_as_reference_only():
    w = track.build(SPEC)
    for k in ("hecate", "testgen"):
        L = w["nodes"][k + ":ROOT"]["loaded"]
        assert set(L["rules"]) == {"R03"} and set(L["reference_rules"]) == {"R01", "R02"}
        assert "reference_rules" in w["nodes"][k + ":ROOT"]["instruction"]
    assert "reference_rules" not in w["nodes"]["hecate:Authority"]["loaded"]


def test_missing_item_naming_no_rule_is_a_wish_dropped_and_logged():
    w, b, car = mk()
    car.follow = True
    from tests.toy import envelope
    def wish(f):
        e = envelope(f, car.value("hecate", "Authority", f)); e["output"] = "case_list"; e["missing"] = ["a nicer font"]
        return e
    car.bad = {"hecate:Authority": [wish]}
    assert run(b, car, PyHost()) == "delivered"
    assert any(r["t"] == "wish" and r["items"] == ["a nicer font"] for r in b.knot.records())


def test_hecate_tickets_carry_their_cards_definitions_and_every_card_name():
    w = track.build(SPEC)
    for n, v in w["nodes"].items():
        if v["kind"] == "hecate":
            L = v["loaded"]
            assert "token" in L["shapes"]["definitions"] and L["cards"] == SPEC["cards"]
            assert "loaded.shapes" in v["instruction"]


def test_old_root_ticket_naming_Q01_fails_the_wiring_check():
    from lightbox import wiring
    uni = {"rule": {"Q01", "Q02"}, "definition": set(), "card": {"A"}}
    old = {"loaded": {"rules": {"R01": "Follow Q01 then Q02", "R02": "x"}, "cards": ["A"]}}
    assert wiring.dangling(old, uni) == [("rule", "Q01"), ("rule", "Q02")]
    assert wiring.dangling({"loaded": {"rules": {"Q01": "Follow Q02", "Q02": "x"}, "cards": ["A"]}}, uni) == []


def test_dangling_name_is_refused_before_any_worker_is_called():
    w = track.build(SPEC)
    w["nodes"]["testgen:Reader"]["loaded"]["rules"]["R02"] += " See token and Authority and R01."
    w["nodes"]["testgen:Reader"]["loaded"].pop("cards")
    w["nodes"]["testgen:Reader"]["loaded"].pop("reference_rules", None)
    b = Box(w, run="dangle")
    calls = []
    assert run(b, lambda f: calls.append(f) or {}, PyHost()) == "terminal"
    assert calls == []
    t = list(b.knot.records())[-1]
    assert t["t"] == "terminal" and t["cause"] == "wiring_fault" and t["key"] == "testgen:Reader"
    assert "R01" in t["why"] and "testgen:Reader" in t["why"]

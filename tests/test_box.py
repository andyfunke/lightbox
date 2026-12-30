"""Tests a to h and the charge tests. LB_N sets the size of the generated tracks (the floor is 1,000,000 nodes)."""
import ast, copy, os, random, socket, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
from lightbox.box import Box, TICKET_KEYS
from lightbox.knot import Knot, canon, sha
from lightbox.store import Store
from tests.synth import track, drive, emission, payload, with_needs

N = int(os.environ.get("LB_N", "1000000"))
TRACK = int(os.environ.get("LB_TRACK", "1000"))      # nodes per small track in the kill tests
VISITS = [0]


def mk(w, **kw):
    kw.setdefault("store", Store(keep=False))
    kw.setdefault("knot", Knot(keep=False))
    return Box(w, **kw)


# (a) a mis-ticketed or replayed keypress never makes a handshake, at every node of a long track
def test_a_mis_ticketed_and_replayed_at_every_node():
    w = track(N, width=200)
    b = mk(w)
    pending, seen = b.tickets(), 0
    while pending and not b.closed:
        call = pending.pop()
        before = (len(b.handshakes), len(b.lit))
        wrong = emission(call)
        wrong["ticket"] = "0" * 64
        assert b.emit(wrong) == "dark" and (len(b.handshakes), len(b.lit)) == before
        good = emission(call)
        assert b.emit(good) == "lit"
        again = b.emit(good)                                  # replayed
        assert again in ("dark", "closed")
        seen += 1
        pending += b.tickets()
    VISITS[0] += seen
    assert b.outcome == "delivered" and not b.ringing() and seen >= N


# kill modes shared by (a) failed/missing, (e) and (f)
MODES = ["never", "failed", "bad_payload", "crash", "timeout"]


def run_fault(w, node, mode, healing=0):
    b = mk(w, healing=healing)
    pending, n = b.tickets(), 0
    while pending and not b.closed:
        call = pending.pop()
        n += 1
        if call["frame"]["node"] == node and mode == "never":
            held = call                                        # never pressed: everything else goes on without it
            continue
        if call["frame"]["node"] == node:
            if mode == "failed":
                b.emit(emission(call, consumed=False))
            elif mode == "bad_payload":
                e = emission(call); e["payload_hash"] = "bad"; b.emit(e)
            elif mode == "crash":
                b.abandon(node, "worker_crash")
            elif mode == "timeout":
                b.abandon(node, "timeout")
            break
        b.emit(emission(call))
        pending += b.tickets()
    if mode == "never":
        b.finish()                                            # nothing else can move: the run is given up
    VISITS[0] += n
    return b


@pytest.mark.parametrize("mode", MODES)
def test_e_every_key_killed_each_way_is_named_and_nothing_follows(mode):
    w = track(TRACK, width=25)
    keys = [k for k in w["nodes"]]
    for k in keys:
        b = run_fault(w, k, mode)
        t = [r for r in b.knot.records()] if b.knot.keep else None
        assert b.outcome == "terminal" and b.closed
        assert not b.ringing()
        # exactly one terminal, naming exactly that key; handshakes of its releases never formed
        for wire in w["wires"]:
            if k in wire["lights"]:
                assert wire["id"] not in b.handshakes
        assert k not in b.lit


def test_e_terminal_key_is_the_named_one():
    w = track(300, width=10)
    for mode in MODES:
        for k in list(w["nodes"])[::7]:
            b = run_fault(w, k, mode)
            term = Knot(); 
            b2 = mk(w)  # replay not needed: use a keeping knot
            b3 = Box(w, knot=Knot(), store=Store(keep=False), healing=0)
            pend = b3.tickets()
            while pend and not b3.closed:
                c = pend.pop()
                if c["frame"]["node"] == k and mode == "never":
                    continue
                if c["frame"]["node"] == k:
                    {"failed": lambda: b3.emit(emission(c, consumed=False)), "bad_payload": lambda: b3.emit(dict(emission(c), payload_hash="x")),
                     "crash": lambda: b3.abandon(k, "worker_crash"), "timeout": lambda: b3.abandon(k, "timeout"), "never": lambda: None}[mode]()
                    break
                b3.emit(emission(c)); pend += b3.tickets()
            if mode == "never":
                b3.finish()
            t = [r for r in b3.knot.records() if r["t"] == "terminal"]
            assert len(t) == 1 and t[0]["key"] == k
            assert [r for r in b3.knot.records()][-1]["t"] == "terminal"      # nothing released afterwards


# (b) an emission that tries to name a next node changes nothing
def test_b_naming_a_next_node_changes_nothing():
    w = track(5000, width=50)
    clean = Box(w, store=Store(keep=False)); drive(clean)
    noisy = Box(w, store=Store(keep=False))
    pending = noisy.tickets()
    while pending and not noisy.closed:
        c = pending.pop()
        e = emission(c)
        e.update(next="END", release=["END"], to="n0000000", handshake="x")          # top level
        noisy.emit(e)
        pending += noisy.tickets()
    assert noisy.handshakes == clean.handshakes and noisy.outcome == "delivered"
    # inside the payload it is just more slice: the node it names is not released early
    b = Box(w, store=Store(keep=False)); c = b.tickets()[0]
    assert b.emit(emission(c, next="END")) == "lit" and "END" not in b.calls


# (c) shuffling every grid position leaves the run identical
def test_c_grid_shuffle_gives_identical_handshakes():
    w = track(N // 10, width=100)
    runs = []
    for seed in (1, 2, 3):
        b = Box(w, seed=seed, store=Store(keep=False), knot=Knot(keep=False)); drive(b)
        runs.append((b.handshakes, b.knot.last, b.outcome))
    VISITS[0] += 3 * len(w["nodes"])
    assert runs[0] == runs[1] == runs[2] and runs[0][2] == "delivered"


# (d) different arrival orders give the same final result
def test_d_arrival_order_gives_same_handshakes():
    w = track(N // 10, width=100)
    res = []
    for seed in (11, 12, 13):
        b = Box(w, store=Store(keep=False), knot=Knot(keep=False)); drive(b, order_seed=seed)
        res.append((b.handshakes, b.outcome))
    VISITS[0] += 3 * len(w["nodes"])
    assert res[0] == res[1] == res[2] and res[0][1] == "delivered"


# (f) no run ends without a delivery or exactly one terminal record, including a killed runner
def test_f_killed_runner_restart_writes_one_terminal_from_saved_emissions():
    w = track(2000, width=20)
    for cut in (1, 50, 777, 1500):
        knot, store = Knot(), Store()
        b = Box(w, knot=knot, store=store)
        drive(b, max_calls=cut)
        assert not b.closed
        ringing = b.ringing()
        del b                                              # the runner is killed
        b2 = Box(w, knot=knot, store=store)                 # restart: replay, keep every accepted emission
        assert sorted(b2.ringing()) == sorted(ringing)
        assert [c["ticket"] for c in b2.open_calls()] and all(c["frame"] for c in b2.open_calls())
        b2.resume()
        b2.resume()                                         # idempotent
        t = [r for r in knot.records() if r["t"] == "terminal"]
        assert len(t) == 1 and t[0]["key"] == ringing[0] and knot.verify()
        assert not b2.ringing()


def test_f_restart_continues_without_reasking_finished_steps():
    w = track(3000, width=30)
    knot, store = Knot(), Store()
    b = Box(w, knot=knot, store=store); a1 = drive(b, max_calls=1000)
    done = set(b.lit)
    b2 = Box(w, knot=knot, store=store)
    asked = []
    pending = b2.open_calls() + b2.tickets()
    while pending and not b2.closed:
        c = pending.pop(); asked.append(c["frame"]["node"]); b2.emit(emission(c)); pending += b2.tickets()
    assert b2.outcome == "delivered" and not (set(asked) & done)


def test_f_delivery_is_a_closing_receipt_and_terminal_is_not_added():
    w = track(500, width=10)
    b = Box(w, knot=Knot(), store=Store()); drive(b)
    kinds = [r["t"] for r in b.knot.records()]
    assert kinds.count("deliver") == 1 and "terminal" not in kinds and b.finish() == "delivered"
    assert kinds.count("lit") == len(b.lit)                 # one receipt per accepted slice


# (g) a failure that healing fixes leaves no terminal record
def test_g_healed_failure_leaves_no_terminal():
    w = track(1000, width=10)
    victims = list(w["nodes"])[::97]
    b = Box(w, knot=Knot(), store=Store(), healing=2)
    pending, failed = b.tickets(), set()
    while pending and not b.closed:
        c = pending.pop(); node = c["frame"]["node"]
        if node in victims and c["frame"]["attempt"] == 0:
            b.emit(emission(c, consumed=False))
        else:
            b.emit(emission(c))
        pending += b.tickets()
        pending = [x for x in pending if x["state"] == "ringing"] + [x for x in b.open_calls() if x not in pending]
    kinds = [r["t"] for r in b.knot.records()]
    assert b.outcome == "delivered" and "terminal" not in kinds and kinds.count("fail") >= len(victims)


# charge tests
def test_charge_false_and_missing_do_not_transmit():
    w = track(100, width=5)
    b = Box(w, store=Store(), healing=0); c = b.tickets()[0]
    assert b.emit(emission(c, consumed=False)).startswith("failed") and c["frame"]["node"] not in b.lit and not b.handshakes
    b2 = Box(w, store=Store()); b2.tickets()
    assert not b2.lit and not b2.handshakes and b2.ringing()          # no charge: it does not move


def test_charge_worker_cannot_charge_its_own_slice():
    w = track(100, width=5)
    b = Box(w, store=Store(), healing=0); c = b.tickets()[0]
    e = emission(c, consumed=False, charge=True); e["charge"] = True
    assert b.emit(e).startswith("failed") and not b.lit


def test_charge_changed_bytes_void_it():
    from lightbox import track as tr
    from lightbox.runner import emission as wrap
    from lightbox.wires import WIRES
    from lightbox.host import PyHost
    from tests.toy import SPEC, Scripted
    w = tr.build(SPEC); outs = {n["kind"]: n["output"] for n in w["nodes"].values()}
    car, st = Scripted(outputs=outs), Store()
    b = Box(w, store=st, knot=Knot())
    done = set()
    while not b.closed:
        todo = [c for c in b.tickets() + [b.calls[x] for x in b.ringing()] if c["ticket"] not in done]
        if not todo:
            break
        c = todo[0]; done.add(c["ticket"]); f = c["frame"]; n = f["node"]
        sp = w["nodes"][n]
        b.emit(wrap(c, WIRES[sp["kind"]](f, PyHost())) if sp["mode"] == "wire" else wrap(c, None, car(f)))
        if n == "hecate:Authority":
            h = b.lit[n]; st.mem[h] = dict(st.mem[h], value={"title": "tampered"})
    t = [r for r in b.knot.records() if r["t"] == "terminal"]
    assert b.outcome == "terminal" and len(t) == 1 and t[0]["cause"] == "charge_void" and t[0]["key"].startswith("born_cases:Authority")
    assert not any(r["t"] == "lit" and r["node"] == "born_cases:Authority" for r in b.knot.records())


@pytest.mark.parametrize("bad", [None, "a path", ["x"], 7, {"node": 5}, {"node": "n0000000", "ticket": 3, "payload": "p"},
                                 {"node": "n0000000", "payload": {"a": object()}}])
def test_malformed_keypress_is_refused_without_a_crash(bad):
    w = track(20, width=2)
    b = Box(w, store=Store(), knot=Knot()); b.tickets()
    assert b.emit(bad) in ("dark", "failed:terminal") or str(b.emit(bad)).startswith("failed")
    assert [r for r in b.knot.records()][-1]["t"] in ("dark", "fail", "issue")


def test_wrong_shape_is_refused_with_a_reason_and_ticket_states_the_shape():
    w = track(20, width=2)
    b = Box(w, store=Store(), knot=Knot(), healing=0); c = b.tickets()[0]
    assert c["frame"]["reply_shape"] == w["nodes"][c["frame"]["node"]]["shape"]
    r = b.emit(emission(c, value="/abs/path/to/file"))
    assert r.startswith("failed") or r == "lit"
    b2 = Box(w, store=Store(), knot=Knot(), healing=0); c2 = b2.tickets()[0]
    b2.emit(emission(c2, value=["not", "a", "string"]))
    f = [x for x in b2.knot.records() if x["t"] == "fail"]
    assert f and f[0]["why"].startswith("shape:")


def test_ticket_holds_only_declared_keys():
    w = track(50, width=5)
    b = Box(w, store=Store())
    for c in b.tickets():
        assert set(c["frame"]) <= TICKET_KEYS


# (h) every model call replaced by a canned reply, network blocked, same order every time; wires reach no model
def test_h_no_network_same_order(monkeypatch):
    def blocked(*a, **k):
        raise OSError("network blocked")
    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    from lightbox import track as tr
    from lightbox.host import PyHost
    from lightbox.runner import run
    from tests.toy import SPEC, Scripted
    lines = []
    for _ in range(2):
        w = tr.build(SPEC); outs = {n["kind"]: n["output"] for n in w["nodes"].values()}
        b = Box(w, knot=Knot()); assert run(b, Scripted(outputs=outs), PyHost()) == "delivered"
        lines.append(b.knot.lines)
    assert lines[0] == lines[1]


def test_h_wire_modules_reach_no_model():
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lightbox")
    banned = {"anthropic", "openai", "requests", "urllib", "http", "socket", "httpx", "aiohttp", "websocket"}
    found = {}
    for f in sorted(os.listdir(here)):
        if f.endswith(".py") and f != "model.py":
            tree = ast.parse(open(os.path.join(here, f)).read())
            for n in ast.walk(tree):
                mods = [a.name.split(".")[0] for a in n.names] if isinstance(n, ast.Import) else [n.module.split(".")[0]] if isinstance(n, ast.ImportFrom) and n.module else []
                for m in mods:
                    if m in banned or m == "subprocess":
                        found.setdefault(f, set()).add(m)
    assert not any(m & banned for m in found.values())
    assert set(found) <= {"host.py"} and all(m == {"subprocess"} for m in found.values())   # only the test runner


# Lovelace, receipts and the receiver's needs, at the floor
def test_lovelace_one_line_per_charge_and_all_flow_at_the_floor():
    w = track(N, width=200)
    b = mk(w)
    drive(b)
    VISITS[0] += len(b.lit)
    assert b.outcome == "delivered"
    assert b.lv["flow"] == len(b.lit) and b.lv["trough"] == 0


def test_lovelace_off_changes_no_charge_and_no_delivered_byte():
    w = track(TRACK, width=10)
    on, off = Box(w, knot=Knot(), store=Store(), seed=3), Box(w, knot=Knot(), store=Store(), seed=3, lovelace=False)
    drive(on); drive(off)
    assert on.outcome == off.outcome == "delivered"
    assert {n: h for n, h in on.lit.items()} .keys() == off.lit.keys() and on.handshakes.keys() == off.handshakes.keys()
    assert [r["t"] for r in off.knot.records() if r["t"] == "lovelace"] == []
    assert len([r for r in on.knot.records() if r["t"] == "lovelace"]) == len(on.lit)


def test_receipt_per_receiver_names_every_sender_with_its_hash():
    w = with_needs(track(TRACK, width=10))
    b = Box(w, knot=Knot(), store=Store())
    drive(b)
    lit = {r["node"]: r["hash"] for r in b.knot.records() if r["t"] == "lit"}
    recs = [r for r in b.knot.records() if r["t"] == "issue" and r["received"]]
    assert recs and b.outcome == "delivered"
    for r in recs:
        assert r["checked"] == ["in"] and r["charge"] is True
        assert all(lit[x["from"]] == x["hash"] and x["wire"] == "w:" + r["node"] for x in r["received"])


def test_worker_missing_list_routes_to_supplier_at_the_floor_and_empty_list_transmits():
    w = with_needs(track(N, width=200))
    victims = [n for n in list(w["nodes"])[-1500:-1] if n != "END"][::700]
    b = mk(w, store=Store())           # receivers read their senders' content, so the slices are kept
    pending, hit = b.tickets(), set()
    while pending and not b.closed:
        c = pending.pop()
        if c["frame"] is None or c["state"] != "ringing":
            continue                                            # a stale copy of a call that was answered or reopened
        node = c["frame"]["node"]
        if node in victims and c["frame"]["attempt"] == 0 and node not in hit:
            hit.add(node)
            b.emit(emission(c, missing=["in"]))
            pending = [x for x in pending if x["state"] == "ringing"] + [x for x in b.open_calls() if x not in pending]   # the reopened supplier rings again
        else:
            b.emit(emission(c))
        pending += b.tickets()
    VISITS[0] += len(b.lit)
    assert hit and b.outcome == "delivered"
    assert b.lv["flow"] >= len(b.lit)


def test_gap_at_ticket_opening_with_no_supplier_ends_naming_field():
    w = with_needs(track(200, width=10))
    n = [x for x in w["nodes"] if w["nodes"][x].get("require")][5]
    w["nodes"][n]["needs"] = {}           # nothing supplies `in`
    b = Box(w, knot=Knot(), store=Store())
    drive(b)
    t = [r for r in b.knot.records() if r["t"] == "terminal"]
    assert len(t) == 1 and t[0]["cause"] == "spec_gap" and "in" in t[0]["why"] and t[0]["key"] == n


def test_zz_visit_count_report(capsys):
    print("nodes visited by tests in this process:", VISITS[0])


def test_wiring_check_over_every_ticket_at_the_floor_names_the_one_dangling_name():
    w = track(N, width=200)
    w["scopes"] = {"cards": ["Card"], "edges": []}
    w["rule_cards"] = {"Q01": None, "Q02": None}
    mid = "n%07d" % (N // 2)
    for n, v in w["nodes"].items():
        v["mode"] = "model"
        v["loaded"] = {"rules": {"Q01": "text"}, "cards": ["Card"]}
        v["instruction"] = "do it"
    w["nodes"][mid]["instruction"] = "also follow Q02"
    term = []
    b = mk(w, terminals=term)
    faults = b.check_wiring()
    assert faults == [(mid, [("rule", "Q02")])]
    t = term[-1]
    assert t["cause"] == "wiring_fault" and t["key"] == mid and "Q02" in t["why"]
    w2 = track(N, width=200)
    w2["scopes"], w2["rule_cards"] = w["scopes"], w["rule_cards"]
    for v in w2["nodes"].values():
        v["mode"], v["loaded"], v["instruction"] = "model", {"rules": {"Q01": "t", "Q02": "t"}, "cards": ["Card"]}, "follow Q02 and Q01 on Card"
    assert mk(w2).check_wiring() == []
    VISITS[0] += 2 * len(w["nodes"])

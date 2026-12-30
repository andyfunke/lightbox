"""The switchboard.

A node is a key. An emission is a keypress: node, ticket, payload hash (and the payload, which the
box hashes and hands to that node's checks; it never reads it to decide where anything goes). Wires
say which lights must be on together; when they are, the box itself makes the handshake, writes its
receipt and releases the next tickets. Every released ticket is a call: ringing, connected or
dropped. Terminal failures are the box's main output. No model sits inside the box.
"""
from types import SimpleNamespace
from .knot import Knot, canon, sha
from .grid import Grid
from .store import Store

RINGING, CONNECTED, DROPPED = "ringing", "connected", "dropped"
TICKET_KEYS = {"node", "ticket", "attempt", "revision", "inputs", "instruction", "loaded", "needs",
               "reply_shape", "finding", "effort"}          # nothing else may enter a ticket


class NotConfigured(Exception):
    pass


class NullHost:
    """Fails closed: any host fact a check asks for that was not supplied."""

    def __getattr__(self, name):
        def f(*a, **k):
            raise NotConfigured(name)
        return f


class Box:
    def __init__(self, wiring, knot=None, grid=None, host=None, checks=None, owners=None, store=None,
                 run="run", revision="r0", healing=2, seed=0, terminals=None, lovelace=True):
        from .checks import CHECKS, OWNERS
        self.W, self.nodes = wiring, wiring["nodes"]
        self.knot = knot or Knot()
        ids = list(self.nodes) + [n + "!" for n in self.nodes]
        self.grid = grid or Grid(ids, seed)
        self.host, self.checks, self.owners = host or NullHost(), checks or CHECKS, owners or OWNERS
        self.store = store or Store()
        self.run, self.revision, self.healing, self.terminals = run, revision, healing, terminals
        self.why_refused = {}
        self.lovelace_on, self.lv = lovelace, {"flow": 0, "trough": 0}
        self.last_heal, self.last_remaining = {}, None
        self.n_ns, self.lit_ns = sum(1 for m in self.nodes.values() if not m.get("side")), 0
        self.refused = {}        # node -> hashes of slices refused downstream; a reply with the same bytes is refused
        self.calls, self.attempts, self.order = {}, {}, []
        self.handshakes, self.lit = {}, {}
        self.need, self.left, self.wires_of, self.win, self.ready = {}, {}, {}, {}, []
        self.closed, self.outcome, self.last, self.refusals = False, None, None, 0
        self.trace = None
        self.opens = {}
        self.wire = {w["id"]: w for w in wiring["wires"]}
        for n in self.nodes:
            self.need[n] = 0
        for w in wiring["wires"]:
            self.left[w["id"]] = len(w["lights"])
            for l in w["lights"]:
                self.wires_of.setdefault(l, []).append(w["id"])
            for r in w["releases"]:
                self.need[r] += 1
                self.win.setdefault(r, []).append(w["id"])
        self.deliver_left = set(wiring["deliver"])
        self.ready = [n for n in self.nodes if self.need[n] == 0 and not self.nodes[n].get("side")]
        self.ready.reverse()
        if self.knot.n:
            self._replay()

    def _w(self, rec, write=True):
        if write:
            rec["run"] = self.run
            self.knot.append(rec)

    # ---- tickets ---------------------------------------------------------
    def tickets(self):
        """Open every call whose input wires have all fired. Returns the calls just opened."""
        out = []
        while self.ready and not self.closed:
            n = self.ready.pop()
            c = self._open(n, self.attempts.get(n, 0), None)
            if c:
                out.append(c)
        return out

    def _inputs(self, n):
        return sorted(self.handshakes[w] for w in self.win.get(n, ()) if w in self.handshakes)

    def _value(self, n):
        return self.store.get(self.lit[n])["value"]

    def _make_call(self, n, attempt, finding):
        spec = self.nodes[n]
        needs = {}
        for port, srcs in spec.get("needs", {}).items():
            vals = {s: self._value(s) for s in srcs if s in self.lit}
            needs[port] = next(iter(vals.values())) if len(srcs) == 1 and len(vals) == 1 else vals
        frame = {"inputs": self._inputs(n), "instruction": spec.get("instruction", ""),
                 "loaded": spec.get("loaded", {}), "needs": needs}
        if finding:
            frame["finding"] = finding
        if spec.get("shape"):
            frame["reply_shape"] = spec["shape"]      # the exact expected shape travels in the ticket
        eff = spec.get("effort")
        if eff:                                       # per node and loop, from track data; no model picks it
            frame["effort"] = eff[min(attempt, len(eff) - 1)]
        self.opens[n] = self.opens.get(n, 0) + 1     # every opening is a new call, even with identical inputs
        ticket = sha(canon([self.run, self.revision, n, attempt, frame["inputs"], finding, self.opens[n]]))
        frame.update(node=n, ticket=ticket, attempt=attempt, revision=self.revision)
        return {"state": RINGING, "ticket": ticket, "attempt": attempt, "frame": frame}

    def _open(self, n, attempt, finding):
        try:
            call = self._make_call(n, attempt, finding)
        except Exception as ex:   # a slice whose bytes changed has no valid charge: the consumer cannot be opened
            self.last = self.last or {"node": n, "result": "charge_void"}
            self._terminal(n, "charge_void", "%s: %s" % (type(ex).__name__, ex))
            return None
        for c in self.nodes[n].get("in", ()):             # IN.* checks at the gate
            r = self._run_check(c, n, call, None)
            if r:
                self._w({"t": "refuse_issue", "node": n, "why": c + ": " + r})
                return self._gap_at_opening(n, c + ": " + r, r)
        self.calls[n] = call
        self.order.append(n)
        recv = [{"from": s, "port": p, "hash": self.lit[s], "wire": "w:" + n}
                for p, srcs in self.nodes[n].get("needs", {}).items() for s in srcs if s in self.lit]
        self._w({"t": "issue", "node": n, "ticket": call["ticket"], "attempt": attempt, "finding": finding,
                 "received": recv, "checked": list(self.nodes[n].get("require", ())), "charge": True})
        return call

    SPEC_KINDS = ("install", "admit", "port_contract", "epochs")

    def _gap_at_opening(self, n, why, r):
        """A needed field is absent when the ticket would open. The node that supplies it is healed with the field as the finding;
        a field that comes from the spec, or that nothing supplies, ends the run at once and names the field and the wire."""
        import re
        m = re.match(r"missing field (\w+)", r)
        port = m.group(1) if m else None
        sup = [s for s in self.nodes[n].get("needs", {}).get(port, ()) if s in self.nodes] if port else []
        if not sup or any(self.nodes[s].get("kind") in self.SPEC_KINDS for s in sup):
            self.calls[n] = {"state": DROPPED, "ticket": None, "attempt": 0, "frame": None}
            self.order.append(n)
            self._terminal(n, "spec_gap", why)
            return None
        if any(self.attempts.get(s, 0) >= self.healing for s in sup):
            self.calls[n] = {"state": DROPPED, "ticket": None, "attempt": 0, "frame": None}
            self.order.append(n)
            self._terminal(n, "failed_past_healing", why)
            return None
        for s in sup:
            used = self.attempts.get(s, 0)
            self.attempts[s] = used + 1
            self._w({"t": "fail", "node": n, "why": why, "hash": self.lit.get(s), "target": s, "healing_used": used})
            self.refused.setdefault(s, set()).add(self.lit.get(s))
            self.why_refused[s] = why
            self._reopen(s, used + 1, {"red": why, "tried": self._value(s) if s in self.lit else None, "missing": port})
        return None

    def open_calls(self):
        """After a restart: the calls still ringing, with their original tickets. Nothing finished is reissued."""
        return [self.calls[n] for n in self.ringing()] if not self.closed else []

    # ---- emissions -------------------------------------------------------
    def emit(self, e):
        """One keypress. Anything but node, ticket, payload_hash, payload is ignored. Never raises."""
        try:
            return self._emit(e)
        except Exception as ex:   # a badly shaped emission is a refused keypress with a receipt
            self.refusals += 1
            self.last = {"node": None, "result": "dark:malformed"}
            self._w({"t": "dark", "node": None, "why": "malformed:" + type(ex).__name__})
            return "dark"

    def _emit(self, e):
        if self.closed:
            return "closed"
        n = e.get("node") if isinstance(e, dict) else None
        call = self.calls.get(n) if isinstance(n, str) else None
        if call is None or call["state"] != RINGING or e.get("ticket") != call["ticket"]:
            why = ("unknown" if not isinstance(n, str) or n not in self.nodes else "not_ringing"
                   if call is None or call["state"] != RINGING else "ticket_mismatch")
            self.refusals += 1
            self.last = {"node": n if isinstance(n, str) else None, "result": "dark:" + why}
            self._w({"t": "dark", "node": n if isinstance(n, str) else None, "why": why})
            return "dark"
        payload, ph = e.get("payload"), e.get("payload_hash")
        why = None
        if not isinstance(payload, dict) or ph != sha(canon(payload)):
            why = "payload_hash: payload does not hash to the emitted hash"
        elif ph in self.refused.get(n, ()):
            why = "unchanged: these bytes were already refused downstream; send a changed slice (still stopped by: %s)" % self.why_refused.get(n, "")
        else:
            from .checks import shape_problem
            why = shape_problem(self.nodes[n].get("shape"), payload)
            if not why:
                for c in self.nodes[n].get("checks", ()):
                    r = self._run_check(c, n, call, payload)
                    if r:
                        why = c + ": " + r
                        break
        if why:
            return self._fail(n, call, why, ph if isinstance(ph, str) else None, payload)
        if self.lovelace_on:                                  # consulted before the move; a false charge never reaches here
            v, failed, why2 = self._lovelace_switch(n, payload, ph)
            if v == "trough":
                return self._fail(n, call, why2, ph, payload)
        call["state"] = CONNECTED
        self.last = {"node": n, "result": "lit", "hash": ph}
        self.store.put(ph, payload)
        self._w({"t": "lit", "node": n, "ticket": call["ticket"], "hash": ph, "charge": True, "checks": list(self.nodes[n].get("checks", ()))})   # charged by computed checks; the worker's own word is not read
        self._light(n, ph, payload=payload)
        if not self.nodes[n].get("side"):
            call["frame"] = None          # a connected call keeps its ticket, not its frame
        return "lit"

    def _remaining(self):
        return self.n_ns - self.lit_ns

    def _receivers(self):
        if getattr(self, "_recv_map", None) is None:
            mp = {}
            for m, sp in self.nodes.items():
                req = sp.get("require", ())
                for p, srcs in sp.get("needs", {}).items():
                    if p in req:
                        for s in srcs:
                            mp.setdefault(s, []).append((m, p))
            self._recv_map = mp
        return self._recv_map

    def _lovelace_switch(self, n, payload, ph):
        from . import lovelace
        recv = self._receivers().get(n, ())
        before = self._remaining()
        verdict, failed = lovelace.at_switch(True, recv, payload.get("value"), before - 1, before, ph in self.refused.get(n, ()))
        self.lv[verdict] += 1
        self._w({"t": "lovelace", "at": "switch", "node": n, "wire": "w:" + n, "charge": True, "verdict": verdict, "failed": failed,
                 "remaining": before - 1, "hash": ph})
        return verdict, failed, "lovelace trough: %s (node %s, wire w:%s)" % ("; ".join(failed), n, n)

    def _run_check(self, name, n, call, payload):
        fn = self.checks.get(name)
        if fn is None:
            return "no check registered"
        ctx = SimpleNamespace(node=n, spec=self.nodes[n], frame=call["frame"], payload=payload,
                              host=self.host, box=self)
        try:
            return fn(ctx)
        except Exception as ex:  # a check that cannot run is a failed check
            return "check could not run: %s %s" % (type(ex).__name__, ex)

    # ---- failure and healing, fixed in code --------------------------------
    def _fail(self, n, call, why, ph, payload=None):
        self.last = {"node": n, "result": "failed", "why": why, "hash": ph}
        self.grid.light(n + "!", ph or "none")
        spec = self.nodes[n]
        miss = payload.get("missing") if isinstance(payload, dict) else None
        if isinstance(miss, list) and miss and all(isinstance(x, str) for x in miss):
            sup = []
            import re
            ids = set(self.W.get("rule_cards", {}))
            for f in miss:                                  # the worker named what it lacked: code finds the node that supplies it
                if not any(t in ids for t in re.findall(r"[A-Za-z]+\d+", f)):
                    continue                                # no rule named: a wish, dropped (the check logged it)
                port = next((p for p in spec.get("needs", {}) if re.search(r"\b%s\b" % re.escape(p), f)), None)
                src = spec.get("needs", {}).get(port) if port else None
                if not src:
                    self._w({"t": "fail", "node": n, "why": why, "hash": ph, "target": None, "healing_used": 0})
                    call["state"] = DROPPED
                    self._terminal(n, "spec_gap", "field %s is supplied by no node: %s" % (f, why))
                    return "failed:terminal"
                sup += [s for s in src if s not in sup]
            target = sup
        else:
            target = spec.get("heals_node") or n
        if miss and isinstance(target, list):
            pass
        elif spec.get("owner_of"):                          # which node(s) own this failure: code decides
            try:
                target = self.owners[spec["owner_of"]](SimpleNamespace(payload=payload, node=n, box=self, host=self.host))
            except Exception:
                target = None
        targets = [t for t in (target if isinstance(target, list) else [target]) if t]
        if spec.get("mode") == "wire" and not spec.get("heals_node") and not spec.get("owner_of") and not (miss and isinstance(miss, list)):
            self._w({"t": "fail", "node": n, "why": why, "hash": ph, "target": None, "healing_used": 0})
            self._terminal(n, "check_failed", why)      # code computed it and code refused it: nothing to heal
            return "failed:terminal"
        call["state"] = DROPPED
        if not targets or any(t not in self.nodes for t in targets):
            self._w({"t": "fail", "node": n, "why": why, "hash": ph, "target": None, "healing_used": 0})
            self._terminal(n, "no_owner", why)
            return "failed:terminal"
        for t in targets:
            self._w({"t": "fail", "node": n, "why": why, "hash": ph, "target": t, "healing_used": self.attempts.get(t, 0)})
            self.refused.setdefault(t, set()).add(self.lit.get(t) if t in self.lit else ph)
            self.why_refused[t] = why
        if self.lovelace_on:                                  # consulted before each healing dispatch
            from . import lovelace
            for t in targets:
                eff = self.nodes[t].get("effort")
                lvl = eff[min(self.attempts.get(t, 0) + 1, len(eff) - 1)] if eff else None   # healing 1 and 2 differ in effort: never identical
                key = (ph, why, tuple(self._inputs(t)), lvl)
                v, failed = lovelace.at_heal(key[0], key[1], key[2:], self.last_heal.get(t))
                self.lv[v] += 1
                self._w({"t": "lovelace", "at": "heal", "node": n, "target": t, "wire": "w:" + t, "charge": False, "verdict": v, "failed": failed, "hash": ph})
                self.last_heal[t] = key
                if v == "trough":
                    self.attempts[t] = self.attempts.get(t, 0) + 1     # the identical dispatch is skipped: one level is used up
        if any(self.attempts.get(t, 0) >= self.healing for t in targets):
            self._terminal(n, "failed_past_healing" if self.healing else "check_failed", why)
            return "failed:terminal"
        for t in targets:
            used = self.attempts.get(t, 0)
            self.attempts[t] = used + 1
            tried = self._value(t) if t in self.lit else (self.store.get(ph)["value"] if payload is not None and ph in self.store.mem else None)
            finding = {"red": why, "tried": tried}
            if used == 1 and self.nodes[t].get("ariadne"):
                self._open(self.nodes[t]["ariadne"], used + 1, dict(finding, heal_of=t))
            else:
                self._reopen(t, used + 1, finding)
        return "failed:healing"

    def _reopen(self, target, attempt, finding, write=True):
        """Take target and everything downstream of it back to unlit, then ring target again."""
        self._w({"t": "reopen", "node": target}, write)
        seen, stack = set(), [target]
        while stack:
            m = stack.pop()
            if m in seen:
                continue
            seen.add(m)
            for wid in self.wires_of.get(m, ()):
                stack += self.wire[wid]["releases"]
        for m in seen:
            if m in self.lit:
                del self.lit[m]
                if not self.nodes[m].get("side"):
                    self.lit_ns -= 1
                self.grid.cell.pop(self.grid.pos[m], None)
                for wid in self.wires_of.get(m, ()):
                    self.left[wid] += 1
                    if wid in self.handshakes:
                        del self.handshakes[wid]
                        for r in self.wire[wid]["releases"]:
                            self.need[r] += 1
            if m != target:
                self.calls.pop(m, None)
                if m in self.ready:
                    self.ready.remove(m)
                if m in self.deliver_left or m in self.W["deliver"]:
                    self.deliver_left.add(m)
        if write:
            self._open(target, attempt, finding)

    # ---- lights, wires, handshakes --------------------------------------
    def _light(self, n, ph, write=True, payload=None):
        if n not in self.lit and not self.nodes[n].get("side"):
            self.lit_ns += 1
        self.lit[n] = ph
        self.grid.light(n, ph)
        if self.trace is not None and payload is not None:
            self.trace.observe(n, payload)
        h = self.nodes[n].get("heals")
        if h and write:
            fin = self.calls[n]["frame"].get("finding", {})
            self._reopen(h, self.attempts.get(h, 1), {"red": fin.get("red"), "tried": fin.get("tried"),
                                                      "cause": (payload or {}).get("value")})
            return
        for wid in self.wires_of.get(n, ()):
            self.left[wid] -= 1
            if self.left[wid] == 0:
                self._fire(wid, write)
        if n in self.deliver_left:
            self.deliver_left.discard(n)
            if not self.deliver_left and not self.closed:
                self.closed, self.outcome = True, "delivered"
                self._w({"t": "deliver"}, write)

    def _fire(self, wid, write=True):
        w = self.wire[wid]
        h = sha(canon([wid, sorted(self.lit[l] for l in w["lights"])]))
        if write:
            for c in w.get("checks", ()):
                fn = self.checks.get(c)
                r = fn(SimpleNamespace(wire=w, lights={l: self.lit[l] for l in w["lights"]}, host=self.host, box=self)) if fn else "no check registered"
                if r:   # a failed chord check keeps the handshake from forming
                    self._w({"t": "chord_refused", "wire": wid, "why": c + ": " + r})
                    return
        self.handshakes[wid] = h
        self._w({"t": "handshake", "wire": wid, "hash": h}, write)
        for r in w["releases"]:
            self.need[r] -= 1
            if self.need[r] == 0 and not self.nodes[r].get("side"):
                self.ready.append(r)

    # ---- the line goes dead ---------------------------------------------
    def ringing(self):
        return [n for n in self.order if n in self.calls and self.calls[n]["state"] == RINGING]

    def waiting_for(self):
        return {n: [self.wire[w]["lights"] for w in self.wires_of.get(n, ())] for n in self.ringing()}

    def check_wiring(self):
        """Before any worker is called: every rule, definition and card name a model ticket mentions must resolve to text inside it.
        One that does not is a wiring fault (not a spec gap) and ends the run naming the ticket and the name. Returns the faults."""
        from . import wiring
        W = self.W
        if "scopes" not in W:
            return []
        uni = wiring.universe(W, W.get("shapes"))
        out = []
        for n, v in self.nodes.items():
            if v.get("mode") != "model" or v.get("side"):
                continue
            frame = {"loaded": v.get("loaded"), "instruction": v.get("instruction")}
            if "shapes" in (v.get("needs") or {}) and W.get("shapes"):
                frame["needs"] = {"shapes": {"shapes": W["shapes"]}}
            d = wiring.dangling(frame, uni)
            if d:
                out.append((n, d))
        if out:
            n, d = out[0]
            self._terminal(n, "wiring_fault", "ticket %s mentions %s but carries no text for %s" % (n, ", ".join(x[1] for x in d), "it" if len(d) == 1 else "them"))
        return out

    def abandon(self, node, cause):
        """The worker crashed, timed out or never answered; the call drops."""
        c = self.calls.get(node)
        if self.closed or c is None or c["state"] != RINGING:
            return
        c["state"] = DROPPED
        self.last = self.last or {"node": node, "result": cause}
        self._terminal(node, cause, cause)

    def finish(self, cause="never_pressed"):
        """End of run: delivery, or exactly one terminal record."""
        if self.closed:
            return self.outcome
        r = self.ringing()
        key = r[0] if r else next((n for n in self.nodes if n not in self.lit and not self.nodes[n].get("side")), None)
        if key is None:
            return self.outcome
        if r:
            self.calls[key]["state"] = DROPPED
        self._terminal(key, cause, cause)
        return self.outcome

    resume = finish

    def _terminal(self, node, cause, why, write=True):
        if self.closed:
            return
        self.closed, self.outcome = True, "terminal"
        call = self.calls.get(node) or {}
        rec = {"t": "terminal", "key": node, "cause": cause, "why": why, "revision": self.revision,
               "chord": [self.wire[w]["lights"] for w in self.wires_of.get(node, ())],
               "waiting_on": [self.wire[w]["lights"] for w in self.win.get(node, ())],
               "last": self.last, "healing_used": self.attempts.get(node, 0), "attempt": call.get("attempt")}
        self._w(rec, write)
        for n in self.ringing():           # no call may be left open
            self.calls[n]["state"] = DROPPED
        if write and self.terminals is not None:
            self.terminals.append(dict(rec, run=self.run))

    # ---- restart ----------------------------------------------------------
    def _replay(self):
        if not self.knot.verify():
            raise ValueError("knot chain broken")
        for rec in self.knot.records():
            t = rec["t"]
            if t == "issue":
                n = rec["node"]
                if n in self.ready:
                    self.ready.remove(n)
                self.calls[n] = self._make_call(n, rec["attempt"], rec.get("finding"))
                if self.calls[n]["ticket"] != rec["ticket"]:
                    raise ValueError("replayed ticket differs for " + n)
                self.order.append(n)
                self.attempts[n] = max(self.attempts.get(n, 0), rec["attempt"])
            elif t == "lit":
                self.calls[rec["node"]]["state"] = CONNECTED
                self.last = {"node": rec["node"], "result": "lit", "hash": rec["hash"]}
                h = self.nodes[rec["node"]].get("heals")
                if h:
                    self.lit[rec["node"]] = rec["hash"]
                else:
                    self._light(rec["node"], rec["hash"], write=False)
            elif t == "reopen":
                self._reopen(rec["node"], 0, None, write=False)
            elif t == "fail":
                if rec["node"] in self.calls:
                    self.calls[rec["node"]]["state"] = DROPPED
                self.last = {"node": rec["node"], "result": "failed", "why": rec["why"], "hash": rec["hash"]}
                if rec.get("target"):
                    self.refused.setdefault(rec["target"], set()).add(self.lit.get(rec["target"], rec["hash"]))
                    self.attempts[rec["target"]] = max(self.attempts.get(rec["target"], 0), rec["healing_used"] + 1)
            elif t == "dark":
                self.last = {"node": rec["node"], "result": "dark:" + rec["why"]}
            elif t in ("terminal", "deliver"):
                self.closed = True
                self.outcome = "terminal" if t == "terminal" else "delivered"
                for n in self.ringing():
                    self.calls[n]["state"] = DROPPED

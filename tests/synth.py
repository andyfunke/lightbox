"""Generated tracks and scripted workers for the tests. Nothing here names a real job."""
import random
from lightbox.knot import canon, sha

CHECKS = ["R.bound", "R.output", "R.revision", "R.current"]
CHECKS_S, SHAPE = CHECKS, {"value": "nonempty_str"}


def track(n, width=50, seed=1, fan=2, rules=None):
    """A layered track of about n nodes. Each node waits for up to `fan` nodes of the layer before."""
    rnd = random.Random(seed)
    nodes, wires, layers, i = {}, [], [], 0
    while i < n:
        layer = []
        for _ in range(min(width, n - i)):
            nid = "n%07d" % i
            nodes[nid] = {"op": "x", "output": "out_" + nid, "checks": CHECKS_S,
                          "shape": SHAPE, "loaded": {}, "needs": {}}
            if layers:
                parents = rnd.sample(layers[-1], min(fan, len(layers[-1])))
                wires.append({"id": "w" + nid, "lights": parents, "releases": [nid]})
            layer.append(nid)
            i += 1
        layers.append(layer)
    used = {l for w in wires for l in w["lights"]}
    sinks = [x for x in nodes if x not in used]
    nodes["END"] = {"op": "end", "output": "out_END", "checks": CHECKS_S, "shape": SHAPE, "loaded": {}, "needs": {}}
    wires.append({"id": "wEND", "lights": sinks, "releases": ["END"]})
    return {"nodes": nodes, "wires": wires, "deliver": ["END"]}


def payload(call, **over):
    f = call["frame"]
    p = {"ticket": f["ticket"], "evidence": "read it", "consumed": True, "output": "out_" + f["node"],
         "revision": f["revision"], "current": True, "value": "v-" + f["node"], "missing": []}
    p.update(over)
    return p


def emission(call, **over):
    p = payload(call, **over)
    return {"node": call["frame"]["node"], "ticket": call["frame"]["ticket"], "payload_hash": sha(canon(p)), "payload": p}


def drive(box, order_seed=None, max_calls=None):
    """Answer every call with a correct emission until nothing is ringing. Returns calls answered."""
    rnd = random.Random(order_seed) if order_seed is not None else None
    n = 0
    pending = box.tickets()
    while pending and not box.closed:
        if rnd:
            rnd.shuffle(pending)
        call = pending.pop()
        box.emit(emission(call))
        n += 1
        pending += box.tickets()
        if max_calls and n >= max_calls:
            break
    return n


def with_needs(w, port="in"):
    """Every released node receives its parents' slices on one port and requires it (the receiver's needed field)."""
    for wr in w["wires"]:
        for r in wr["releases"]:
            w["nodes"][r]["needs"] = {port: list(wr["lights"])}
            w["nodes"][r]["require"] = [port]
            w["nodes"][r]["in"] = ["in.fields"]
            w["nodes"][r]["checks"] = list(w["nodes"][r]["checks"]) + ["R.missing"]
    return w

"""One script. Ask the next open call; the model call is one swappable function; the reply goes back verbatim."""
from .knot import canon, sha
from .wires import WIRES


def emission(call, value, reply=None):
    """Wrap an answer as a keypress. `value` for wires; `reply` is a model's whole reply object."""
    p = reply if reply is not None else {"value": value}
    return {"node": call["frame"]["node"], "ticket": call["ticket"], "payload": p, "payload_hash": sha(canon(p)) if isinstance(p, dict) else None}


def run(box, carrier, host, max_calls=100000):
    """carrier(frame) -> reply dict. Raises or returns None when the worker is gone. Returns the box outcome."""
    asked, n = set(), 0
    while not box.closed and n < max_calls:
        box.tickets()
        todo = [x for x in box.ringing() if (x, box.calls[x]["ticket"]) not in asked]
        if not todo:
            break
        node = todo[0]
        call = box.calls[node]
        asked.add((node, call["ticket"]))
        n += 1
        spec = box.nodes[node]
        try:
            if spec["mode"] == "wire":
                e = emission(call, WIRES[spec["kind"]](call["frame"], host))
            else:
                reply = carrier(call["frame"])
                e = emission(call, None, reply)
        except Exception as ex:
            box.abandon(node, "worker_crash:" + type(ex).__name__)
            break
        if box.emit(e) == "dark":
            box.abandon(node, "dark_reply")
    return box.finish()

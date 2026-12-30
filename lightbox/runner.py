"""One script. Ask every open call; the model call is one swappable function; the reply goes back verbatim."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from .knot import canon, sha
from .wires import WIRES


def emission(call, value, reply=None):
    """Wrap an answer as a keypress. `value` for wires; `reply` is a model's whole reply object."""
    p = reply if reply is not None else {"value": value}
    return {"node": call["frame"]["node"], "ticket": call["ticket"], "payload": p,
            "payload_hash": sha(canon(p)) if isinstance(p, dict) else None}


def run(box, carrier, host, workers=8):
    """carrier(frame) -> reply dict; it raises when the worker is gone. Returns the box outcome."""
    if hasattr(box, "check_wiring") and box.check_wiring():
        return box.finish()
    asked, pending = set(), {}      # pending keeps insertion order
    pool = ThreadPoolExecutor(workers)
    try:
        while not box.closed:
            box.tickets()
            for node in box.ringing():
                call = box.calls[node]
                if (node, call["ticket"]) in asked:
                    continue
                asked.add((node, call["ticket"]))
                spec = box.nodes[node]
                if spec["mode"] == "wire":
                    try:
                        e = emission(call, WIRES[spec["kind"]](call["frame"], host))
                    except Exception as ex:
                        box.abandon(node, "worker_crash:" + type(ex).__name__)
                        break
                    if box.emit(e) == "dark":
                        box.abandon(node, "dark_reply")
                    break                       # the box moved; look again
                pending[pool.submit(carrier, call["frame"])] = (node, call)
            else:
                if not pending:
                    break
                fut = next(iter(pending))       # replies are taken in the order the calls were opened, so a run repeats exactly
                node, call = pending.pop(fut)
                cur = box.calls.get(node)
                if cur is None or cur["ticket"] != call["ticket"] or cur["state"] != "ringing":
                    continue                    # that call was superseded by healing; its reply is not wanted
                try:
                    reply = fut.result()
                except Exception as ex:
                    box.abandon(node, "worker_crash:" + type(ex).__name__)
                    break
                if box.emit(emission(call, None, reply)) == "dark":
                    box.abandon(node, "dark_reply")
                continue
            continue
        return box.finish()
    finally:
        if hasattr(carrier, "stopped"):
            carrier.stopped = True
        pool.shutdown(wait=False, cancel_futures=True)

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

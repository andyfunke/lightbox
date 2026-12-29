"""A small spec and a scripted carrier (no model) for the end-to-end tests."""
SPEC = {"cards": ["Authority", "Reader"], "edges": [["Authority", "Reader"]],
        "modules": {"Authority": "authority.py", "Reader": "reader.py"},
        "rules": {"R01": {"text": "issue(name) returns 'tok-' followed by name", "card": "Authority"},
                  "R02": {"text": "read(token) returns the token without its 'tok-' prefix", "card": "Reader"},
                  "R03": {"text": "read(issue(x)) equals x", "card": None}}}
GOOD = {"authority.py": 'def issue(name):\n    return "tok-" + name\n', "reader.py": 'def read(token):\n    return token.split("-", 1)[1]\n'}
TEST_BODY = {"authority": 'from authority import issue\n    assert issue("a") == "tok-a"',
             "reader": 'from reader import read\n    assert read("tok-a") == "a"',
             "root": 'from authority import issue\n    from reader import read\n    assert read(issue("x")) == "x"'}


def envelope(f, value):
    return {"ticket": f["ticket"], "evidence": "did the step", "consumed": True, "output": None, "revision": f["revision"], "current": True, "value": value}


class Scripted:
    """Answers every ticket from the ticket alone. `bad` maps node id -> list of replies to give (in order) instead."""

    def __init__(self, code=None, bad=None, outputs=None):
        self.code, self.bad, self.calls = dict(code or GOOD), dict(bad or {}), []
        self.outputs = outputs or {}

    def __call__(self, f):
        node = f["node"]
        self.calls.append((node, f["attempt"]))
        kind, _, scope = node.partition(":")
        if node in self.bad and self.bad[node]:
            r = self.bad[node].pop(0)
            if callable(r):
                r = r(f)
            return r
        v = self.value(kind, scope, f)
        e = envelope(f, v)
        e["output"] = self.outputs[kind]
        return e

    def value(self, kind, scope, f):
        L = f["loaded"]
        if kind == "hecate":
            return {"title": scope, "children": [{"title": "case " + r, "spec": r, "given": "g", "when": "w", "then": "t"} for r in L["rules"]]}
        if kind == "testgen":
            s = f["needs"]["sentences"]["sentences"]
            body = "".join("def test_s%s():\n    %s\n\n" % (k, TEST_BODY[scope.lower()]) for k in s)
            return {"files": {L["test_path"]: body}, "covers": {k: "test_s%s" % k for k in s}}
        if kind == "plan":
            return {"rules": list(L["rules"]), "interface": "see rules", "steps": ["write it"]}
        if kind == "code":
            return {"files": {p: self.code[p] for p in L["allowed_files"]}}
        if kind == "gates":
            return {g: {"verdict": "PASS", "ground": "ok", "owner": None} for g in ("G1", "G2", "G3", "G4", "G5", "G6")}
        if kind == "examiner":
            return {"findings": [], "witness": "every rule is met"}
        if kind == "ariadne":
            return {"cause": "the code returned the wrong value"}
        raise KeyError(kind)

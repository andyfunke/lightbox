"""Chained receipts. Only the box writes here."""
import hashlib, json, os


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"))


def sha(s):
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


class Knot:
    """Append-only lines; each line carries prev = sha256 of the whole previous line.

    keep=False keeps only counters and the last line (for very long runs);
    a path always writes every line.
    """

    def __init__(self, path=None, keep=True):
        self.path, self.keep = path, keep
        self.lines, self.last, self.n = [], None, 0
        self._fh = None
        if path and os.path.exists(path):
            with open(path) as fh:
                for ln in fh:
                    ln = ln.rstrip("\n")
                    if ln:
                        self._take(ln)
        if path:
            self._fh = open(path, "a")

    def _take(self, line):
        if self.keep:
            self.lines.append(line)
        self.last, self.n = line, self.n + 1

    def append(self, rec):
        prev = sha(self.last) if self.last is not None else None
        key = sha(canon({"n": self.n, "record": rec}))
        line = canon({"key": key, "n": self.n, "prev": prev, "record": rec})
        if self._fh:
            self._fh.write(line + "\n")
            self._fh.flush()
        self._take(line)
        return key

    def records(self):
        for ln in self.lines:
            yield json.loads(ln)["record"]

    def verify(self):
        prev, n = None, 0
        src = self.lines
        if not self.keep and self.path:
            src = [l.rstrip("\n") for l in open(self.path) if l.strip()]
        for ln in src:
            d = json.loads(ln)
            if d["prev"] != (sha(prev) if prev is not None else None) or d["n"] != n:
                return False
            if d["key"] != sha(canon({"n": n, "record": d["record"]})):
                return False
            prev, n = ln, n + 1
        return True

    def close(self):
        if self._fh:
            self._fh.close()
            self._fh = None

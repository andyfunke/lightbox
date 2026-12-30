import json, os
from .knot import canon, sha


class Store:
    """Accepted payloads by hash. In memory, or in a directory so a restart keeps every accepted emission."""

    def __init__(self, path=None, keep=True):
        self.path, self.mem, self.keep = path, {}, keep
        if path:
            os.makedirs(path, exist_ok=True)

    def put(self, h, payload):
        if not self.keep:
            return
        if self.path:
            fp = os.path.join(self.path, h)
            if not os.path.exists(fp):
                with open(fp, "w") as fh:
                    fh.write(canon(payload))
        else:
            self.mem[h] = payload

    def get(self, h):
        """The slice, only if its bytes still hash to the charge's key; changed bytes void the charge."""
        if self.path:
            with open(os.path.join(self.path, h)) as fh:
                p = json.load(fh)
        else:
            p = self.mem[h]
        if sha(canon(p)) != h:
            raise ValueError("slice bytes changed; the charge is void")
        return p

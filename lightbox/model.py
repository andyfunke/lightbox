"""The carrier: one function that sends one ticket to one fresh worker and returns its reply untouched.

FileCarrier writes the ticket to a file and waits for the reply file. Whatever answers (a fresh agent,
a script, a person's chat) sees only that file. It is the only place a model enters; the box never calls it.
"""
import json, os, time


class FileCarrier:
    def __init__(self, folder, timeout=3600, poll=2.0, log=print):
        self.folder, self.timeout, self.poll, self.log = folder, timeout, poll, log
        self.stopped = False
        os.makedirs(folder, exist_ok=True)

    def __call__(self, frame):
        tid = frame["ticket"]
        tp, rp = os.path.join(self.folder, tid + ".ticket.json"), os.path.join(self.folder, tid + ".reply.json")
        with open(tp + ".tmp", "w") as fh:
            json.dump(frame, fh, indent=1)
        os.replace(tp + ".tmp", tp)
        self.log("AWAIT %s %s %s %s" % (tid, frame["node"], tp, rp))
        t0 = time.time()
        while not os.path.exists(rp):
            if self.stopped or time.time() - t0 > self.timeout:
                raise TimeoutError(tid)
            time.sleep(self.poll)
        with open(rp) as fh:
            return json.load(fh)         # verbatim: the box checks it, the carrier does not

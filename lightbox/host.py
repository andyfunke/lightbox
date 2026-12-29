"""Horus-side computation: runs the tests itself. Code only, no model."""
import os, re, subprocess, sys, tempfile


class PyHost:
    def run_pytest(self, code_files, test_files, timeout=180):
        """Write the files to a fresh directory and run pytest on the tests. Returns counts and red rows."""
        with tempfile.TemporaryDirectory() as d:
            for tree in (code_files, test_files):
                for path, src in tree.items():
                    fp = os.path.join(d, path)
                    os.makedirs(os.path.dirname(fp), exist_ok=True)
                    with open(fp, "w") as fh:
                        fh.write(src)
            env = dict(os.environ, PYTHONPATH=d, PYTHONDONTWRITEBYTECODE="1")
            try:
                p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", "--tb=short", "tests"],
                                   cwd=d, env=env, capture_output=True, text=True, timeout=timeout)
                out = p.stdout + p.stderr
            except subprocess.TimeoutExpired:
                return {"total": 0, "passed": 0, "failed": 0, "errors": 1, "red": [{"test": "timeout", "file": "", "text": "timeout"}]}
        n = lambda w: int((re.findall(r"(\d+) " + w, out) or ["0"])[-1])
        passed, failed, errors = n("passed"), n("failed"), n("error")
        red = []
        for m in re.finditer(r"^(FAILED|ERROR) (\S+?)(?:::(\S+))?(?: - (.*))?$", out, re.M):
            red.append({"test": m.group(3) or m.group(2), "file": m.group(2).split("::")[0], "text": (m.group(4) or "") + _near(out, m.group(3) or m.group(2))})
        return {"total": passed + failed + errors, "passed": passed, "failed": failed, "errors": errors, "red": red}


def _near(out, name):
    i = out.find(name)
    return out[max(0, i - 600):i + 600] if i >= 0 else ""

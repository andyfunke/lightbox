"""Horus-side computation: runs the tests itself. Code only, no model."""
import atexit, os, re, shutil, subprocess, sys, tempfile, threading


class PyHost:
    """Runs the suite in a work folder that a throwaway venv can import under `python -I` (one .pth, made once)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._base = None

    def _setup(self):
        if self._base is None:
            base = tempfile.mkdtemp(prefix="lbhost-")
            work = os.path.join(base, "work")
            os.makedirs(work)
            py = sys.executable
            try:
                v = os.path.join(base, "venv")
                subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", v], check=True, capture_output=True, timeout=120)
                py = os.path.join(v, "bin", "python")
                sp = subprocess.run([py, "-c", "import site;print(site.getsitepackages()[0])"], check=True, capture_output=True, text=True).stdout.strip()
                with open(os.path.join(sp, "project_root.pth"), "w") as fh:
                    fh.write(work + "\n")
            except Exception:
                py = sys.executable
            self._base, self._work, self._py = base, work, py
            atexit.register(shutil.rmtree, base, True)
        return self._work, self._py

    def run_pytest(self, code_files, test_files, timeout=180):
        """Write the files to the work folder and run pytest on the tests. Returns counts and red rows."""
        with self._lock:
            d, py = self._setup()
            for e in os.listdir(d):
                shutil.rmtree(os.path.join(d, e), True) if os.path.isdir(os.path.join(d, e)) else os.remove(os.path.join(d, e))
            for tree in (code_files, test_files):
                for path, src in tree.items():
                    fp = os.path.join(d, path)
                    os.makedirs(os.path.dirname(fp), exist_ok=True)
                    with open(fp, "w") as fh:
                        fh.write(src)
            env = dict(os.environ, PYTHONPATH=d, PYTHONDONTWRITEBYTECODE="1")
            try:
                p = subprocess.run([py, "-m", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", "--tb=short", "tests"],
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

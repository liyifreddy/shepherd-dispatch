"""The session registry: one TSV file shared by every command, written under a lock.

Reading takes no lock: every write goes to a temporary file that replaces the registry in one
rename, so a reader always sees one whole version. Writers take the lock for the read-modify-write
only, and wait for it at most registry.lock_timeout seconds; then LockBusy names the holder."""
import contextlib
import fcntl
import os
import tempfile
import threading
import time

FIELDS = ["name", "role", "tool", "model", "effort", "window", "native_id", "cwd",
          "prompt_path", "prompt_sha256", "log_path", "state", "started", "ended", "note"]


def path(cfg):
    return os.path.join(cfg["state_dir"], "sessions.tsv")


def _clean(v):
    return " ".join(str(v if v is not None else "").replace("\t", " ").splitlines())


def _read(p):
    rows = []
    try:
        with open(p, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return rows
    if not lines:
        return rows
    head = lines[0].split("\t")
    for line in lines[1:]:
        if not line.strip():
            continue
        vals = line.split("\t")
        r = {k: "" for k in FIELDS}
        r.update(dict(zip(head, vals)))
        rows.append(r)
    return rows


def _write(p, rows):
    d = os.path.dirname(p)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".sessions.", suffix=".tsv")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\t".join(FIELDS) + "\n")
        for r in rows:
            f.write("\t".join(_clean(r.get(k, "")) for k in FIELDS) + "\n")
    os.replace(tmp, p)


class LockBusy(Exception):
    """A lock was not free within the time allowed. holders: [(pid, mode)] from /proc/locks."""

    def __init__(self, lock_path, holders, waited):
        self.lock_path, self.holders, self.waited = lock_path, holders, waited
        pids = ", ".join(str(p) for p, _ in holders) or "?"
        super().__init__("%s held by pid %s for %ds" % (lock_path, pids, waited))

    @property
    def pid(self):
        return self.holders[0][0] if self.holders else None


def lock_timeout(cfg):
    try:
        return float((cfg.get("registry") or {}).get("lock_timeout", 15))
    except (TypeError, ValueError):
        return 15.0


def _read_text(p, timeout=1.0):
    """Small kernel file read in a helper thread. -> text or "" (missing, refused or no answer)."""
    box = {}

    def work():
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                box["v"] = fh.read()
        except OSError:
            pass
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout)
    return box.get("v", "")


def flock_holders(lock_path):
    """[(pid, "READ"/"WRITE")] holding a flock on lock_path now (Linux /proc/locks; [] elsewhere).
    Waiters (the "->" lines) are left out."""
    try:
        ino = os.stat(lock_path).st_ino
    except OSError:
        return []
    out = []
    for line in _read_text("/proc/locks").splitlines():
        f = line.split()
        if len(f) < 6 or f[1] == "->" or f[1] != "FLOCK":
            continue
        if f[5].rsplit(":", 1)[-1] == str(ino):
            try:
                out.append((int(f[4]), f[3]))
            except ValueError:
                pass
    return out


def flock_wait(fileobj, mode, timeout, lock_path):
    """flock with a limit: poll LOCK_NB until timeout seconds pass (0 or less: wait for ever).
    -> None when taken; raises LockBusy naming the holder(s) otherwise."""
    if timeout is None or timeout <= 0:
        fcntl.flock(fileobj, mode)
        return
    t0 = time.time()
    pause = 0.01
    while True:
        try:
            fcntl.flock(fileobj, mode | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            pass
        except OSError as e:
            if e.errno not in (11, 35):      # EAGAIN / EWOULDBLOCK on BSDs
                raise
        if time.time() - t0 >= timeout:
            waited = time.time() - t0        # before the look at who holds it, which can take a second
            raise LockBusy(lock_path, flock_holders(lock_path), waited)
        time.sleep(pause)
        pause = min(pause * 2, 0.2)


@contextlib.contextmanager
def locked(cfg, timeout=None):
    """Yield the row list; whatever it holds at exit is written back atomically.
    Waits for the lock at most `timeout` (default registry.lock_timeout) seconds, else LockBusy."""
    p = path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".lock", "a") as lk:
        flock_wait(lk, fcntl.LOCK_EX, lock_timeout(cfg) if timeout is None else timeout, p + ".lock")
        try:
            rows = _read(p)
            yield rows
            _write(p, rows)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def load(cfg):
    """A snapshot of the rows. No lock: writes replace the file in one rename (see _write)."""
    return _read(path(cfg))


class ReadSlow(Exception):
    """The registry file did not answer within the time allowed (a stalled disk or kernel)."""

    def __init__(self, p, waited):
        self.path, self.waited = p, waited
        super().__init__("reading %s took over %gs" % (p, waited))


_slow_reader = {}


def load_timed(cfg, timeout):
    """load() in a helper thread: no answer in `timeout` seconds -> ReadSlow. While that read is
    still stuck, later calls raise ReadSlow at once instead of starting another stuck thread."""
    if not timeout or timeout <= 0:
        return load(cfg)
    p = path(cfg)
    old = _slow_reader.get(p)
    if old is not None and old.is_alive():
        raise ReadSlow(p, timeout)
    box = {}

    def work():
        try:
            box["v"] = _read(p)
        except Exception as e:              # pragma: no cover - passed on to the caller
            box["e"] = e
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        _slow_reader[p] = t
        raise ReadSlow(p, timeout)
    _slow_reader.pop(p, None)
    if "e" in box:
        raise box["e"]
    return box["v"]


def find(rows, name):
    """Latest row with this name (a name can be reused after close --force)."""
    hit = [r for r in rows if r["name"] == name]
    return hit[-1] if hit else None


def update(cfg, name, **fields):
    with locked(cfg) as rows:
        r = find(rows, name)
        if r is None:
            raise KeyError(name)
        r.update({k: v for k, v in fields.items() if v is not None})
        return dict(r)

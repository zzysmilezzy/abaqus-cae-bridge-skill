"""Main-thread file bridge for an already-open Abaqus/CAE session.

Run from Abaqus/CAE with File > Run Script. The bridge watches JSON files in
E:\\Abaqus-Codex job\\.abaqus_cae_bridge and executes submitted Abaqus Python code on the
main CAE scripting thread.
"""

from __future__ import print_function

import errno
import json
import os
import re
import sys
import time
import traceback

try:
    from StringIO import StringIO
except ImportError:
    from io import StringIO


DEFAULT_BRIDGE_DIR = r"E:\Abaqus-Codex job\.abaqus_cae_bridge"
BRIDGE_DIR = os.path.abspath(os.environ.get("CODEX_ABAQUS_BRIDGE_DIR", DEFAULT_BRIDGE_DIR))
INBOX = os.path.join(BRIDGE_DIR, "inbox.json")
OUTBOX = os.path.join(BRIDGE_DIR, "outbox.json")
ACTIVE = os.path.join(BRIDGE_DIR, "active.json")
STOP_FILE = os.path.join(BRIDGE_DIR, "stop.flag")
POLL_SECONDS = 0.2

_bridge_namespace = {"__name__": "__main__"}


def bridge_stop():
    with open(STOP_FILE, "ab"):
        pass


class BridgeLock(object):
    """An OS-held lock that releases automatically if its process exits."""

    def __init__(self, directory, name):
        self.path = os.path.join(directory, name + ".lock")
        self.handle = None

    def acquire(self):
        _ensure_dir(os.path.dirname(self.path))
        handle = open(self.path, "a+b")
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (IOError, OSError) as exc:
            handle.close()
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                return False
            raise
        self.handle = handle
        return True

    def release(self):
        self.handle.close()
        self.handle = None


def bridge_is_running(directory):
    owner = BridgeLock(directory, "cae-owner")
    if owner.acquire():
        owner.release()
        return False
    return True


def _ensure_dir(path):
    if not os.path.isdir(path):
        try:
            os.makedirs(path)
        except OSError:
            if not os.path.isdir(path):
                raise


def atomic_write(path, text):
    tmp_path = path + ".tmp"
    with open(tmp_path, "wb") as handle:
        handle.write(text.encode("utf-8"))
    if os.path.exists(path):
        os.remove(path)
    os.rename(tmp_path, path)


def _read_active_request():
    try:
        with open(ACTIVE, "rb") as handle:
            request = json.loads(handle.read().decode("utf-8"))
        return {"id": request["id"], "code": request["code"]}
    except Exception:
        return {
            "id": "unknown",
            "code": "",
            "_load_error": traceback.format_exc(),
        }


def claim_request():
    """Move an inbox request into the in-flight slot before dispatch."""
    if os.path.exists(ACTIVE) or not os.path.exists(INBOX):
        return None
    os.rename(INBOX, ACTIVE)
    return _read_active_request()


def start_bridge():
    sender = BridgeLock(BRIDGE_DIR, "sender")
    if not sender.acquire():
        raise RuntimeError("A Codex request is still waiting in %s" % BRIDGE_DIR)
    try:
        owner = BridgeLock(BRIDGE_DIR, "cae-owner")
        if not owner.acquire():
            raise RuntimeError("Another Abaqus bridge already owns %s" % BRIDGE_DIR)
        try:
            for path in (INBOX, OUTBOX, ACTIVE, STOP_FILE):
                if os.path.exists(path):
                    os.remove(path)
        except Exception:
            owner.release()
            raise
        return owner
    finally:
        sender.release()


def _extract_error_line(source, exc, tb_text):
    lineno = getattr(exc, "lineno", None)
    if lineno is not None:
        return lineno
    matches = re.findall(r'File "<codex-abaqus-bridge>", line (\d+)', tb_text)
    if matches:
        try:
            return int(matches[-1])
        except Exception:
            return None
    return None


def _extract_excerpt(source, lineno, radius=2):
    if lineno is None:
        return None
    lines = source.splitlines()
    index = lineno - 1
    if index < 0 or index >= len(lines):
        return None
    start = max(0, index - radius)
    end = min(len(lines), index + radius + 1)
    out = []
    for pos in range(start, end):
        marker = ">>" if pos == index else "  "
        out.append("%s %4d | %s" % (marker, pos + 1, lines[pos]))
    return "\n".join(out)


def _core_error_line(tb_text, exc):
    lines = [line for line in tb_text.splitlines() if line.strip()]
    if lines:
        return lines[-1]
    return str(exc)


def _format_error(source, exc, tb_text):
    error_type = type(exc).__name__
    lineno = _extract_error_line(source, exc, tb_text)
    location = " at line %s" % lineno if lineno else ""
    parts = [tb_text.rstrip(), "", "Codex Abaqus bridge summary:"]
    parts.append("  %s%s: %s" % (error_type, location, _core_error_line(tb_text, exc)))

    excerpt = _extract_excerpt(source, lineno)
    if excerpt:
        parts.append("  Code excerpt:")
        parts.extend("    " + line for line in excerpt.splitlines())

    text = str(exc)
    if error_type == "KeyError":
        parts.append(
            "  Hint: a model, part, set, surface, or job name may differ from the script. "
            "Run abaqus_bridge_send.py --get-model-info or --list-jobs to inspect names."
        )
    elif error_type == "AttributeError":
        parts.append(
            "  Hint: inspect the live object with dir(...), or run --get-model-info for common CAE containers."
        )
    elif error_type == "NameError":
        match = re.search(r"name '([^']+)' is not defined", text)
        missing = match.group(1) if match else ""
        if missing and missing.isupper():
            parts.append(
                "  Hint: uppercase Abaqus constants usually require: from abaqusConstants import *"
            )
        else:
            parts.append("  Hint: check variable scope or run a smaller probe before continuing.")
    elif error_type == "TypeError":
        parts.append("  Hint: check the Abaqus API call signature and keyword names for this version.")

    return "\n".join(parts) + "\n"


def _execute(req):
    output = StringIO()
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    error = req.get("_load_error", "")
    ok = not bool(error)

    if ok:
        try:
            sys.stdout = output
            sys.stderr = output
            from abaqus import mdb, session
            _bridge_namespace.update(mdb=mdb, session=session, bridge_stop=bridge_stop)
            source = req.get("code", "")
            code_obj = compile(source, "<codex-abaqus-bridge>", "exec")
            exec(code_obj, _bridge_namespace, _bridge_namespace)
        except Exception as exc:
            ok = False
            error = _format_error(req.get("code", ""), exc, traceback.format_exc())
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

    atomic_write(
        OUTBOX,
        json.dumps(
            {
                "id": req.get("id", "unknown"),
                "ok": ok,
                "output": output.getvalue(),
                "error": error,
            }
        ),
    )


def _refresh_viewports():
    try:
        from abaqus import session
        for viewport_name in session.viewports.keys():
            session.viewports[viewport_name].forceRefresh()
    except Exception:
        pass


def execute_claimed_request(request_id):
    """Called in the CAE kernel for a particular claimed request."""
    if not os.path.exists(ACTIVE):
        return
    request = _read_active_request()
    if request["id"] != request_id:
        return
    try:
        _execute(request)
        _refresh_viewports()
    finally:
        os.remove(ACTIVE)


def run_bridge():
    owner = start_bridge()
    try:
        print("Codex Abaqus bridge watching: %s" % INBOX)
        print("Send commands with abaqus_bridge_send.py. Use --stop to stop.")
        while not os.path.exists(STOP_FILE):
            request = claim_request()
            if request is not None:
                execute_claimed_request(request["id"])
            time.sleep(POLL_SECONDS)
    finally:
        owner.release()
        print("Codex Abaqus bridge stopped")


if __name__ == "__main__":
    run_bridge()


"""Ending the running turn of a session that `close` closes.

Closing the window ends Claude Code and with it its turn. OpenCode, Hermes and Codex run the turn in a background
process of their own; the window only shows it, and the turn goes on without it. Here it is interrupted the way
each tool offers (OpenCode: its service; Hermes, Codex: the interrupt key in the window), then watched until
nothing runs any more."""
import time

from . import adapters, dispatch

WAIT = 30           # seconds to get a turn to end
QUIET = 3           # it counts as stopped after this long with nothing running and nothing new in its record
NO_WAY = 8          # seconds until a window that does not show the turn is given up
PRESS = 2.5         # seconds between two interrupts; Hermes takes two keys within 2 s as "leave at once"


def _running(cfg, r, ad, window):
    """True / False: does a turn of r run now? None when it cannot be told."""
    v = ad.turn_running(r["native_id"], window)
    if v is None and window and r["tool"] == "hermes":
        d = dispatch.input_box_detail(cfg, r["window"], tool="hermes")
        if d and not d.get("guess"):
            v = bool(d.get("busy") or d.get("asks"))
    return v


def _interrupt(cfg, r, ad, window):
    """-> False when there is no way to now: the tool is stopped by a key, and its window is gone or does not show
    the turn (a Hermes resumed meanwhile; the key would make it leave)."""
    if not ad.stop_key:
        ad.interrupt(r["native_id"])
        return True
    if not window or dispatch._shell_there(cfg, r["window"]):
        return False
    if r["tool"] == "hermes":
        d = dispatch.input_box_detail(cfg, r["window"], tool="hermes")
        if not d or not (d.get("busy") or d.get("asks")):
            return False
    dispatch._tmux(cfg, "send-keys", "-t", r["window"], ad.stop_key)
    return True


def stop(cfg, r, force=False):
    """End what runs of session r. -> (result, text for the user):
    "" nothing to stop, "stopped", "running" (it could not be stopped), "unknown" (cannot be told).
    A command the session left in the background (OpenCode) is ended with `force` only, else named."""
    try:
        ad = adapters.get(cfg, r["tool"])
    except SystemExit:
        return "", ""
    if not ad.outlives_window:
        return "", ""
    sid = r["native_id"]
    if not sid:
        return ("unknown", "no session id registered: cannot tell whether it still runs") if ad.may_run() else ("", "")
    window = dispatch.window_alive(cfg, r["window"])
    began = way = time.time()
    was, pressed, quiet, mark = False, 0, None, None
    while True:
        jobs = ad.background(sid)
        if jobs and force:
            ad.stop_background(sid)
        run = _running(cfg, r, ad, window)
        t = time.time()
        if run is None:
            return "unknown", "cannot tell whether %s still runs (%s does not answer)" % (sid, r["tool"])
        if run or jobs and force:
            was, quiet = True, None
            if t - began >= WAIT:
                return "running", "NOT STOPPED, the session still runs: %s" % sid
            if run and t - pressed >= PRESS:
                if _interrupt(cfg, r, ad, window):
                    pressed = way = t
                elif not window or t - way >= NO_WAY:
                    return "running", "NOT STOPPED, the session still runs: %s (no window shows it; by hand: %s)" % (
                        sid, ad.stop_by_hand.format(name=r["name"], id=sid))
        elif not was:
            return "", "no turn was running" + _left(jobs)
        else:
            new = ad.mark(sid)
            if quiet is None or new != mark:
                quiet, mark = t, new
            elif t - quiet >= QUIET:
                return "stopped", "stopped: %s" % sid + _left(jobs)
        time.sleep(0.3)


def _left(jobs):
    return "; still running in the background (it wakes the session when it ends; close --force ends it): %s" % (
        " · ".join(j[:60] for j in jobs)) if jobs else ""


def closed_but_running(cfg, rows):
    """Names of the closed rows whose session still runs a turn. One question per tool, not per row."""
    live = {r["native_id"] for r in rows if r["state"] not in ("closed", "failed", "released")}
    out = set()
    for tool in {r["tool"] for r in rows}:
        ids = {r["native_id"]: r["name"] for r in rows if r["tool"] == tool and r["native_id"]
               and r["state"] in ("closed", "failed", "released") and r["native_id"] not in live}
        if not ids:
            continue
        try:
            ad = adapters.get(cfg, tool)
            hit = ad.running(list(ids)) if ad.outlives_window else ()
        except (SystemExit, Exception):         # ls must work whatever a tool answers
            continue
        out |= {ids[i] for i in hit}
    return out

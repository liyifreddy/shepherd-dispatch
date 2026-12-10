"""`shepherd name`: the next session name from naming.make, so nobody counts letters by hand.

The template and the letter sequence live in the config (naming.make); nothing about them is fixed
here. The next letter is the one after the highest found among the names in the registry for the
same line (and, with scope "day", the same day). --reserve writes a "reserved" row under the
registry lock, so two callers at once never get the same name.
"""
import datetime
import re

from . import registry

FIELD = re.compile(r"\{(\w+)(?::[^{}]*)?\}")


class MakeNameError(ValueError):
    pass


def _mk(cfg, line=None):
    """naming.make, with naming.make.lines[<line>] laid over it when that line has its own rule."""
    mk = dict(cfg["naming"].get("make") or {})
    own = (mk.pop("lines", None) or {}).get(line) if line is not None else None
    mk.pop("lines", None)
    mk.update(own or {})
    return mk


def _wrap(mk):
    return int(mk.get("round_wrap") or 0)


def suffix_for(cfg, tool):
    return (cfg["naming"].get("tool_suffix") or {}).get(tool, "")


def _letter_re(mk):
    letters = mk.get("letters") or "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    one = "[" + "".join(re.escape(c) for c in letters) + "]"
    rf = mk.get("round_format") or "{letter}{round}"
    rounded = (re.escape(rf).replace(r"\{letter\}", "(?P<l2>%s)" % one).replace(r"\{round\}", r"(?P<r>\d+)")
               .replace(r"\{lead\}", "(?P<ld>%s)" % one))
    return "(?:%s|(?P<l1>%s))" % (rounded, one)


def _index(mk, m):
    letters = mk.get("letters") or "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    g = m.groupdict()
    if g.get("l1"):
        return letters.index(g["l1"])
    rnd = letters.index(g["ld"]) + 2 if g.get("ld") else int(g["r"])
    if _wrap(mk) and not g.get("ld") and rnd < 2:
        rnd += _wrap(mk)        # round_wrap 10: "A0" is round 10, "A1" round 11
    return (rnd - 1) * len(letters) + letters.index(m.group("l2")) if rnd >= 2 else letters.index(m.group("l2"))


def letter_at(mk, i):
    letters = mk.get("letters") or "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    rnd, pos = divmod(i, len(letters))
    if rnd == 0:
        return letters[pos]
    lead = letters[rnd - 1] if rnd - 1 < len(letters) else "?"
    shown = (rnd + 1) % _wrap(mk) if _wrap(mk) else rnd + 1
    return (mk.get("round_format") or "{letter}{round}").format(letter=letters[pos], round=shown, lead=lead)


def _name_re(mk, fields):
    """Regex for names made from the template with this line (and day): captures the letter."""
    tpl = mk.get("template") or ""
    out, pos, have_letter = "", 0, False
    for m in FIELD.finditer(tpl):
        out += re.escape(tpl[pos:m.start()])
        k = m.group(1)
        if k == "letter" and not have_letter:
            out += _letter_re(mk)
            have_letter = True
        elif k == "line":
            out += re.escape(fields["line"])
        elif k == "mmdd":
            out += re.escape(fields["mmdd"]) if mk.get("scope") == "day" else r"\d{4}"
        elif k == "date":
            out += re.escape(fields["date"]) if mk.get("scope") == "day" else r"\d{4}-\d{2}-\d{2}"
        else:
            out += ".+?"
        pos = m.end()
    out += re.escape(tpl[pos:])
    return re.compile("^" + out + "$")


def fields_for(cfg, line, card, desc, tool=None, when=None):
    mk = _mk(cfg, line)
    d = when or datetime.datetime.now().astimezone()
    tool = tool or mk.get("default_tool") or "claude"
    num = "".join(re.findall(r"\d+", card or ""))
    if num and mk.get("num_width"):
        num = num.zfill(int(mk["num_width"]))
    return {"line": line or "", "mmdd": d.strftime("%m%d"), "date": d.strftime("%Y-%m-%d"),
            "card": card or "", "num": num, "desc": desc or "", "suffix": suffix_for(cfg, tool)}


def next_name(cfg, rows, line, card, desc, tool=None, when=None):
    """-> the next free name. Raises MakeNameError with the reason when one cannot be made.

    With round_wrap the shown round repeats (…, Z9, A0, …), so the highest letter cannot be told
    from the names alone: the next one follows the line's most recently registered name instead."""
    mk = _mk(cfg, line)
    tpl = mk.get("template") or ""
    if "{letter" not in tpl:
        raise MakeNameError("naming.make.template has no {letter}: %r" % tpl)
    f = fields_for(cfg, line, card, desc, tool, when)
    for k in ("line", "card", "desc"):
        if "{%s" % k in tpl and not f[k]:
            raise MakeNameError("naming.make.template needs --%s" % k)
    if "{num" in tpl and not f["num"]:
        raise MakeNameError("naming.make.template needs a number in --card: %r" % card)
    if re.search(r"\s", "".join(f[k] for k in ("line", "card", "desc"))):
        raise MakeNameError("--line / --card / --desc must not contain whitespace")
    rx = _name_re(mk, f)
    seen = [_index(mk, m) for r in rows for m in [rx.match(r["name"])] if m]
    taken = {r["name"] for r in rows}
    if _wrap(mk):
        i = seen[-1] + 1 if seen else 0
    else:
        i = max(seen) + 1 if seen else 0
    from .handover import fill
    while True:
        name = fill(tpl, dict(f, letter=letter_at(mk, i)))
        if name not in taken:
            break
        i += 1
    pat = cfg["naming"].get("pattern")
    if pat and not re.search(pat, name):
        raise MakeNameError("made %s, but it does not match naming.pattern %s; fix naming.make.template" % (name, pat))
    return name


def reserve(cfg, line, card, desc, tool=None, role="", stamp=""):
    """Make the next name and register it as reserved, under the registry lock. -> name."""
    with registry.locked(cfg) as rows:
        name = next_name(cfg, rows, line, card, desc, tool)
        rows.append({"name": name, "role": role or "", "tool": tool or "", "model": "", "effort": "",
                     "window": "", "native_id": "", "cwd": "", "prompt_path": "", "prompt_sha256": "",
                     "log_path": "", "state": "reserved", "started": stamp, "ended": "",
                     "note": "reserved (card %s)" % card})
    return name

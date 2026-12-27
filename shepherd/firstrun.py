"""First-time setup: `shepherd init` and `shepherd op` without a config.

  shepherd init --defaults [--lang xx]   no questions: probe, write a minimal config, print "next: shepherd op"
  shepherd init [--lang xx]              first-time mode: language, probe table, then the operator sets
                                         things up with you (same as `shepherd op` with no config)
  shepherd init --answers FILE           (the operator runs it) write config + templates from the answers
  shepherd init --finish                 (the operator runs it) after the trial session went through

Login is judged only by whether a credentials file or an API-key variable *exists*; nothing is read.
"""
import copy
import datetime
import json
import os
import shutil
import subprocess
import sys
import unicodedata

from . import adapters, config, i18n

# (tool, label, credential files that exist after a login, variables that also count)
TOOLS = [
    ("claude", "Claude Code", ["~/.claude/.credentials.json"], ["ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"]),
    ("opencode", "OpenCode", ["~/.local/share/opencode/auth.json"], []),
    ("codex", "Codex", ["~/.codex/auth.json"], ["OPENAI_API_KEY"]),
    ("hermes", "Hermes Agent", [], []),
    ("gemini", "Gemini CLI", ["~/.gemini/oauth_creds.json"], ["GEMINI_API_KEY"]),
    ("qwen", "Qwen Code", ["~/.qwen/oauth_creds.json"], []),
    ("aider", "Aider", [], []),
    ("cursor-agent", "Cursor CLI", [], ["CURSOR_API_KEY"]),
]
INTERACTIVE = ("claude", "opencode", "hermes")      # tools shepherd can start in a tmux window today
OPERATORS = ("claude", "opencode")          # of these, the ones that can be the operator
DEFAULT_MODELS = {"claude": {"operator": {"model": "opus", "effort": "medium"},
                             "worker": {"model": "sonnet", "effort": "medium"}},
                  "opencode": {"operator": {}, "worker": {}}}
STAGES = ("chat", "trial", "done")
# The steps in short, put into the setup launch prompt so they work even when the operator skill is not
# installed (a pip install does not carry skills/). Full text: the skill's section "First-time setup".
SETUP_STEPS = """Steps (full text: section "First-time setup" of the operator skill):
1. Ask one question at a time, each with a sentence of background and a default ("default" is an answer):
   purpose; project directory; log folder; leads (how many, the name of each and what it owns; zero is fine);
   worker roles with tool and model each (only tools marked supported start in tmux; headless-only ones fit
   `shepherd run`); the operator's own tool and model; at most how many sessions live at once.
2. Write {answers} as {{"lang", "purpose", "project_dir", "log_dir", "leads": [{{"name", "owns"}}],
   "roles": {{"<role>": {{"tool", "model", "effort"}}}}, "operator": {{"tool", "model", "effort"}}, "max_live"}},
   run `shepherd init --answers {answers}`, read its doctor lines to the user, fix what is missing.
3. Trial, saying what each step is for: the `shepherd start ...` line it printed; `shepherd send <trial> --text ...`;
   `shepherd inbox --once` until its done line shows; `shepherd status`; `shepherd close <trial>`.
4. `shepherd init --finish`; tell the user the rhythm: `shepherd op` each morning, `shepherd attach` to watch,
   "end of day" to you. Never read credential files or keys.
"""


def _bin(cfg, tool):
    if tool in adapters.BUILTIN or tool in cfg.get("adapters", {}):
        try:
            return adapters.get(cfg, tool).bin
        except SystemExit:
            pass
    return os.environ.get("SHEPHERD_BIN_" + tool.upper().replace("-", "_"), tool)


def _env(cfg):
    env = dict(os.environ)
    for pat in cfg.get("env_unset", []):
        for k in list(env):
            if k == pat or (pat.endswith("*") and k.startswith(pat[:-1])):
                env.pop(k, None)
    return env


def probe(cfg):
    """-> {"tmux": path or None, "tools": [{tool, label, path, runs, version, login, adapter}]}"""
    tb = os.environ.get("SHEPHERD_TMUX", cfg["tmux"]["bin"])
    out = {"tmux": shutil.which(tb), "tools": []}
    for tool, label, files, keys in TOOLS:
        path = shutil.which(_bin(cfg, tool))
        runs, version = None, ""
        if path:
            try:
                r = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15,
                                   stdin=subprocess.DEVNULL, env=_env(cfg))
                runs = r.returncode == 0
                version = (r.stdout.strip() or r.stderr.strip()).splitlines()[0][:40] if (r.stdout or r.stderr).strip() else ""
            except (OSError, subprocess.SubprocessError):
                runs = False
        if any(os.environ.get(k) for k in keys) or any(os.path.exists(os.path.expanduser(f)) for f in files):
            login = "yes"
        elif files and not (tool == "claude" and sys.platform == "darwin"):
            login = "no"                     # macOS Claude Code keeps its login in the keychain
        else:
            login = "unknown"
        adapter = "yes" if tool in INTERACTIVE else "headless" if tool in adapters.BUILTIN else "no"
        out["tools"].append({"tool": tool, "label": label, "path": path, "runs": runs, "version": version,
                             "login": login, "adapter": adapter})
    return out


def usable(pr):
    """Tools that can be the operator, installed and running, best first."""
    return [t["tool"] for t in pr["tools"] if t["tool"] in OPERATORS and t["path"] and t["runs"]]


def _width(s):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def table(pr, lang):
    P = i18n.pack(lang)
    yn = {True: P["yes"], False: P["no"], None: "-", "yes": P["yes"], "no": P["no"], "unknown": P["unknown"]}
    ad = {"yes": P["adapter_yes"], "headless": P["adapter_headless"], "no": P["adapter_no"]}
    rows = [P["cols"]]
    rows.append(("tmux", yn[bool(pr["tmux"])], "-", "-", "-"))
    for t in pr["tools"]:
        rows.append(("%s (%s)" % (t["label"], t["tool"]), yn[bool(t["path"])],
                     (yn[t["runs"]] + (" " + t["version"] if t["version"] else "")) if t["path"] else "-",
                     yn[t["login"]] if t["path"] else "-", ad[t["adapter"]]))
    w = [max(_width(r[i]) for r in rows) for i in range(len(rows[0]))]
    lines = ["== " + P["probe_title"]]
    for n, r in enumerate(rows):
        lines.append("  " + "  ".join(c + " " * (w[i] - _width(c)) for i, c in enumerate(r)).rstrip())
        if n == 0:
            lines.append("  " + "  ".join("-" * x for x in w))
    return "\n".join(lines)


def hints(pr, lang):
    from .cli import INSTALL_TMUX
    P = i18n.pack(lang)
    out = []
    if not pr["tmux"]:
        out += [P["tmux_missing"]] + ["    " + l for l in INSTALL_TMUX]
    if not usable(pr):
        out.append(P["no_cli"])
    if any(t["path"] and t["login"] == "unknown" for t in pr["tools"]):
        out.append(P["login_hint"])
    return out


# ---------------------------------------------------------------- writing
def target_path(explicit=None):
    return os.path.abspath(os.path.expanduser(explicit or os.environ.get("SHEPHERD_CONFIG")
                                              or "~/.config/shepherd/config.json"))


def _role(tool, kind, given=None):
    """model and effort are always written: the config merges into the built-in roles, and an
    unset key would keep a built-in model meant for another tool."""
    r = {"tool": tool, "model": "", "effort": ""}
    r.update(DEFAULT_MODELS.get(tool, {}).get(kind, {}))
    r.update({k: v for k, v in (given or {}).items() if v not in (None, "")})
    return r


def build(lang, pr, where, answers=None, stage="done"):
    """-> the config dict to write. Roles not named are removed from the built-in defaults (null)."""
    P = i18n.pack(lang)
    cfg = copy.deepcopy(P["config"])
    cfg["lang"] = lang
    tool = (usable(pr) or ["claude"])[0]
    roles = {k: None for k in config.DEFAULTS["roles"]}
    answers = answers or {}
    op = answers.get("operator") or {}
    roles["operator"] = _role(op.get("tool") or tool, "operator", op)
    given = answers.get("roles") or {"worker": {}}
    for name, r in given.items():
        roles[name] = _role((r or {}).get("tool") or tool, "worker", r)
    cfg["roles"] = roles
    o = cfg.setdefault("operator", {})
    o["prompt_template"] = os.path.join(where, "launch-operator.md")
    o["handover_checklist"] = os.path.join(where, "handover-checklist.md")
    if answers.get("project_dir"):
        o["cwd"] = answers["project_dir"]
    if answers.get("log_dir"):
        o["log"] = os.path.join(answers["log_dir"], "{name}.md")
    if answers.get("handover_dir") or answers.get("log_dir"):
        o["handover_dir"] = answers.get("handover_dir") or os.path.join(answers["log_dir"], "handover")
    if answers.get("leads"):
        cfg["leads"] = answers["leads"]
    if answers.get("max_live"):
        cfg["limits"] = {"max_live": int(answers["max_live"])}
    if answers.get("naming_pattern"):
        cfg["naming"] = {"pattern": answers["naming_pattern"]}
    cfg["setup"] = {"stage": stage, "lang": lang}
    if answers.get("purpose"):
        cfg["setup"]["purpose"] = answers["purpose"]
    return cfg


def check_answers(answers, cfg):
    bad = []
    known = set(adapters.BUILTIN) | set(cfg.get("adapters", {}))
    for name, r in list((answers.get("roles") or {}).items()) + [("operator", answers.get("operator") or {})]:
        t = (r or {}).get("tool")
        if t and t not in known:
            bad.append("role %s: unknown tool %r (known: %s)" % (name, t, ", ".join(sorted(known))))
    if (answers.get("operator") or {}).get("tool") not in (None, "") + OPERATORS:
        bad.append("the operator needs one of these tools: %s" % ", ".join(OPERATORS))
    for k in ("leads",):
        if k in answers and not isinstance(answers[k], list):
            bad.append("%s must be a list of {\"name\": ..., \"owns\": ...}" % k)
    if answers.get("max_live") not in (None, "") and not str(answers["max_live"]).isdigit():
        bad.append("max_live must be a whole number")
    if answers.get("lang") not in (None,) + i18n.LANGS:
        bad.append("lang must be one of: " + ", ".join(i18n.LANGS))
    return bad


def write(path, cfg, lang, answers=None):
    """Write the config (backing up one that exists) and the templates next to it. -> written paths."""
    P = i18n.pack(lang)
    where = os.path.dirname(path)
    os.makedirs(where, exist_ok=True)
    done = []
    if os.path.isfile(path):
        bak = "%s.bak-%s" % (path, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(path, bak)
        done.append(bak)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)
    done.append(path)
    files = {"launch-operator.md": P["launch_operator"], "handover-checklist.md": P["handover"],
             "launch-worker.md": P["launch_worker"], "trial-card.md": P["trial_card"]}
    for fn, text in files.items():
        p = os.path.join(where, fn)
        if fn in ("launch-operator.md", "handover-checklist.md", "launch-worker.md") and os.path.isfile(p) \
                and answers is not None:
            continue                         # the user may have edited them during setup
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        done.append(p)
    return done


def trial_prompt(cfg, path, lang):
    """Fill a launch prompt for the trial worker: name, card, log. -> (name, prompt path)."""
    P = i18n.pack(lang)
    where = os.path.dirname(path)
    name = "trial-" + datetime.datetime.now().strftime("%m%d")
    logdir = os.path.dirname(os.path.expanduser(cfg["operator"].get("log") or "")) or os.path.join(where, "logs")
    if "{" in logdir:
        logdir = os.path.join(where, "logs")
    log = os.path.join(logdir, name + ".md")
    text = (P["launch_worker"].replace("<name>", name).replace("<名字>", name).replace("<Name>", name)
            .replace("<path to the card>", os.path.join(where, "trial-card.md"))
            .replace("<卡的路径>", os.path.join(where, "trial-card.md"))
            .replace("<Pfad zur Karte>", os.path.join(where, "trial-card.md")))
    for ph in ("<absolute path to this session's log>.md", "<这个会话日志的绝对路径>.md",
               "<absoluter Pfad zum Log dieser Sitzung>.md"):
        text = text.replace(ph, log)
    p = os.path.join(where, "trial-prompt.md")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)
    return name, p


def pick_lang(a):
    lang = (getattr(a, "lang", None) or "").strip().lower()
    if lang:
        return lang if lang in i18n.LANGS else None
    try:
        got = input(i18n.ASK_LANG).strip().lower()
    except EOFError:
        got = ""
    if not sys.stdin.isatty():
        print()
    got = {"": "en", "english": "en", "中文": "zh", "cn": "zh", "deutsch": "de", "german": "de"}.get(got, got)
    return got if got in i18n.LANGS else "en"


def setup_stage(cfg):
    st = (cfg.get("setup") or {}).get("stage")
    return st if st in ("chat", "trial") else None


def setup_prompt(cfg, f):
    lang = cfg.get("lang") or (cfg.get("setup") or {}).get("lang") or "en"
    path = cfg.get("_path") or target_path()
    g = dict(f, stage=setup_stage(cfg) or "chat", probe=table(probe(cfg), lang), config=path,
             answers=os.path.join(os.path.dirname(path), "setup-answers.json"))
    return i18n.pack(lang)["setup_prompt"].format(**g) + SETUP_STEPS.format(**g)


# ---------------------------------------------------------------- commands
def first_time(cfg, a, explicit=None):
    """No config yet: language, probe, draft config (stage chat), then the operator chats with the user."""
    from . import cli
    explicit = explicit or getattr(a, "config", None)
    lang = pick_lang(a)
    if not lang:
        cli.err("unknown language %r (one of: %s)" % (a.lang, ", ".join(i18n.LANGS)), "nothing written.")
        return 2
    P = i18n.pack(lang)
    pr = probe(cfg)
    print(table(pr, lang))
    for h in hints(pr, lang):
        print(h)
    if not usable(pr):
        return 2
    path = target_path(explicit)
    if getattr(a, "print", False):
        print(P["starting_setup"].format(tool=usable(pr)[0]))
        print("(--print: nothing written; the config would go to %s)" % path)
        return 0
    conf = build(lang, pr, os.path.dirname(path), stage="chat")
    for p in write(path, conf, lang):
        print(P["wrote"].format(path=p))
    print(P["starting_setup"].format(tool=usable(pr)[0]))
    cfg2 = config.load(path)
    return cli.cmd_op(cfg2, a)


def cmd_init(cfg, a):
    from . import cli
    explicit = getattr(a, "config", None)
    path = target_path(explicit)
    if a.finish:
        return finish(cfg, a, path)
    if a.answers:
        return from_answers(cfg, a, path)
    exists = os.path.isfile(path)
    if exists and not a.force and not (cfg.get("_path") == path and setup_stage(cfg)):
        lang = cfg.get("lang") or "en"
        cli.err(i18n.pack(lang)["exists"].format(path=path))
        return 2
    if not a.defaults:
        return first_time(cfg, a, explicit)
    lang = (a.lang or "en").lower()
    if lang not in i18n.LANGS:
        cli.err("unknown language %r (one of: %s)" % (a.lang, ", ".join(i18n.LANGS)), "nothing written.")
        return 2
    P = i18n.pack(lang)
    pr = probe(cfg)
    print(table(pr, lang))
    for h in hints(pr, lang):
        print(h)
    conf = build(lang, pr, os.path.dirname(path), stage="done")
    for p in write(path, conf, lang):
        print(P["wrote"].format(path=p))
    show = lambda r: " ".join(x for x in (r["tool"], r.get("model"), r.get("effort")) if x)
    print(P["defaults_done"].format(op=show(conf["roles"]["operator"]), worker=show(conf["roles"]["worker"])))
    print(P["next_op"])
    return 0


def from_answers(cfg, a, path):
    from . import cli
    try:
        with open(os.path.expanduser(a.answers), encoding="utf-8") as fh:
            answers = json.load(fh)
    except (OSError, ValueError) as e:
        cli.err("answers file: %s" % e, "nothing written.")
        return 2
    if not isinstance(answers, dict):
        cli.err("answers file: a JSON object is expected", "nothing written.")
        return 2
    bad = check_answers(answers, cfg)
    if bad:
        cli.err(*(bad + ["nothing written."]))
        return 2
    if os.path.isfile(path) and not a.force and not (cfg.get("_path") == path and setup_stage(cfg)):
        cli.err(i18n.pack(cfg.get("lang") or "en")["exists"].format(path=path))
        return 2
    lang = answers.get("lang") or a.lang or cfg.get("lang") or "en"
    P = i18n.pack(lang)
    pr = probe(cfg)
    conf = build(lang, pr, os.path.dirname(path), answers=answers, stage="trial")
    for p in write(path, conf, lang, answers=answers):
        print(P["wrote"].format(path=p))
    for d in (answers.get("log_dir"), conf["operator"].get("handover_dir")):
        if d and "{" not in d:
            os.makedirs(os.path.expanduser(d), exist_ok=True)
    cfg2 = config.load(path)
    name, tp = trial_prompt(cfg2, path, lang)
    print(P["wrote"].format(path=tp))
    print()
    code = cli.cmd_doctor(cfg2, a)
    worker = next((k for k, r in cfg2["roles"].items() if k != cfg2["operator"]["role"]), None)
    print("\ntrial: shepherd start --role %s --name %s --prompt %s --cwd %s"
          % (worker, name, tp, os.path.expanduser(cfg2["operator"].get("cwd") or "~")))
    return code


def finish(cfg, a, path):
    from . import cli, registry
    if not os.path.isfile(path):
        cli.err("no config at %s" % path)
        return 2
    with open(path, encoding="utf-8") as fh:
        conf = json.load(fh)
    lang = conf.get("lang") or "en"
    rows = registry.load(cfg)
    ok = [r for r in rows if r["name"].startswith("trial-") and r["state"] in ("done", "closed")
          and r["role"] != cfg["operator"]["role"]]
    if not ok and not a.force:
        cli.err("no trial session went through yet (a registry row trial-<mmdd> in state done or closed): "
                "start → send → done → close it first, or --force")
        return 3
    conf.setdefault("setup", {})["stage"] = "done"
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(conf, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)
    print(i18n.pack(lang)["finished"])
    return 0

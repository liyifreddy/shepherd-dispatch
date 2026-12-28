# 🐕‍🦺 shepherd-dispatch

<p align="center"><img src="https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-banner.jpg" width="100%" alt="Ein Deutscher Schäferhund mit Headset sitzt am Einsatzpult in einer Holzhütte am Wiesenrand; fünf kleine Roboter arbeiten verteilt auf den Hügeln, jeder mit einem Funkgerät"></p>

[English](README.md) · [中文](README.zh-CN.md) · Deutsch

[![test](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml/badge.svg)](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml) [![PyPI](https://img.shields.io/pypi/v/shepherd-dispatch)](https://pypi.org/project/shepherd-dispatch/)

**Ein Operator-Agent führt deine vielen KI-Coding-Sessions in Terminals; du sprichst nur mit dem Operator.**

Es arbeitet auf zwei Ebenen:

- **Die Kommandozeile** (`shepherd`) führt Buch und trägt aus: Sie startet Sessions nach Rolle in tmux
  und erfasst jede, stellt Nachrichten zu und prüft, ob sie angekommen sind, sammelt Statuszeilen und
  Anfragen aller Sessions in einem Posteingang und holt Sessions nach einem Neustart zurück. Sie
  entscheidet nichts.
- **Der Operator** ist ein Code-Agent – Claude Code, OpenCode oder Codex – mit dem Skill von shepherd
  ([`skills/operator/`](skills/)). Er liest die Logs und den Posteingang, fasst zusammen, wägt ab und
  schlägt die nächsten Schritte vor. Du sprichst nur mit dem Operator; entscheiden tust du.

Python ≥ 3.9, nur die Standardbibliothek. Claude Code, OpenCode und
[Hermes Agent](#hermes-agent-auch-aus-wsl) werden für interaktive Sessions unterstützt, Codex für Läufe ohne Oberfläche (headless); weitere Werkzeuge lassen sich anbinden.

## Warum

![Links ohne Disponenten: ein Mensch rennt zwischen den Robotern hin und her, Zettel fliegen davon, ein Roboter schläft, zwei ziehen an derselben Karte. Rechts mit: der Mensch sitzt auf einer Bank und sagt einen Satz ins Funkgerät, der Schäferhund gibt ihn weiter, jeder Roboter arbeitet an seinem Platz](https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-before-after.jpg)

Ab mehr als ein paar Sessions rennst du zwischen Fenstern hin und her: Prompts einfügen, nachsehen, wer
fertig ist, wer hängt, wer dich vor einer Stunde etwas gefragt hat, und nach einem Neustart jede Session
wiederfinden. Mit shepherd sagst du dem Operator einen Satz; er gibt ihn weiter, führt Buch und sagt dir,
was zurückgekommen ist.

## Was es kann

![Sechs Bilder: ein Operator führt die Truppe; nach Rolle starten, automatisch erfasst; Nachrichten über alle Werkzeuge, Zustellung geprüft; hört immer mit, weckt den Operator; wer arbeitet, wer hängt, wer übergibt; nach dem Neustart ein Befehl](https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-features.de.jpg)

<!-- features:start (generated from docs/img/captions.json) -->

- **Ein Operator führt die Truppe** – Der Operator ist ein Code-Agent (Claude Code, OpenCode oder Codex) mit dem Skill von shepherd; er liest die Logs, fasst zusammen, wägt ab und macht Vorschläge. Du sprichst nur mit ihm.
- **Nach Rolle starten, automatisch erfasst** – `shepherd start --role` wählt Werkzeug, Modell und Effort aus der Konfiguration; vorher prüft es Name, Start-Prompt und Log-Pfad, danach hält es die Session-ID des Werkzeugs und das Modell fest, das wirklich geantwortet hat.
- **Nachrichten über alle Werkzeuge, Zustellung geprüft** – `send` fügt eine Nachricht in das tmux-Fenster der Session ein und prüft im Transkript dieser Session, ob sie angekommen ist; `relay` reicht Nachrichten von einer Session zur anderen weiter, auch zwischen Claude-Code- und OpenCode-Sessions.
- **Hört immer mit, weckt den Operator** – `inbox` liest im Hintergrund die Logs aller laufenden Sessions und sammelt Statuszeilen und Anfragen in einem Posteingang; eine Statuszeile „fertig“ oder „hängt“ oder eine markierte Zeile (`shepherd notify`) weckt den Operator (`inbox --wake`).
- **Wer arbeitet, wer hängt, wer übergibt** – `ls`, `status`, `inbox unread`, `usage`: wer läuft, wer hängt, wer auf dein OK wartet, wessen Kontext fast voll ist (Übergabe-Empfehlung bei etwa 80 % / 90 %).
- **Nach dem Neustart: ein Befehl** – Nach einem Neustart öffnet `shepherd up` die laufenden Sessions über ihre Session-IDs wieder, ein paar auf einmal; `eod --handover` geht die Übergabe-Checkliste durch und füllt den Start-Prompt des nächsten Operators.

<!-- features:end -->

Außerdem, nicht im Bild:

- **Erster Start gemeinsam mit dir**: Das erste `shepherd op` fragt nach deiner Sprache, listet die
  gefundenen Agent-Werkzeuge auf und richtet Rollen, Ordner und eine Probe-Session gemeinsam mit dir ein.
- **Auf dem Handy**: Mit `operator.remote_control` startet der Operator (auch beim Fortsetzen) mit
  eingeschalteter Remote Control von Claude Code; so kannst du ihn in der Claude-App verfolgen und ihm
  antworten. `"start": {"remote_control": true}` macht dasselbe für die Worker-Sessions, die `start`,
  `resume` und `up` öffnen (Standard: aus; das eigene `remote_control` einer Rolle geht vor): Eine
  Rückfrage, die auf einen Klick wartet, lässt sich dann am Handy beantworten. Jede dieser Sessions
  erscheint unter ihrem Namen in der Liste der App. Eine schon offene Session bekommt es beim nächsten
  Fortsetzen oder mit `/remote-control` in ihrem Fenster. Claude Code fragt einmal, ob Remote Control
  eingeschaltet werden soll: beantworte das zuerst in einer Session.
- **Drei Ebenen**: dein Lead-Chat pro Aufgabe → der Operator → ausführende Sessions (Worker). Vorlagen
  für Aufgabenkarten, Start-Prompts, Worker-Regeln und Übergaben liegen in [`templates/`](templates/),
  das Lead-Playbook in [`playbook/lead.md`](playbook/lead.md).
- **Vor dem Start geprüft**: Name, Start-Prompt und Log-Pfad werden geprüft, bevor eine Session startet.
- **Echte Uhrzeit**: `shepherd stamp` schreibt Statuszeilen mit der echten Uhrzeit, nicht mit einer
  geschätzten.

## Welches Modell

Der Operator liest vor allem, fasst zusammen und gibt Nachrichten weiter; ein günstiges Modell reicht
also. Unser eigener Operator lief mit OpenCode und Opus, mit OpenCode und DeepSeek sowie mit Codex; seit
Mitte November 2026 läuft er mit Sonnet bei Effort medium, und das reicht. Heb dir die teuren Modelle für
die Sessions mit der schweren Arbeit auf; `roles` in der Konfiguration legt fest, welches Werkzeug,
welches Modell und welchen Effort jede Rolle nutzt.

## Abgrenzung

| | shepherd-dispatch | [wombat-gate](https://github.com/liyifreddy/wombat-gate) | [dingo-pack](https://github.com/liyifreddy/dingo-pack) | [boobook-watch](https://github.com/liyifreddy/boobook-watch) |
|---|---|---|---|---|
| kümmert sich um | Sessions: Start, Nachrichten, Status, Schließen, Fortsetzen | Commits: nur benannte Pfade, eine Queue, Worktrees pro Aufgabe | die lokale Maschine: Speicher und CPU-Slots für schwere Jobs, Speicherschutz pro Session | entfernte GPU-Maschinen: Watchdogs, Jobketten, Abschaltmarker |
| macht nicht | committen, Speicher zuteilen, GPUs überwachen | Agenten starten | entscheiden, was läuft | Sessions verwalten |

Sie greifen über die Konfiguration ineinander: Trag `dingo-pack session ... --` in shepherds
`launcher_prefix` ein und lass die Sessions über wombat-gate committen.

## Schnellstart

1. **Installieren**: `pip install shepherd-dispatch` (Python ≥ 3.9, keine Abhängigkeiten), dann den
   Operator-Skill für Claude Code: `shepherd skill install` (kopiert ihn nach
   `~/.claude/skills/shepherd-operator`; `--force` ersetzt einen geänderten und legt den alten in `~/.claude/skill-backups/` ab; OpenCode / Codex: [`skills/README.md`](skills/README.md),
   `shepherd skill path` zeigt, wo er liegt). Aus einem Checkout dieses Repos stattdessen `pip install .`.
2. **`shepherd op`**. Beim ersten Mal (noch keine Konfiguration) fragt es nach deiner Sprache (English,
   中文, Deutsch), listet die Agent-Werkzeuge auf diesem Rechner auf (installiert, startet, angemeldet,
   was shepherd damit kann) und startet den **Operator** – einen Code-Agenten –, der alles mit dir
   einrichtet: wofür es gedacht ist, wo Projekte und Logs liegen, wie viele Leads es gibt und wofür jeder
   zuständig ist, welche Rolle welches Werkzeug und Modell nutzt, wie viele Sessions gleichzeitig laufen.
   Er schreibt die Konfiguration, eine Vorlage für den Start-Prompt und eine Übergabe-Checkliste in deiner
   Sprache, führt `shepherd doctor` aus und geht eine Probe-Session mit dir durch: starten → Nachricht →
   zugestellt → geschlossen. Keine Fragen gewünscht: `shepherd init --defaults [--lang en|zh|de]` schreibt
   eine minimale Konfiguration (ein Operator, eine Worker-Rolle, mit dem ersten gefundenen
   Agent-Werkzeug). Eine Konfiguration mit `"language": "zh"` (en|zh|de) übernimmt die Statuswörter,
   Banner und Prompt-Zeilen dieser Sprache als Vorgabe; trag nur die Schlüssel ein, die abweichen sollen.
3. **Benutzen**: Sag dem Operator, was gestartet werden soll; `shepherd attach` zeigt die Sessions; sag
   „Feierabend“, dann übergibt er; am nächsten Tag wieder `shepherd op`.

Ein komplettes Setup für eine Person mit mehreren Arbeitsbereichen (Forschung / Schreiben / Betrieb):
[`examples/multi-line-desk/`](examples/multi-line-desk/). Willst du es so nutzen, pass es von dort aus an.

## Von Hand (ohne Operator)

```bash
pip install shepherd-dispatch      # or, from a checkout of this repo: pip install .
mkdir -p ~/.config/shepherd && cat > ~/.config/shepherd/config.json <<'JSON'
{"roles": {"lead":   {"tool": "claude",   "model": "opus",   "effort": "medium"},
           "worker": {"tool": "claude",   "model": "sonnet", "effort": "medium"},
           "bulk":   {"tool": "opencode", "model": "opencode-go/deepseek-v4.1-flash"}}}
JSON

cat > fix-parser.md <<'EOF2'
You are fix-parser. Make src/parser.py accept empty files; add a test.
Log: ~/notes/fix-parser.md - write each step there and end it with one line like
[status 14:05] done · what you did
EOF2

shepherd start --role worker --name fix-parser --prompt fix-parser.md --cwd ~/src/app
shepherd ls                       # the registry: role, tool, model seen, window, native id, state
shepherd send fix-parser --text "Keep the public API unchanged."
shepherd status -v                # read every session's last status line
shepherd inbox --once             # new status lines and requests from all live logs
shepherd close fix-parser
# after a reboot:
shepherd resume --all-live --nudge
shepherd eod                      # end of day: live sessions, stray windows, loose wait loops, open work
shepherd eod --handover [-n]      # operator hand-over: walk the checklist, fill the next launch prompt, mark handed over
```

Exit-Codes: `0` ok · `1` Werkzeugfehler / Zeitüberschreitung · `2` ungültige Eingabe, nichts gestartet ·
`3` gestartet, aber nicht bestätigt, oder hängt, oder nicht alle fortgesetzt.

## Hermes Agent, auch aus WSL

Eine Rolle mit `{"tool": "hermes"}` nutzt [Hermes Agent](https://github.com/NousResearch/hermes-agent). Ist Hermes
unter Windows installiert und shepherd läuft in WSL, ist nichts weiter nötig: Gibt es in WSL kein `hermes`,
startet shepherd `hermes.exe` (WSL findet es über den `PATH` von Windows; sonst
`"adapters": {"hermes": {"bin": "/mnt/c/.../hermes.exe"}}` setzen). Anmeldung und Modellwahl einmal in Hermes selbst
erledigen; ohne `"model"` in der Rolle gilt dessen Vorgabe.

Zwei Arten zu starten:

| | `shepherd start` (interaktiv, der Normalfall) | `shepherd run` (einmalig, `hermes -z`) |
|---|---|---|
| Im Hermes-Client | unter dem shepherd-Namen der Session aufgeführt; du kannst mitlesen und dort weitermachen | nicht aufgeführt (`hermes sessions list --all` zeigt sie) |
| `send`, `resume` | ja | kein Fenster; sie antwortet und endet |
| Freigaben | Einstellung von Hermes, Vorgabe `approvals.mode: smart`: Befehle, die es für wenig riskant hält, laufen ohne Rückfrage, bei anderen fragt es im Fenster und im Client | jeder Befehl wird ohne Rückfrage freigegeben |

In beiden Fällen läuft vieles oder alles ohne Rückfrage, und es gibt keine Sandbox: gut zum Nachschlagen,
nicht für Arbeit, die Dateien ändert oder löscht. shepherd setzt nie `--yolo`.

Was anders ist als bei den übrigen Werkzeugen:

- **Name.** Hermes betitelt eine Session selbst, egal was in der ersten Zeile steht. shepherd setzt den Titel mit
  `hermes sessions rename`, sobald es die Session gefunden hat; einen so gesetzten Titel ersetzt Hermes nicht.
  Titel sind eindeutig: Trägt eine ältere Session den Namen, heißt die neue `Name (Anfang ihrer ID)`.
- **Eine beschäftigte Session.** Während Hermes eine Runde ausführt, drücken `send` und `relay` Tab statt Enter: Die
  Nachricht wartet in der Warteschlange von Hermes und wird nach der Runde gelesen. `send` meldet `queued`, nicht noch
  einmal senden. Soll sie die laufende Runde ändern: `send --steer` (für alle: `"send": {"hermes_busy": "steer"}`) schickt
  sie mit Enter in die Runde; trifft sie genau an deren Ende ein, kann Hermes sie verwerfen.
  Während Hermes etwas fragt (Freigabe, Auswahl), lehnt `send` ab: Ein Enter wäre die Antwort.
- **`send` kann bis zu einer Minute brauchen.** Hermes zeichnet eine Nachricht manchmal erst auf, wenn die laufende
  Runde zu Ende ist, und `send` wartet darauf. Meldet es dann `not-delivered`, bitte erneut senden.
- **Namen der Sessions.** Mit einer Endung je Werkzeug (`naming.tool_suffix`) steht `hm` für Hermes, neben `cc`, `codex` und
  `oc-ds`; `examples/zh/config.json` enthält alle.
- **Hermes ändert seine eigenen Skills.** Seine Selbstverbesserung kann nach jeder Session, auch nach einer
  Testsession, Dateien in seinem eigenen Ordner `skills` ändern. shepherd überwacht das nicht und macht nichts
  rückgängig; schau dort ab und zu nach.
- **Zeichen.** Beim Einfügen in ein Windows-Programm gehen Symbole wie `→`, `·`, `“ ”` oder `✓` verloren (Buchstaben jeder
  Schrift und vollbreite Satzzeichen kommen an). Die gängigen schreibt `send` in ASCII; eine Nachricht mit anderen
  kommt in eine Datei, die Hermes lesen soll.
- **Pfade.** Hermes sieht Windows-Pfade; der Start-Prompt bekommt deshalb eine Zeile, die die WSL-Pfade erklärt
  (`adapters.hermes.prompt_note`; `""` = keine). Dateien innerhalb von WSL können seine Dateiwerkzeuge lesen, aber
  nicht schreiben; am einfachsten liegen Logs unter `/mnt/<Laufwerk>`.
- **Aufzeichnungen.** Alles wird über `hermes sessions` gelesen, etwa eine Sekunde pro Aufruf; Tokens und Fenster sind die
  Zahlen aus der Statuszeile von Hermes. Was es nicht liefert (eine sehr lange Session), ist „unbekannt“.

## Operator-Skill und shepherd up

shepherd braucht einen Code-Agenten, der es bedient: den **Operator** (Claude Code, OpenCode oder
Codex) mit dem Skill aus [`skills/operator/`](skills/). Er startet Sessions nach Rolle und Modell,
stellt jede Nachricht zu und prüft die Zustellung, leitet zwischen Werkzeugen weiter (Claude-Code-Sessions
können einander Nachrichten schicken, OpenCode- und Codex-Sessions nicht), beobachtet den Posteingang
sowie Kontextlänge und Fehler jedes Workers, nimmt nach einem Neustart alles wieder auf und schreibt
täglich eine Übergabeseite. Er schlägt vor; du entscheidest.

Du merkst dir zwei Befehle, alles andere erledigt der Operator:

```bash
shepherd op       # the operator in your own terminal (resumed, or the next one after a hand-over)
shepherd up       # (the operator runs it) today's tmux session, live sessions resumed
shepherd attach   # open the tmux session in use; no name to remember
```

Öffne für jede Aufgabe einen eigenen Chat als **Lead** ([`playbook/lead.md`](playbook/lead.md)); der
Operator plant für ihn. Die Agenten sprechen jede Sprache: Sag ihnen, welche du willst.

`shepherd doctor` prüft tmux, die Agent-CLIs, die deine Rollen nutzen, die Konfiguration, den
Statusordner und den Skill. Kein tmux: Debian/Ubuntu `sudo apt install tmux`, Fedora
`sudo dnf install tmux`, macOS `brew install tmux`, Windows über WSL. Operator-Einstellungen:
`roles.operator` und der Abschnitt `operator` der Konfiguration. Skill installieren:
[`skills/README.md`](skills/README.md).

## Befehle

| | |
|---|---|
| `op` / `up` / `attach` | der Operator in diesem Terminal (außerhalb von tmux) / die tmux-Session für heute, laufende Sessions werden fortgesetzt, nachdem die letzten Statuszeilen ihrer Logs gelesen wurden (Operator in Fenster 0 nur mit `operator.in_tmux`; `operator.remote_control` startet und setzt ihn mit eingeschalteter Remote Control von claude fort; wartet `op` auf die Übergabe des Vorgängers, sagt es jede Minute, auf wen, wie lange und was dessen letzter Schritt war) / sie öffnen. Jeder Befehl ersetzt einen Hintergrund-Posteingang, der noch mit älterem Code läuft |
| `doctor` | prüft tmux, Agent-CLIs, Konfiguration, Statusordner, Operator-Skill |
| `init` | Ersteinrichtung: `--defaults [--lang]` schreibt ohne Fragen eine minimale Konfiguration; ohne die Option richtet der Operator alles mit dir ein (das tut auch `op`, wenn es keine Konfiguration gibt) |
| `name` | der nächste Session-Name aus `naming.make` (Buchstaben laufen pro Arbeitsbereich weiter; `--reserve` hält ihn fest) |
| `start` | startet eine Session in einem tmux-Fenster; prüft vorher Name, Prompt und Log-Pfad; findet danach ihre native ID und das Modell, das geantwortet hat; `--name auto` bildet den Namen, `{name}` im Prompt und `prompt.footer` werden eingesetzt; der Standard-`prompt.footer_text` bittet die Session, was sie berichtet, gleich ins Log zu schreiben |
| `run` | dasselbe ohne Oberfläche (headless); fragt einmal nach, wenn das Log keine Statuszeile hat |
| `send` | fügt eine Nachricht in das Fenster einer Session ein und prüft, ob sie in deren Transkript angekommen ist; länger als `send.max_bytes`: wird als Datei abgelegt, eingefügt wird nur „please read <file>“; `-n` zeigt Text, Fenster und ID, fügt nichts ein |
| `stamp` / `notify` | eine Statuszeile mit der echten Uhrzeit (`status.stamp`) / eine Session meldet sich beim Operator: eine markierte Zeile im Posteingang |
| `usage` | belegter Kontext je laufender Session (aus ihrem Transkript), gemessen am Fenster, mit dem das Werkzeug selbst arbeitet (Claude Code: sein Auto-Compact-Fenster; Codex, OpenCode, Hermes: ihre eigene Zahl; fehlt sie oder nutzt die Session schon mehr: `usage.context_window`, z. B. `{"claude-opus-*": 400000}`), Zahl der Hängt- und Zurückgewiesen-Zeilen, Übergabe-Empfehlung bei ~80 % / ~90 % |
| `inbox` | liest die Logs der registrierten laufenden Sessions; neue Statuszeilen und Anfragen landen in einer Posteingangsdatei. Läuft er nicht, startet ihn der nächste shepherd-Befehl im Hintergrund; `--wake` wartet dann nur auf eine markierte Zeile |
| `status` / `check` | Statuszeilen ins Register lesen / ein Log prüfen |
| `ls` | das Register ausgeben (`--md`, `--tsv`, `--all`, `--long`), auch geschlossene Sessions, deren Turn noch läuft (`closed · STILL RUNNING`); vorne eine Zeile mit den Sessions, die nach der letzten Änderung ihres Logs noch geantwortet haben (aus ihren Transkripten), damit das ins Log kommt, bevor es weitergeleitet, committet, übergeben oder geschlossen wird; nach der Tabelle je eine Zeile für Sessions, die zuletzt in ein anderes als das eingetragene Log gestempelt haben, mit dem Befehl `relog <name> <log>` zum Umtragen |
| `close` / `eod` | den laufenden Turn einer Session anhalten, ihr Fenster schließen, sie als geschlossen eintragen (verweigert, solange sie nach der letzten Log-Änderung noch geantwortet hat; `--force`). Das Fenster allein beendet nur Claude Code: OpenCode, Hermes und Codex (mit seinem Daemon) laufen im Hintergrund weiter, deshalb unterbricht `close` sie und prüft nach: `stopped: <id>`, oder `NOT STOPPED, the session still runs: <id>` und Exit 3. Ohne `--force` läuft ein Befehl, den eine OpenCode-Session im Hintergrund gelassen hat, weiter und wird genannt; `--keep-window` hält nichts an. Bei OpenCode verschwindet auch ihr Tab in der Tab-Leiste von OpenCode (die Session bleibt, die alte `tabs.json` kommt nach `tab-backups/` im Statusordner) / Liste zum Tagesende |
| `resume` | Sessions über ihre native ID im jeweils eigenen Verzeichnis wieder öffnen, ein paar auf einmal, ohne Editor-Variablen; Claude Codes Auswahl „Resume from summary“ wird zuerst beantwortet (`resume.summary_box.choose`, Standard: ganze Sitzung), erst dann gilt sie als fortgesetzt |

## Nachrichten: `send`, `inbox`, `relay`

`send` fügt eine Nachricht unter der Kopfzeile `[sender -> to · #id]` in das tmux-Fenster einer
registrierten Session ein und sucht dann `#id` im Transkript dieser Session (Claude-Code-jsonl,
OpenCode-Datenbank, Session-Export von Hermes). Zeigt das Fenster kein Eingabefeld (das Werkzeug
startet noch), wartet `send` 30 s darauf, bei Hermes 120 s (`send.box_wait_seconds`, `send.box_wait_by_tool`), lehnt
dann ab und fügt nichts ein; ist das Werkzeug beendet und eine Shell im Fenster, lehnt es sofort ab. Zwei
gleichzeitige Nachrichten an eine Session werden nacheinander zugestellt (die zweite wartet höchstens
`send.lock_wait_seconds`, 180). Steht die Nachricht danach noch im Eingabefeld: noch einmal Enter, nie öfter. Fehlt sie dann
immer noch: Exit-Code 3 mit „use another channel“. Jeder Versuch ist eine Zeile in
`<state_dir>/deliveries.tsv`.

`inbox` liest nur die Logs der Sessions, die das Register als laufend führt – eine Session mit einem
neuen Namensschema wird also nie übersehen – und hängt neue Statuszeilen und Anfrage-Stichwörter an
`<state_dir>/inbox.md` an. Eine laufende Session ohne Log wird ebenfalls aufgeführt.

`relay` (standardmäßig aus, `relay.enabled`): Eine Session schreibt `RELAY -> <name>`, den Text, dann
eine Leerzeile oder `END RELAY`; `inbox` stellt das per `send` zu, auch über Werkzeuggrenzen hinweg.
Schutzregeln: Empfänger registriert und laufend, jeder Block nur einmal, eine Größenobergrenze, eine
Ratenobergrenze pro Paar. Was nicht zugestellt wird, bleibt für einen Menschen im Posteingang. Details:
[docs/dispatch.md](docs/dispatch.md).

## So arbeitest du damit

Drei kurze Anleitungen, geschrieben aus dem Alltag mit vielen parallelen Sessions:

- [Sessions starten und benennen](docs/de/sessions.md) – Rollen, welches Modell für welche Rolle, der Aufbau des Prompts, Namen
- [Arbeit vergeben und Rückläufe einsammeln](docs/de/dispatch-and-inbox.md) – Karten, eine Liste offener Arbeit, send, Statuszeilen, Posteingang, Review
- [Schließen, Tagesende und Fortsetzen](docs/de/closing-and-resume.md)
- [Arbeitsweise](docs/de/operating-model.md) – du, ein Lead-Chat pro Aufgabe, ein Operator-Agent, Worker-Sessions; ein Tag; Ersteinrichtung; was wir von ähnlichen Werkzeugen übernommen haben. Lead-Playbook: [playbook/lead.md](playbook/lead.md); Vorlagen für Karte, Start-Prompt, Worker-Regeln und Übergabe: [templates/](templates/)

Auch auf [English](docs/en/) und [中文](docs/zh/).

## Konfiguration

Eine JSON-Datei, die erste gefundene von: `--config`, `$SHEPHERD_CONFIG`, `~/.config/shepherd/config.json`,
`./.shepherd/config.json` (aktueller Ordner). `shepherd up` gibt die verwendete Datei als
`$SHEPHERD_CONFIG` an den Operator weiter, sodass er aus jedem Ordner dieselbe liest; `shepherd doctor`
zeigt, welche Datei verwendet wird. Was nicht angegeben ist, behält seinen Standardwert
([`shepherd/config.py`](shepherd/config.py)): Rollen, Namensmuster, erste Prompt-Zeile und Log-Muster,
Statuswörter, tmux-Vorlagen, `launcher_prefix`, `env_unset`, Tempo beim Fortsetzen.
[`examples/zh/config.json`](examples/zh/config.json) ist ein vollständiger chinesischer Satz. Andere
Werkzeuge: `"adapters": {"mytool": {"class": "my_module:MyAdapter"}}`, als Unterklasse von
`shepherd.adapters.Adapter`.

Das Register ist `<state_dir>/sessions.tsv` (Standard `~/.local/state/shepherd/`), eine Zeile pro
Session, unter einer Dateisperre geschrieben: `name role tool model effort window native_id cwd prompt_path prompt_sha256
log_path state started ended note`. Zustände: `running · waiting · done · stuck · closed`, dazu shepherds
eigene `starting · unverified · failed`.

## Plattformen und Agenten

| Plattform | Claude Code | Codex | OpenCode |
|---|---|---|---|
| Linux | 🟡 nativer Ubuntu-24.04-Host mit tmux 3.4 (2026-12): `doctor`, `init --defaults`, alle 292 Tests inkl. Smoke-Test mit echtem tmux (start → send → inbox → resume, Ersatz-Agent) grün; Claude Code selbst dort nicht gelaufen; keine CI | 🟡 ebenso; nur headless | 🟡 ebenso |
| WSL2 | ✅ 2026-11: Sessions gestartet, native Session-ID geprüft, Nachrichten zugestellt | ❔ Headless-Adapter nur mit Attrappen getestet | ✅ 2026-11: Sessions gestartet, Nachrichten zugestellt; ❔ Zustellprüfung und `resume` konnten den Session-Speicher von OpenCode 2.0 damals nicht lesen (Fix in Arbeit) |
| macOS | 🟡 tmux verfügbar (`brew install tmux`), nur POSIX; nicht getestet | 🟡 ebenso | 🟡 ebenso |
| Natives Windows | ❌ benötigt tmux; nutze WSL2 | ❌ | ❌ |

Hermes Agent: ✅ WSL2, 2026-12, Hermes 1.1.1 unter Windows: gestartet, benannt, Nachrichten zugestellt (frei und beschäftigt), fortgesetzt, einmaliger Lauf · ❔ Hermes unter Linux / macOS.

✅ getestet (Nachweis) · 🟡 abgeleitet (Begründung) · ❌ nicht unterstützt · ❔ nicht getestet. „CI“ bedeutet einen von GitHub gehosteten Runner, kein echtes Gerät dieser Art.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Es wird kein Modell aufgerufen: claude, opencode, codex, hermes und tmux sind Attrappen in `tests/fakes/`.

## Verwandte Werkzeuge

Vier kleine Werkzeuge aus demselben Arbeitsablauf. Jedes funktioniert für sich allein.

- [wombat-gate](https://github.com/liyifreddy/wombat-gate): reiht Git-Commits von Agenten ein, die sich einen Arbeitsbaum teilen; jeder Commit ist auf benannte Pfade beschränkt.
- [dingo-pack](https://github.com/liyifreddy/dingo-pack): lässt schwere Jobs auf einer Maschine unter Speichergrenzen zu und meldet Prozesse, die im Kernel hängen.
- [boobook-watch](https://github.com/liyifreddy/boobook-watch): hält unbeaufsichtigte GPU-Jobketten auf gemieteten Maschinen am Laufen und sagt Bescheid, wenn eine stehen bleibt.
- [shepherd-dispatch](https://github.com/liyifreddy/shepherd-dispatch) (dieses Repo): führt mehrere CLI-Coding-Agenten in tmux von einem Operator-Agenten aus, mit Posteingang und Fortsetzen nach Neustarts.

## Lizenz

MIT

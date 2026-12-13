# 🐕‍🦺 shepherd-dispatch

<p align="center"><img src="https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-banner.jpg" width="100%" alt="Ein Deutscher Schäferhund mit Headset sitzt am Einsatzpult in einer Holzhütte am Wiesenrand; fünf kleine Roboter arbeiten verteilt auf den Hügeln, jeder mit einem Funkgerät"></p>

[English](README.md) · [中文](README.zh-CN.md) · Deutsch

[![test](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml/badge.svg)](https://github.com/liyifreddy/shepherd-dispatch/actions/workflows/test.yml) [![PyPI](https://img.shields.io/pypi/v/shepherd-dispatch)](https://pypi.org/project/shepherd-dispatch/)

> Entwurf – noch nicht gegengelesen.

**Ein Operator-Agent führt viele KI-Coding-Sitzungen in Terminals; man spricht nur mit dem Operator.**

Es gibt zwei Ebenen:

- **Die Kommandozeile** (`shepherd`) führt Buch und trägt aus: Sie startet Sitzungen nach Rolle in tmux
  und erfasst jede, stellt Nachrichten zu und prüft den Empfang, sammelt Statuszeilen und Anfragen aller
  Sitzungen in einem Posteingang und holt Sitzungen nach einem Neustart zurück. Sie entscheidet nichts.
- **Der Operator** ist ein Code-Agent – Claude Code, OpenCode oder Codex – mit dem Skill von shepherd
  ([`skills/operator/`](skills/)). Er liest Logs und Posteingang, fasst zusammen, wägt ab und macht
  Vorschläge. Man spricht nur mit ihm; entscheiden tut man selbst.

Python ≥ 3.9, nur Standardbibliothek. Interaktiv: Claude Code und OpenCode; ohne Oberfläche zusätzlich
Codex; weitere Werkzeuge als Plug-in.

## Warum

![Links ohne Disponenten: ein Mensch rennt zwischen den Robotern hin und her, Zettel fliegen davon, ein Roboter schläft, zwei ziehen an derselben Karte. Rechts mit: der Mensch sitzt auf einer Bank und sagt einen Satz ins Funkgerät, der Schäferhund gibt ihn weiter, jeder Roboter arbeitet an seinem Platz](https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-before-after.jpg)

Ab ein paar Sitzungen rennt man zwischen Fenstern hin und her: Prompts einfügen, nachsehen, wer fertig
ist, wer hängt, wer vor einer Stunde etwas gefragt hat, und nach einem Neustart jede Sitzung wiederfinden.
Mit shepherd sagt man dem Operator einen Satz; er gibt ihn weiter, führt Buch und meldet, was zurückkommt.

## Was es kann

![Sechs Bilder: ein Operator für alle; nach Rolle starten, automatisch erfasst; Nachrichten über alle Tools, Zustellung geprüft; hört immer mit, weckt den Operator; wer macht was, wer hängt, wer übergibt; nach dem Neustart ein Befehl, saubere Übergabe](https://raw.githubusercontent.com/liyifreddy/shepherd-dispatch/master/docs/img/shepherd-dispatch-features.de.jpg)

<!-- features:start (generated from docs/img/captions.json) -->

- **Ein Operator für alle** – Der Operator ist ein Code-Agent (Claude Code, OpenCode oder Codex) mit dem Skill von shepherd; er liest die Logs, fasst zusammen, wägt ab und macht Vorschläge. Man spricht nur mit ihm.
- **Nach Rolle starten, automatisch erfasst** – `shepherd start --role` wählt Tool, Modell und Effort aus der Konfiguration; vorher prüft es Name, Start-Prompt und Log-Pfad, danach hält es die Sitzungs-ID des Tools und das Modell fest, das wirklich geantwortet hat.
- **Nachrichten über alle Tools, Zustellung geprüft** – `send` fügt eine Nachricht in das tmux-Fenster der Sitzung ein und prüft im Transkript dieser Sitzung, ob sie angekommen ist; `relay` reicht Nachrichten von einer Sitzung zur anderen weiter, auch zwischen Claude-Code- und OpenCode-Sitzungen.
- **Hört immer mit, weckt den Operator** – `inbox` liest im Hintergrund die Logs aller laufenden Sitzungen und sammelt Statuszeilen und Anfragen in einem Posteingang; eine Zeile mit fertig, hängt oder Markierung (`shepherd notify`) weckt den Operator (`inbox --wake`).
- **Wer macht was, wer hängt, wer übergibt** – `ls`, `status`, `inbox unread`, `usage`: wer läuft, wer hängt, wer auf ein OK wartet, wessen Kontext fast voll ist (Hinweis zur Übergabe bei etwa 80 % / 90 %).
- **Nach dem Neustart ein Befehl, saubere Übergabe** – Nach einem Neustart öffnet `shepherd up` die laufenden Sitzungen über ihre Sitzungs-IDs wieder, ein paar auf einmal; `eod --handover` geht die Übergabe-Checkliste durch und füllt den Start-Prompt des nächsten Operators.

<!-- features:end -->

Außerdem, nicht im Bild:

- **Erster Start gemeinsam**: Das erste `shepherd op` fragt nach der Sprache, listet die gefundenen
  Agent-Werkzeuge und richtet Rollen, Ordner und eine Probesitzung gemeinsam mit einem ein.
- **Auch auf dem Handy**: Mit `operator.remote_control` startet (und setzt fort) der Operator mit der
  Remote Control von Claude Code; man kann ihn in der Claude-App verfolgen und ihm antworten.
- **Drei Ebenen**: ein eigener Lead-Chat pro Aufgabe → der Operator → ausführende Sitzungen. Vorlagen für
  Aufgabenkarten, Start-Prompts, Regeln und Übergaben liegen in [`templates/`](templates/), das
  Lead-Playbook in [`playbook/lead.md`](playbook/lead.md).
- **Vor dem Start geprüft**: Name, Start-Prompt und Log-Pfad werden vor dem Start einer Sitzung geprüft.
- **Echte Uhrzeit**: `shepherd stamp` schreibt Statuszeilen mit der echten Uhrzeit, nicht geschätzt.

## Welches Modell

Der Operator liest vor allem, fasst zusammen und gibt Nachrichten weiter; ein günstiges Modell reicht.
Unser eigener Operator lief nacheinander mit OpenCode und Opus, OpenCode und DeepSeek sowie Codex; seit
Mitte November 2026 läuft er mit Sonnet bei Effort medium, und das reicht. Die teuren Modelle bleiben für die
Sitzungen mit der schweren Arbeit; `roles` in der Konfiguration legt Werkzeug, Modell und Effort je Rolle fest.

## Abgrenzung

| | shepherd-dispatch | [wombat-gate](https://github.com/liyifreddy/wombat-gate) | [dingo-pack](https://github.com/liyifreddy/dingo-pack) | [boobook-watch](https://github.com/liyifreddy/boobook-watch) |
|---|---|---|---|---|
| kümmert sich um | Sitzungen: Start, Nachrichten, Status, Schließen, Fortsetzen | Commits: nur benannte Pfade, eine Warteschlange, Worktree pro Aufgabe | die lokale Maschine: Speicher- und CPU-Plätze für schwere Jobs, Speichergrenzen pro Sitzung | entfernte GPU-Maschinen: Watchdogs, Laufketten, Abschaltmarker |
| nicht | committen, Speicher verteilen, GPUs überwachen | Agenten starten | entscheiden, was läuft | Sitzungen verwalten |

Verbunden über die Konfiguration: `dingo-pack session … --` als `launcher_prefix`, Commits über wombat-gate.

## Schnellstart

1. **Installieren**: `pip install shepherd-dispatch` (Python ≥ 3.9, keine Abhängigkeiten), dazu den
   Operator-Skill für Claude Code: `shepherd skill install` (kopiert ihn nach `~/.claude/skills/shepherd-operator`;
   OpenCode / Codex: [`skills/README.md`](skills/README.md), `shepherd skill path` zeigt, wo er liegt). Aus
   einem Checkout dieses Repos: stattdessen `pip install .`.
2. **`shepherd op`**. Beim ersten Mal (noch keine Konfiguration) fragt es nach der Sprache (English, 中文,
   Deutsch), listet die Agent-Werkzeuge auf diesem Rechner (installiert, startet, angemeldet, was shepherd
   damit kann) und startet den **Operator** - einen Code-Agenten -, der alles mit Ihnen einrichtet: wofür,
   wo Projekte und Logs liegen, wie viele Leads und wofür jeder zuständig ist, welche Rolle welches
   Werkzeug und Modell nutzt, wie viele Sitzungen gleichzeitig. Er schreibt die Konfiguration, eine
   Start-Prompt-Vorlage und eine Übergabe-Checkliste in Ihrer Sprache, führt `shepherd doctor` aus und
   geht eine Probesitzung mit Ihnen durch: starten → Nachricht → geliefert → geschlossen. Ohne Fragen:
   `shepherd init --defaults [--lang en|zh|de]` schreibt eine minimale Konfiguration (ein Operator, eine
   Arbeitsrolle, mit dem ersten gefundenen Agent-Werkzeug). Mit `"language": "de"` (en|zh|de) in der Konfiguration
   gelten Statuswörter, Banner und Prompt-Zeilen dieser Sprache als Vorgabe; nur abweichende Schlüssel eintragen.
3. **Benutzen**: dem Operator sagen, was gestartet werden soll; `shepherd attach` zeigt die Sitzungen;
   „Feierabend“ sagen, dann übergibt er; am nächsten Tag wieder `shepherd op`.

Ein komplettes Setup für eine Person mit mehreren Arbeitsbereichen (Forschung / Schreiben / Betrieb):
[`examples/multi-line-desk/`](examples/multi-line-desk/). Wer es so nutzen will, passt es von dort aus an.

## Von Hand (ohne Operator)

```bash
pip install shepherd-dispatch      # oder aus einem Checkout dieses Repos: pip install .
shepherd start --role worker --name fix-parser --prompt fix-parser.md --cwd ~/src/app
shepherd ls
shepherd send fix-parser --text "Öffentliche API nicht ändern."
shepherd status -v
shepherd inbox --once
shepherd close fix-parser
shepherd resume --all-live --nudge     # nach einem Neustart
shepherd eod
shepherd eod --handover [-n]   # Operator-Übergabe: Checkliste, nächster Start-Prompt, als übergeben markieren
```

Konfiguration und Prompt-Beispiel siehe [englische README](README.md#by-hand-without-the-operator). Exit-Codes: `0` ok ·
`1` Werkzeugfehler / Zeitüberschreitung · `2` falsche Eingabe, nichts gestartet · `3` gestartet, aber
nicht bestätigt, festgefahren oder nicht alle fortgesetzt.

## Operator-Skill und shepherd up

shepherd braucht einen Code-Agenten, der es bedient: den **Operator** (Claude Code, OpenCode oder
Codex) mit dem Skill aus [`skills/operator/`](skills/). Er startet Sitzungen nach Rolle und Modell,
stellt jede Nachricht zu und prüft sie, leitet zwischen Werkzeugen weiter (Claude-Code-Sitzungen
erreichen einander, OpenCode- und Codex-Sitzungen nicht), beobachtet Posteingang, Kontextlänge und
Fehler jeder Sitzung, nimmt nach einem Neustart alles wieder auf und schreibt täglich eine
Übergabeseite. Er macht Vorschläge; entscheiden tut man selbst.

Sie merken sich zwei Befehle, alles andere erledigt der Operator:

```bash
shepherd op       # Operator im eigenen Terminal (fortgesetzt, oder nach Übergabe der nächste)
shepherd up       # (ruft der Operator auf) tmux-Sitzung für heute, laufende Sitzungen wieder aufgenommen
shepherd attach   # die aktuelle tmux-Sitzung öffnen, ohne ihren Namen zu kennen
```

Für jede Aufgabe öffnen Sie selbst einen Chat als **Lead** ([`playbook/lead.md`](playbook/lead.md));
der Operator koordiniert für ihn. Die Agenten sprechen jede Sprache: sagen Sie ihnen, welche.

`shepherd doctor` prüft tmux, die Agenten-CLIs der Rollen, die Konfiguration, den Statusordner und
den Skill. Ohne tmux: Debian/Ubuntu `sudo apt install tmux`, Fedora `sudo dnf install tmux`, macOS
`brew install tmux`, Windows über WSL. Einstellungen: `roles.operator` und Abschnitt `operator`;
Skill installieren: [`skills/README.md`](skills/README.md).

## Nachrichten: `send`, `inbox`, `relay`

`send` fügt eine Nachricht mit Kopfzeile `[Absender -> Empfänger · #id]` in das tmux-Fenster
einer registrierten Sitzung ein und sucht `#id` im Transkript dieser Sitzung. Steht sie noch
im Eingabefeld, wird genau einmal Enter nachgedrückt; fehlt sie dann noch, endet `send` mit
Code 3 („anderen Kanal nehmen“). Jeder Versuch ist eine Zeile in `<state_dir>/deliveries.tsv`.
`send -n` probt nur: zeigt den ganzen Text mit Kopfzeile, das Zielfenster und die `#id`, fügt nichts ein.

`usage` zeigt je laufender Sitzung den belegten Kontext (aus ihrem Transkript; `est` = aus der
Dateigröße geschätzt), die Zahl der `stuck`- und Zurückgewiesen-Zeilen im Log und ab ~80 % / ~90 %
einen Rat (Übergabe schreiben / neu starten). Schwellen und Fenster je Modell stehen unter `usage`.

`inbox` liest nur die Logs der laut Register laufenden Sitzungen (keine Dateinamen-Muster)
und hängt neue Statuszeilen und Stichwörter an `<state_dir>/inbox.md` an. Läuft er nicht, startet ihn
der nächste shepherd-Befehl im Hintergrund; `inbox --wake` wartet dann nur auf eine markierte Zeile.
Eine Nachricht über `send.max_bytes` wird als Datei abgelegt, eingefügt wird nur „bitte <Datei> lesen“.
`shepherd name` bildet den nächsten Sitzungsnamen aus `naming.make` (`start --name auto` ebenso),
`shepherd stamp` gibt eine Statuszeile mit echter Uhrzeit aus, `shepherd notify` schreibt eine markierte
Zeile direkt in den Posteingang. Details: [docs/de/dispatch-and-inbox.md](docs/de/dispatch-and-inbox.md),
[docs/de/sessions.md](docs/de/sessions.md).

`relay` (standardmäßig aus, `relay.enabled`): Ein Block `RELAY -> <Name>` … bis Leerzeile
oder `END RELAY` wird von `inbox` per `send` zugestellt, auch zwischen verschiedenen Tools –
nur an laufende registrierte Sitzungen, jeder Block einmal, mit Größen- und Ratenlimit.
Details: [docs/dispatch.md](docs/dispatch.md).

## Anleitungen

- [Sitzungen starten und benennen](docs/de/sessions.md)
- [Arbeit vergeben und Rückläufe einsammeln](docs/de/dispatch-and-inbox.md)
- [Schließen, Tagesende und Fortsetzen](docs/de/closing-and-resume.md)
- [Arbeitsweise](docs/de/operating-model.md) – Sie, ein Lead-Chat pro Aufgabe, ein Operator-Agent, Worker-Sessions; Ersteinrichtung. Lead-Handbuch: [playbook/lead.md](playbook/lead.md); Vorlagen: [templates/](templates/)

## Plattformen und Agenten

| Plattform | Claude Code | Codex | OpenCode |
|---|---|---|---|
| Linux | 🟡 nativer Ubuntu-24.04-Host mit tmux 3.4 (2026-12): `doctor`, `init --defaults`, alle 292 Tests inkl. Smoke-Test mit echtem tmux (start → send → inbox → resume, Ersatz-Agent) grün; Claude Code selbst dort nicht gelaufen; keine CI | 🟡 ebenso; nur headless | 🟡 ebenso |
| WSL2 | ✅ 2026-11: Sitzungen gestartet, native Sitzungs-ID geprüft, Nachrichten zugestellt | ❔ Headless-Adapter nur mit Fakes getestet | ✅ 2026-11: Sitzungen gestartet, Nachrichten zugestellt; ❔ Zustellprüfung und `resume` konnten den Sitzungsspeicher von OpenCode 2.0 damals nicht lesen (Fix in Arbeit) |
| macOS | 🟡 tmux verfügbar (`brew install tmux`), nur POSIX; nicht getestet | 🟡 ebenso | 🟡 ebenso |
| Natives Windows | ❌ benötigt tmux; nutze WSL2 | ❌ | ❌ |

✅ getestet (Nachweis) · 🟡 abgeleitet (Begründung) · ❌ nicht unterstützt · ❔ nicht getestet. „CI“ bedeutet ein GitHub-Runner, kein echtes Gerät dieser Art.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Es wird kein Modell aufgerufen: claude, opencode, codex und tmux sind Attrappen in `tests/fakes/`.

## Verwandte Werkzeuge

Vier kleine Werkzeuge aus demselben Arbeitsablauf. Jedes funktioniert für sich allein.

- [wombat-gate](https://github.com/liyifreddy/wombat-gate): reiht Git-Commits von Agenten ein, die sich einen Arbeitsbaum teilen; jeder Commit ist auf benannte Pfade beschränkt.
- [dingo-pack](https://github.com/liyifreddy/dingo-pack): lässt schwere Jobs auf einer Maschine unter Speichergrenzen zu und meldet Prozesse, die im Kernel hängen.
- [boobook-watch](https://github.com/liyifreddy/boobook-watch): hält unbeaufsichtigte GPU-Jobketten auf gemieteten Maschinen am Laufen und sagt Bescheid, wenn eine stehen bleibt.
- [shepherd-dispatch](https://github.com/liyifreddy/shepherd-dispatch) (dieses Repo): führt mehrere CLI-Coding-Agenten in tmux von einem Operator-Agenten aus, mit Posteingang und Fortsetzen nach Neustarts.

## Lizenz

MIT

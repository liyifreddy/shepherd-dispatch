# Schließen, Tagesende und Fortsetzen

> Entwurf – noch nicht gegengelesen. Englische Fassung: [`../en/closing-and-resume.md`](../en/closing-and-resume.md).

> Befehle: `close`, `eod`, `resume`.

## Eine Aufgabe, eine Sitzung; danach schließen

`shepherd close <Name>` hält den laufenden Turn an, schließt das Fenster und markiert die Sitzung als
geschlossen. Nur Claude Code endet mit dem Fenster; OpenCode (Hintergrunddienst), Hermes (Gateway) und Codex (mit
Daemon) laufen ohne es weiter und werden deshalb unterbrochen: `stopped: <id>`, oder `NOT STOPPED, the session still
runs: <id>` und Exit 3; `ls` zeigt sie dann als `closed · STILL RUNNING`. Ist das Fenster von Hermes oder Codex schon
weg, sagt `close`, was von Hand zu tun ist. Befehle, die eine OpenCode-Sitzung im Hintergrund gelassen hat, beendet nur
`--force`; `--keep-window` hält nichts an. Hat sie nach der
letzten Änderung ihres Logs noch geantwortet (mehr als `inbox.reply_after_log_minutes`, 5, später; aus
ihrem Transkript gelesen), schließt `close` nicht und sagt es: das Gesagte fehlt vielleicht im Log. Erst
nachtragen lassen, dann schließen; `--force` schließt trotzdem. `ls`, `up`, `op` und `inbox unread` zeigen
denselben Hinweis für alle Sitzungen; nicht lesbar heißt „Antwortzeit unbekannt“. Der letzte Abschnitt
jedes Logs sagt, wo die nächste Sitzung weitermacht (Stand, Abgaben mit vollem Pfad, nächster Schritt,
was zuerst lesen), wird als Ganzes überschrieben und enthält nur den aktuellen Stand. Wird der Kontext
lang oder beginnt eine neue Phase, startet man von diesem Abschnitt aus eine frische Sitzung.

## Tagesende

`shepherd eod --md` listet laufende Sitzungen, tmux-Fenster außerhalb des Registers, Hintergrund-
Warteschleifen (`until … sleep`, `watch -n`, lange `sleep`) und noch nicht abgegebene Arbeit. Sitzungen
stellen sich keine eigenen Wecker – eine Sitzung wacht nicht von selbst auf.

Bei der Übergabe des Operators markiert `shepherd eod --handover` das Register (`handed-over`), sobald
alle Schritte bestanden sind; `shepherd op` startet den nächsten **nur auf diese Markierung**, nie auf
eine Logzeile. Also erst `eod --handover`, danach die Übergabe-Statuszeile.

## Fortsetzen nach einem Neustart

```bash
shepherd resume --all-live
shepherd resume <Name> <Name>
shepherd resume --all-live --nudge
shepherd resume --all-live -n
```

- Verwendet die **native ID aus dem Register** (`claude --resume <id>`, `opencode --session <id>`);
  fehlt sie, wird einmal wie bei `start` gesucht; sonst wird die Sitzung gelistet, nie geraten. Der Name wird als ganzes Wort verglichen (`w1`
  trifft nie `w10`), `--dry-run` schreibt nichts ins Register; fehlt die Sitzungsdatei zur ID,
  wird die Sitzung übersprungen und gelistet.
- Öffnet ein neues Fenster im **eigenen Arbeitsverzeichnis** der Sitzung (Claude Code speichert
  Sitzungen pro Verzeichnis).
- Entfernt die Variablen aus `env_unset` (Standard: `CLAUDECODE`, `CLAUDE_CODE_*`, `VSCODE_*`).
  `VSCODE_*` stammt aus dem Terminal eines Editors; der Agent spräche sonst mit dessen IPC-Socket und
  Git-Passworthelfer, die nach einem Neustart fehlen, und der tmux-Server gäbe sie an jedes spätere
  Fenster weiter.
- Viele in einem Befehl: `shepherd resume A B C …` oder `--from-file namen.txt` (ein Name pro Zeile).
  Zuerst läuft einmal `resume.gate_cmd` für den ganzen Stapel (Speicherfreigabe, z. B. `dingo-pack run
  --heavy --mem {mem} -- true`; `{mem}` = Anzahl × `resume.mem_per_session`); sagt es nein, wird nichts
  fortgesetzt (Exit 5). Dann öffnen sich die Sitzungen in Wellen zu `resume.parallel` (Standard 4,
  `--parallel`), `resume.gap_seconds` (Standard 3, `--gap`) auseinander; jede Welle wird geprüft (das
  Eingabefeld des Werkzeugs erscheint binnen `resume.verify_seconds`), bevor die nächste startet. Eine
  große Claude-Code-Sitzung zeigt zuerst eine Auswahl („Resume from summary (instant, recommended)“ /
  „Resume full session as-is“); deren markierte Zeile sieht wie ein gefülltes Eingabefeld aus. Die Auswahl
  wird erkannt (`resume.summary_box`) und mit `choose` beantwortet (Standard `full`; `summary`; `ask` lässt
  sie stehen); erst dann heißt es „resumed … picked …“. Bleibt sie stehen, heißt es „nicht fortgesetzt:
  steht im Auswahlfenster“, und `--send` schickt nichts.
  `--send DATEI` schickt jedem geöffneten Fenster dieselbe Nachricht wie `shepherd send` (fehlte das
  Eingabefeld, wartet send noch einmal darauf und lehnt dann ab; auch getippten Text lehnt es ab, und es prüft das Transkript). Am Ende
  eine Tabelle: Name · fortgesetzt / nicht fortgesetzt · Fenster · Grund. `--max N` begrenzt weiter einen
  Aufruf (`resume.max_batch`, 0 = alle).
- Bevor ein Fenster öffnet, gilt sein Log bis zum aktuellen Ende als gelesen (mit den Fingerabdrücken
  seiner Statuszeilen): Statuszeilen von vor dem Fortsetzen kommen nicht noch einmal in den Posteingang.
- Überspringt Sitzungen, deren Fenster noch offen ist (`--force` öffnet ein weiteres).

`--nudge` tippt nach `resume.nudge_wait` Sekunden `resume.nudge` in jedes Fenster („Lies den letzten
Abschnitt deines Logs und mach weiter“). Exit: `0` alle · `2` falsche Eingabe · `3` einige jetzt nicht
fortgesetzt oder nicht geprüft (Fenster offen, über `max_batch`, kein Eingabefeld, `--send` nicht
geprüft) · `4` einige **nicht fortsetzbar** · `5` Speicherfreigabe sagt nein · `1` tmux-Fehler oder
Fenster sofort beendet.

### Nicht fortsetzbare Sitzungen stehen ganz oben

Eine Sitzung ohne native ID oder mit einer ID, die das Werkzeug nicht mehr kennt, kommt nach einem
Neustart nicht zurück. `resume` und `up` listen sie deshalb **zuerst** und enden mit Exit `4`; `ls`,
`status`, `up` und `op` melden in der ersten Zeile, wie viele laufende Sitzungen keine brauchbare ID
haben (`resume.cannot_ls_banner`) – solange es sich noch beheben lässt.

`shepherd backfill [-n] [Name …]` trägt fehlende IDs aus den Speichern der Werkzeuge nach (Claude Code:
Sitzungsdateien; opencode: Datenbank, 2.x-Tabellen `session_v2` / `session_message`, ältere `part` /
`message`), anhand der ersten Zeile. `-n` listet nur. `opencode --session <id>` legt für eine unbekannte
ID eine leere Sitzung an, daher prüft `resume` die ID vorher.

### tmux antwortet nicht

Jeder tmux-Aufruf hat `tmux.timeout` Sekunden (Standard 10). Antwortet der Server nicht, endet der
Befehl mit Exit `1` und `tmux.hung_msg` (mit PID): Prozess beenden, dann baut `shepherd up` neu auf.

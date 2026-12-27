# Arbeit vergeben und Rückläufe einsammeln

> Entwurf – noch nicht gegengelesen. Englische Fassung: [`../en/dispatch-and-inbox.md`](../en/dispatch-and-inbox.md).

> Karten, die eine Liste offener Arbeit, Nachrichten zustellen und Empfang prüfen, Statuszeilen,
> Posteingang, Abgaben prüfen. Befehle: `send`, `inbox`, `status`, `check`.

## Keine Karte, keine Arbeit

Ein Satz im Chat ist nach drei Tagen vergessen. Die Karte ist Grundlage für Prüfung, Übergabe und
Dublettenprüfung: Warum · Was (Schritte) · Fertig wenn (prüfbare Bedingungen, mögliche Ergebnisse vorab
notiert, vorher prüfen, ob erreichbar) · Abgabe (was, wo, wer prüft, wann anhalten). Gemeinsame
Haltebedingungen: Änderungen außerhalb der Liste, fremde Dateien oder Sitzungen, Geld oder knappe
Ressourcen über bestehende Freigaben hinaus, Veröffentlichung, widersprüchliche Kriterien.

## Eine Liste offener Arbeit

Eine Tabelle (ID · Sache · wer/Karte · Zustand · nächster Schritt). Jede Entscheidung, jedes To-do, jede
übergebene Aufgabe sofort eintragen; vor jeder Antwort an den Menschen die offenen Zeilen durchsehen;
morgens und abends die ganze Tabelle. Zeilen verschwinden nie – sie enden als `done` oder `dropped`
(mit Grund).

## Zustellen und Empfang prüfen

```bash
shepherd send A-1118-ab001-parser-cc --file reply-3.md
```

`send` fügt unter der Kopfzeile `[Absender -> Empfänger · #id]` ein, sucht `#id` im Transkript der
Sitzung, drückt notfalls einmal Enter und endet sonst mit Code 3 – ohne wiederholtes Enter oder Escape.
Jeder Versuch ist eine Zeile in `<state_dir>/deliveries.tsv`. Ist die Sitzung beschäftigt, steht die
Nachricht in ihrer Warteschlange (Claude Code „Queued“, opencode pending): Ergebnis `queued`, Exit 0 –
sie wird nach dem laufenden Schritt gelesen, nicht erneut senden. Antworten nennen den Empfänger im Kopf und enden mit „Wenn du nicht <Name> bist,
antworte nur ‚falsches Fenster‘.“ Sitzungen schreiben einander nicht direkt; Weiterleitungen stehen im
Log und werden von dort zugestellt – per `send` oder, wenn `relay` eingeschaltet ist, von `inbox`.

## Statuszeilen

Eine Zeile am Logende, bei Änderung überschrieben: `[status 14:05] done · …`. Feste Zustände
`running · waiting · done · stuck · closed`; eigene Wörter über `status.aliases`. `stuck` und `waiting`
sagen immer, worauf.

## Posteingang

`shepherd inbox` liest die Logs der **registrierten**, nicht geschlossenen Sitzungen – keine fest
verdrahteten Dateimuster – und hängt neue Statuszeilen, „stuck“, Anfragen und eigene Stichwörter an die
Datei `<state_dir>/inbox.md` an. Eine schon übernommene Zeile (Sitzung + Zeilentext, eine Statuszeile trägt ihre Uhrzeit) wird nie ein zweites Mal übernommen, auch wenn eine gelöschte oder geänderte Zeile das Log kürzer macht und es von vorn gelesen wird. Ein laufender Posteingang schreibt bei jedem Durchlauf `<state_dir>/inbox_heartbeat.json`; fehlt sie,
ist sie älter als drei Intervalle, ist der Prozess weg oder nach `--wake` beendet, geben `ls`, `status`,
`eod`, `up` und `op` als erste Zeile `inbox.dead_banner` aus. `send` liest das Eingabefeld mit Farben
(`capture-pane -e`) und am Cursor: Text vor dem Cursor gilt als getippt; Text dahinter nur dann als Vorschlag, wenn er so gezeichnet ist wie die Vorschläge des Werkzeugs (Claude Code, Codex: gedimmt; opencode: Platzhalter in der gedämpften Farbe der Fußzeile; Hermes: kursiv, in einer Farbe; `send.ghost_sgr` ergänzt Farben). Im Zweifel lehnt `send` ab. Ohne Eingabefeld wartet es darauf (30 s, Hermes 120 s) und lehnt dann ab; in eine Shell fügt es nie etwas ein. Ist der erwartete
Zeitpunkt vorbei und gibt es keinen Abschlussnachweis: sofort nachsehen.

### Offen und erledigt

Jede markierte Zeile (`!!`) trägt eine kurze Kennung, z. B. `#k3x9a`. `shepherd inbox unread` listet alle
noch nicht abgehakten markierten Zeilen (vollständig) und zuletzt die Anzahl; `shepherd inbox ack <id …>`
hakt sie ab, `--all-before HH:MM` alle offenen vor dieser Uhrzeit. Beim Beenden gibt `inbox --wake` alle
offenen Zeilen aus, nicht nur die neue. Solange welche offen sind, zeigen `ls`, `status`, `up` und `op`
zuerst `inbox.unread_banner`, und `eod --handover` hält vor Schritt 1 an.

Die Posteingangsdatei bekommt pro Tag eine Überschrift `## JJJJ-MM-TT`. Einmal am Tag verschiebt der
laufende Posteingang Zeilen, die älter als `inbox.archive_days` Tage sind (Standard 2), nach
`<state_dir>/inbox-archive/<Datum>.md` – außer markierten, noch nicht abgehakten Zeilen.
`shepherd inbox rotate` tut es sofort; `archive_days: 0` verschiebt nie.

## Was shepherd für Sie im Blick behält

Was im täglichen Betrieb von Hand vergessen oder falsch gemacht wurde, erledigt jetzt das Werkzeug:

- **Der Posteingang läuft von selbst.** Läuft kein dauerhafter Posteingang (nie gestartet, beendet,
  Neustart), startet der nächste shepherd-Befehl – `op`, `up`, `ls`, `status`, alles außer `inbox`,
  `init`, `stamp`, `notify`, `check` – genau einen im Hintergrund (`inbox.lock`; Ausgabe in
  `<state_dir>/inbox.out`) und meldet das auf stderr. Befehle aus einer von shepherd gestarteten
  Sitzung tun das nicht. Aus: `inbox.autostart: false` oder `SHEPHERD_INBOX_AUTOSTART=0`.
- **`inbox --wake` beobachtet nur.** Läuft der dauerhafte Posteingang, liest `inbox --wake` keine Logs
  und schreibt keinen Herzschlag; es wartet auf eine neue markierte Zeile in der Posteingangsdatei und
  endet. Eine Zeile, die markiert wurde, während niemand wartete, weckt das nächste `--wake` sofort.
  Nur als Hintergrundaufgabe starten, die den Agenten weckt, nie mit `&` in der Shell: dann weckt das
  Ende niemanden. In Claude Code: Bash mit `run_in_background`; in einer Code-Mode-Sitzung, die das
  ablehnt, ``await $`shepherd inbox --wake`.timeout(3000)`` (geht nach 3 s in den Hintergrund).
- **Der Wecker ist registriert.** Solange `inbox --wake` wartet, hält es `<state_dir>/waker.json` (pid,
  Zeit) und löscht sie beim Beenden; seine letzte Zeile ist der Befehl zum Neustarten (`inbox.rearm_line`).
  Ist ein Operator registriert und wartet kein Wecker, druckt jeder shepherd-Befehl außerhalb einer
  Worker-Sitzung zuerst `inbox.no_waker_banner` (`inbox.warn_no_waker: false` schaltet es ab). Für einen
  Claude-Code-Operator ist `shepherd hook stop` ein Stop-Hook: im Operator (`$SHEPHERD_ROLE` gleich
  `operator.role` UND `$SHEPHERD_NAME` ein offener Operator im Register; `shepherd op` setzt beides; die
  Rolle ganz ohne Namen zählt auch, für Operatoren aus einem älteren `op`) und wenn kein Wecker wartet, blockiert er das Ende der Runde mit `inbox.stop_hook_msg`;
  sonst, bei jedem Fehler oder nach `inbox.stop_hook_max_blocks` Blockaden in Folge lässt er los.
  `inbox.stop_hook: false` schaltet ihn ab. `shepherd hook snippet` druckt den Eintrag für settings.json;
  `shepherd doctor` sagt, ob er installiert ist. Nur der Operator hält einen Wecker: `inbox --wake` in einer
  Worker-Sitzung druckt `inbox.not_operator_waker` und endet mit 0, ohne den wartenden anzurühren.
- **Eine Sitzung erbt nie, wer sie ist.** `start` und `resume` setzen `SHEPHERD_ROLE=<ihre Rolle>` (ohne
  Rolle: entfernt) und `SHEPHERD_NAME=<ihr Name>` auf der eigenen Befehlszeile der Sitzung, über alles, was
  Shell oder tmux-Server hatten; der tmux-Server startet ohne beide, und `up` entfernt beide aus der globalen
  Umgebung des Servers (`tmux set-environment -g -u`).
- **Ein hängender Posteingang blockiert niemanden.** Das Register wird ohne Sperre gelesen (jeder Schreibvorgang ersetzt die Datei in einem Umbenennen). Schreiben (`start`, `close`, `send` …) wartet höchstens `registry.lock_timeout` Sekunden (15) auf die Sperre, nennt dann den Halter („Sperre seit N s von pid X (was) gehalten“) und endet mit 5; die Sperre der Posteingangsdatei ebenso. Pro Durchlauf liest der Posteingang jedes Log in einem Hilfsthread mit `inbox.log_timeout` Sekunden (5; keine Antwort: diesmal übersprungen, eine Zeile notiert, nächster Durchlauf), nach `inbox.pass_budget` Sekunden (60) warten die übrigen Logs, und ein Durchlauf, der nach `inbox.pass_timeout` Sekunden (150) nicht fertig ist, schreibt die Python-Stacks aller Threads nach `inbox.out` und beendet sich. Ein residenter Posteingang mit altem Herzschlag, lebendem Prozess und gehaltener `inbox.lock` gilt als hängend: der nächste shepherd-Befehl beendet ihn (TERM, dann KILL) und startet einen neuen; lässt er sich nicht beenden (Zustand D), werden seine Sperrdateien zu `*.stuck-<pid>-<Zeit>` umbenannt und `ls` / `status` / `up` / `op` melden `inbox.bypass_banner` zuerst, solange er lebt. Von Hand: `shepherd inbox restart`.
- **Alles, was einen Menschen braucht, weckt.** Mit `!!` markiert: Statuszeilen mit einem Zustand aus
  `inbox.attention_states` (Standard `done`, `waiting`, `stuck`), Zeilen mit einem `inbox.keywords`-Wort
  und `notify`-Zeilen. Das eigene Log des Operators weckt ihn nicht.
- **Geteilte Logs.** Schreiben mehrere laufende Sitzungen ein Log, zählt eine Zeile für eine Sitzung nur,
  wenn sie deren vollen Namen oder Kurz-ID trägt (Gruppe `naming.short_group` in `naming.pattern`, ab 2
  Zeichen; `B2` ist nicht `B`). `start` warnt, wenn das Log schon einer anderen Sitzung gehört.
- **Lange Nachrichten werden eine Datei.** Ein `send` über `send.max_bytes` wird in `send.spill_dir`
  gespeichert, eingefügt wird nur `send.spill_text` („Please read <Datei> …“), wie üblich geprüft; mit
  `--file` wird auf diese Datei verwiesen. `send.spill: false` lehnt stattdessen ab.
- **Echte Uhrzeiten.** `shepherd stamp done · Tests grün` gibt eine Statuszeile im Format `status.stamp`
  mit der echten Uhrzeit aus (`--log L` hängt sie an; `status.timezone` für eine andere Zone; bei
  geteiltem Log `status.stamp_shared` mit Namen). Ein Wort, das nicht in `status.aliases` steht, wird so
  geschrieben, mit einer Warnung samt Liste der bekannten Wörter; `--strict` lehnt es ab. `shepherd notify "fertig, bitte prüfen"` schreibt eine
  markierte Zeile unter dem Sitzungsnamen (`$SHEPHERD_NAME`, sonst `--from`) direkt in den Posteingang.

## Abgaben prüfen

„Fertig“ ist eine Meinung, kein Beleg; Exit-Code 0 heißt nicht, dass die Ergebnisdatei Inhalt hat. Nur
das Abgegebene ansehen; jede Zahl hat eine zweite Quelle; jede automatische Prüfung war einmal rot;
nichts außerhalb der erlaubten Pfade; Schlüsse nicht weiter als die Belege. Stichproben gegen das
Original; vor einer unabhängigen Prüfung festhalten, was Prüfer und Autor teilen. Urteil: verwendbar ·
nach Korrektur · zurück. Korrekturen macht der Autor, nicht der `lead`.


**Alarmdateien anderer Werkzeuge (`inbox.watch_files`).** Je Eintrag `{"path": …, "source": "watchdog", "mark": true}`. Der Posteingang liest bei jedem Durchlauf die neuen ganzen Zeilen und schreibt sie als `<source>: <Zeile>`, standardmäßig markiert (weckt `--wake`). Fehlt die Datei, wird sie übersprungen; ist sie kürzer geworden (gekürzt, rotiert), wird von vorn gelesen, schon übernommene Zeilen fallen per Fingerabdruck weg. Gelesen wird in einem Hilfsthread mit `inbox.watch_timeout` Sekunden Frist, /proc wird nie gelesen – ein hängendes Laufwerk hält den Posteingang nicht an. Solange eine solche Zeile offen ist, zeigen `ls` / `status` / `up` / `op` zuerst `inbox.alert_banner` (die neueste), dann die Anzahl. Standard: leer.

## Die eigene Nachricht im Eingabefeld

`send` lehnt ab, wenn im Eingabefeld Text steht (`input box not empty`). Ausnahme: Es ist genau diese
Nachricht und sonst nichts, von einem früheren `send` eingefügt, dessen Enter verloren ging
(`<state_dir>/last_paste.json`, samt dem Platzhalter `[Pasted text #N …]`, den das Werkzeug dafür zeigt).
Dann wird nichts erneut eingefügt: `send` drückt Enter und prüft mit der früheren Id. Steht davor oder
dahinter noch etwas, hat der Platzhalter eine andere Nummer oder ist nur ein Teil zu sehen, wird abgelehnt.

## Nur ein Wecker

`shepherd inbox --wake` nimmt zuerst `<state_dir>/waker.lock`. Ein schon wartender Wecker derselben
Konfiguration bekommt SIGUSR1, schreibt `inbox.waker_gone_line` und endet mit 0 (KILL nach 5 s). Warten
mehrere, melden `ls` und `status` zuerst `inbox.many_wakers_banner`. Nur als Hintergrundjob
(siehe oben) starten, nie mit `&`.

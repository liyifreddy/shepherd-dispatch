# Sitzungen starten und benennen

> Entwurf – noch nicht gegengelesen. Englische Fassung: [`../en/sessions.md`](../en/sessions.md).

> Wer was tut, welches Modell jede Rolle bekommt, wie ein Prompt aussehen muss und was `shepherd start`
> prüft. Befehle: `start`, `run`, `ls`. Alle Namen sind konfigurierbar; unten stehen die Voreinstellungen.

## Rollen: Denken und Ausführen trennen

Wer viele Agenten-Sitzungen gleichzeitig führt, scheitert selten daran, dass ein Modell nicht klug genug
ist, sondern daran, dass Rollen verschwimmen: Die Sitzung, die entscheiden soll, ändert selbst Dateien
und hat mittendrin keinen Kontext mehr; die Sitzung, die nur Nachrichten überbringen soll, ändert
nebenbei einen Plan; eine ausführende Sitzung, die nur ihre Karte kennt, erfindet eine eigene Konvention.
Rollen trennen, Übergaben über Dateien.

| Rolle (Konfig-Schlüssel) | Tut | Tut nicht | Liefert |
|---|---|---|---|
| `lead` | entscheidet, was zu tun ist, schreibt Aufgabenkarten, prüft Abgaben | die Arbeit selbst ändern; entscheiden, was nur der Mensch entscheidet | Karten, Prüfurteile |
| `clerk` | startet und schließt Sitzungen, überbringt Nachrichten und prüft den Empfang, führt das Register, committet benannte Pfade | irgendetwas entscheiden | eine Logzeile pro Aktion |
| `worker` | erledigt eine Karte in einer Sitzung, schreibt sein Log | außerhalb der erlaubten Pfade schreiben | Abgabe + Log |
| `reviewer` | prüft eine Abgabe gegen Karte und Quellen | eigene Arbeit prüfen | bestanden / nach Korrektur / zurück |
| `bulk` | günstige Massenarbeit: Zitate suchen, Logs durchsuchen, umformatieren | urteilen | Rohbefunde, werden stichprobenartig geprüft |

Ein `lead` ist nicht dauerhaft: Man öffnet ihn, wenn eine Aufgabe viele Sitzungen und Karten braucht,
und schließt ihn danach. Kleine Aufgaben brauchen keinen.

**Modellaufteilung.** Teure Modelle urteilen und prüfen; günstige Modelle überbringen, überwachen und
erledigen Massenarbeit. Befunde eines günstigen Modells werden vor der Verwendung an der Quelle
stichprobenartig geprüft. Ein Prüfer ist nie schwächer als der Autor; ein schwächeres Modell macht nur
mechanische Prüfungen.

Rollen stehen in der Konfiguration, Modellnamen nur dort (Beispiel siehe englische Fassung).

## Der Mensch hält zwei Tore

1. **Richtung**: Ziel, Wahl zwischen Optionen, alles, was Geld oder knappes Kontingent kostet. Der `lead`
   listet Optionen mit Folgen und Empfehlung; der Mensch entscheidet; die Entscheidung wird als eine
   Zeile festgehalten (wer · wann · was).
2. **Freigabe**: schwer Umkehrbares – welches Experiment die teure Maschine bekommt, was in eine
   Lieferung geht, Meldungen nach außen. Routineschritte mit schriftlicher Dauerfreigabe folgen dieser.

## Ein Prompt für eine Sitzung ohne Vorwissen

```text
You are <Name>, neue Sitzung. <Ein Satz: was du tust>. Arbeitsverzeichnis <Verz.>; Karte: <Pfad>.
Zuerst lesen: <Datei · Abschnitt> (wie: ganz / abschnittsweise / per Sub-Agent) ...
Nur schreiben: <Pfade>. Nicht: <Verbote>.
Abgabe: <was, wo, wann fertig>; anhalten und melden, wenn <...>.
Log: <voller Pfad>. Jeden Schritt zuerst ins Log; Log endet mit einer Statuszeile; Uhrzeit mit `date`;
keine Auswahl-Dialoge – Fragen ins Log, Status auf stuck.
```

- **Erste Zeile `You are <Name>`** (`prompt.first_line`): `start` sucht genau diese Zeile in den
  Sitzungsdateien des Werkzeugs, um die native ID zu finden.
- **Log-Pfad im Prompt** (`prompt.log_re`): `status`, `inbox` und `resume` verwenden ihn später.
- **Nur schreiben**: Sitzungen sehen einander nicht; Pfade vorher festlegen ist billiger als Konflikte
  hinterher.
- **Keine Auswahl-Dialoge**: Eine Frage im Dialog erscheint nie im Log.

## Namen

Der Name verbindet tmux-Fenster, Sitzungsdatei, Log und Register. `naming.pattern` (Regex) wird vor dem
Start geprüft; `naming.tool_suffix` kann je Werkzeug eine Endung verlangen. Kartennummern zählen pro
Arbeitslinie fortlaufend hoch (001, 002, …) und werden nie zurückgesetzt.

## Was `start` prüft

1. Vorher: Name passt, Prompt ist UTF-8 und nicht leer, erste Zeile stimmt, Log ist genannt, Name noch
   nicht registriert, Fenster existiert nicht. Sonst Exit 2, nichts gestartet.
2. Start im tmux-Fenster mit `launcher_prefix`, ohne die Variablen aus `env_unset`.
3. shepherd liest den Sitzungsspeicher des Werkzeugs, bis die Sitzung mit dieser ersten Zeile gefunden
   ist, und notiert native ID und tatsächlich antwortendes Modell. Nicht gefunden oder anderes Modell →
   `unverified`, Exit 3.
   Beim Warten schaut es auch ins Fenster: eine Erststart-Frage wie Claude Codes „Diesem Ordner
   vertrauen?" (`start.ask_re`) beendet es sofort mit Exit 4 und `start.ask_msg` (meist ist das cwd
   falsch; schließen und mit `--cwd <Projektverzeichnis>` neu starten). shepherd beantwortet sie nie.

Ohne `--cwd` nehmen `start` / `run` das Projektverzeichnis aus der Konfiguration (`cwd` der Rolle,
sonst `start.cwd`, sonst `operator.cwd`, wenn gesetzt), nicht das aktuelle Verzeichnis. Ist keins
konfiguriert, nehmen sie das aktuelle und sagen es. `resume` öffnet jede Sitzung in ihrem registrierten cwd.

`shepherd run` macht dasselbe ohne tmux. `shepherd ls --md` gibt das Register als Markdown-Tabelle aus.

## Namen, Platzhalter im Prompt, fester Schluss

- `shepherd name --line B --card 042 --desc parser [--reserve]` gibt den nächsten Namen nach
  `naming.make.template` aus. Der Buchstabe folgt auf den höchsten bereits registrierten der Linie
  (`scope: "day"`: täglich neu); nach dem letzten aus `letters` kommt Runde 2 nach `round_format`
  (`A2` … `Z2`, `A3` …; mit `{lead}{letter}`: `AA` … `AZ`, `BA` …). `--reserve` hält den Namen im Register (Zustand `reserved`); `-n` gibt nur aus.
  `shepherd name --release <Name>` gibt einen reservierten, nie gestarteten Namen zurück (die Zeile bleibt
  als `released` stehen; der Name wird nicht wieder vergeben). `shepherd doctor` listet Namen, die länger
  als 24 Stunden reserviert sind.
- `--print-name` (bei `name` und `start`): stdout enthält nur den Namen, eine Zeile, sobald er gilt
  (bei `start`: die Sitzung wurde gestartet); nichts, wenn nichts gestartet wurde; alles andere auf stderr.
- `start --name auto --line … --card … --desc …` tut dasselbe; `{name}` in der Prompt-Datei wird ersetzt,
  der tatsächlich gesendete Prompt liegt in `<state_dir>/prompts/`. Nach erfolgreichem Start steht
  `start.started_msg` („started <Name> (card <Karte>)“) da.
- `prompt.footer` (Datei) und `prompt.footer_text` werden an jeden Prompt angehängt, außer er enthält
  sie schon oder einen Eintrag aus `prompt.footer_skip_if`. Der Standard-`footer_text` bittet die Session,
  ihr Log aktuell zu halten: Was sie jemandem berichtet (dem Benutzer im Fenster oder auf eine vom Operator
  eingefügte Nachricht), kommt gleichzeitig ins Log; eine neue Entscheidung oder Planänderung bekommt
  eine frische Statuszeile. Ein eigener `footer_text` ersetzt ihn; diese Regel dort behalten.
- `start` und `resume` setzen `SHEPHERD_NAME` für die Sitzung (für `stamp` und `notify`).

## Wie viele gleichzeitig

Die Grenze ist keine Zahl, sondern das, was der Mensch lesen kann. Auf einer Maschine entscheiden
Speicher und Platten-I/O; schwere Starts zeitlich versetzen.

# Arbeitsweise: eine Person, ein Lead-Chat, ein Operator, viele Sessions

> Entwurf, Übersetzung noch zu prüfen. Maßgeblich ist [`../en/operating-model.md`](../en/operating-model.md).
> Vorlagen: [`../../templates/`](../../templates/) · Lead-Handbuch: [`../../playbook/lead.md`](../../playbook/lead.md).

## Wer ist wer

| wer | was | tut | tut nicht |
|---|---|---|---|
| **Sie** | die Person | bewachen zwei Tore: Richtung (Weg, Geld, Kontingent) und Freigabe (teure Maschinen, Zusammenführen, alles Öffentliche) | tippen im Alltag keine shepherd-Befehle |
| **Lead** | ein Chat pro Aufgabe | stimmt sich mit Ihnen ab, schreibt Karten, nummeriert Aufträge an den Operator, nimmt Lieferungen ab, führt das Entscheidungsprotokoll | führt keine Befehle aus; liest nicht jedes Log |
| **Operator** | ein Code-Agent in tmux-Fenster 0 mit dem Operator-Skill | startet, benachrichtigt, setzt fort und schließt Sessions mit shepherd; beobachtet den Posteingang; leitet zwischen Werkzeugen weiter | entscheidet nicht; liest keine Geheimnisse |
| **Worker-Sessions** | Claude Code / OpenCode / Codex in tmux-Fenstern | je eine Karte; Log mit Statuszeilen und Anfrage-Schlüsselwörtern | schreiben nicht außerhalb der Karte |
| optional | Recherche-Agenten mit Browser (z. B. Hermes), Cloud-Sessions | Recherche, langes unbeaufsichtigtes Lesen | werden von Hand gestartet und mit Namen registriert |

Warum ein Operator: Claude-Code-Sessions können einander Nachrichten schicken, OpenCode- und
Codex-Sessions nicht; ein Chat kann keine Tasten im Terminal drücken. Der Operator stellt jede Nachricht
zu und prüft den Empfang (`shepherd send`).

## Ablauf

```text
  Sie ──Entscheidungen──▶ Lead (Chat) ──nummerierte Aufträge──▶ Operator (tmux 0) ──start/send──▶ Worker 1..n
                           ▲                                      │
                           └──── Register + Posteingang ◀─────────┘◀──── Logs (Statuszeilen, Schlüsselwörter)
```

Vertrag zwischen Workern und shepherd: [`templates/worker-rules.md`](../../templates/worker-rules.md).

## Zwei Befehle merken

```bash
shepherd op       # im eigenen Terminal: Operator von heute fortsetzen oder, nach der Übergabe, den nächsten starten
shepherd op       # die native ID eines neuen Operators sucht shepherd im Hintergrund über die erste Zeile (Modell geprüft), dann running (operator.bind_wait_seconds, 600)
shepherd attach   # die tmux-Session mit den übrigen Sessions öffnen
```
Der Operator läuft nicht in tmux; sein erster Schritt ist `shepherd up` (tmux-Session anlegen, laufende Sessions fortsetzen).

## Ein Tag

1. Morgens / nach einem Neustart `shepherd op`; der Operator ruft `shepherd up` auf (liest zuerst die letzte Statuszeile jedes Logs und setzt nur Offenes fort; `up -n` zeigt dasselbe); der erste shepherd-Befehl startet den Posteingang im Hintergrund, falls er nicht läuft; `shepherd attach` zum Zusehen. Der Operator liest die Übergabe von gestern und meldet, was läuft und was auf Sie wartet.
2. Ein Lead-Chat pro Aufgabe; erste Antwort: verstanden · Plan · was fehlt.
3. Der Lead schreibt Karten und nummerierte Aufträge; Sie fügen sie beim Operator ein; der Operator startet und bestätigt.
4. Tagsüber schreiben Sitzungen Statuszeilen mit `shepherd stamp` und melden sich mit `shepherd notify`; der Posteingang sammelt `done`, `waiting`, `stuck`, `please decide` und weckt den Operator (`inbox --wake`); der Lead liest ein Log nur, wenn eine Zeile darauf zeigt.
5. `done` → Abnahme (Stichprobe gegen die Quellen; unabhängige Prüfung durch eine andere Session für alles Öffentliche) → `shepherd close`.
6. Langer Kontext: Übergabe-Abschnitt schreiben, Nachfolger starten; Lead und Operator ebenso bei ca. 80–90 % oder täglich.
7. Abends sagen Sie „Feierabend“; der Operator ruft `shepherd eod --handover` auf und arbeitet die Übergabe-Checkliste ab (`templates/handover-operator.md`: gelieferte Sitzungen schließen, eintragen, archivieren, committen, Übergabeseite, nächster Start-Prompt aus der Vorlage, Status-Zeile). Bei einer Lücke hält es an; als übergeben gilt er erst, wenn der nächste Prompt bereitliegt.
   Fehlt die Übergabe am Morgen, holt `shepherd op` sie zuerst nach: läuft der alte Operator noch, druckt es eine Bitte zum Einfügen; ist er weg, setzt es ihn headless mit dieser Bitte fort, wartet (Standard 20 min) und startet dann den nächsten. Sie tippen nur `shepherd op`. Nach einem Neustart: `shepherd op`, dann setzt `shepherd up` des Operators fort.

## Ersteinrichtung

Voraussetzungen: Python ≥ 3.9, tmux und mindestens ein Agent-CLI, bei dem Sie sich einmal von Hand angemeldet haben (Claude Code oder OpenCode für interaktive Sitzungen; Codex nur headless).

1. **Installieren**: `pip install .`, dazu den Operator-Skill (`skills/README.md`).
2. **`shepherd op` ohne Konfiguration** startet die Ersteinrichtung:
   1. **Sprache**: English, 中文 oder Deutsch. Fragen, erzeugte Vorlagen und die Statuswörter der neuen Konfiguration folgen ihr (`--lang xx` überspringt die Frage);
   2. **was auf dem Rechner ist**: eine Tabelle mit tmux und den bekannten Agent-CLIs (Claude Code, OpenCode, Codex, Gemini CLI, Qwen Code, Aider, Cursor CLI): installiert, startet (`--version`), angemeldet (nur ob eine Zugangsdatei oder Schlüsselvariable existiert; gelesen wird nichts; `?` = nicht erkennbar) und was shepherd damit kann. Fehlt tmux, kommen die Installationsbefehle; gibt es kein nutzbares CLI, sagt es das und hält an;
   3. **der Operator fragt Sie durch** (vorher wird ein Konfigurationsentwurf geschrieben, `setup.stage: chat`): wofür, Projektordner, wohin die Logs, wie viele Leads und wofür jeder zuständig ist (Namen vergeben Sie), Arbeitsrollen und welches CLI / Modell jede nutzt (Vorschläge aus der Tabelle), wie viele Sitzungen höchstens gleichzeitig. Sein Ablauf steht im Skill-Abschnitt „First-time setup“;
   4. er schreibt die Antworten in eine Datei und führt `shepherd init --answers <Datei>` aus: Konfiguration, Start-Prompt-Vorlage für den nächsten Operator, Übergabe-Checkliste und Start-Prompt-Vorlage für Arbeitssitzungen, in Ihrer Sprache; danach `shepherd doctor`;
   5. **Probesitzung**: eine Arbeitssitzung mit einer einzeiligen Karte, einmal durch starten → Nachricht (`send`, bestätigt) → geliefert (der Posteingang zeigt die Fertig-Zeile) → abgeholt (`status`, `close`); dann `shepherd init --finish`. Bricht man ab, macht `shepherd op` beim selben Schritt weiter.
3. **Ohne Fragen**: `shepherd init --defaults [--lang en|zh|de]` prüft den Rechner und schreibt eine minimale Konfiguration (ein Operator, eine Arbeitsrolle, mit dem ersten startfähigen Agent-CLI) und meldet „weiter: shepherd op“.
4. **Lead-Chats**: pro Aufgabe einen Chat öffnen, [`playbook/lead.md`](../../playbook/lead.md) einfügen und eine Zeile „Aufgabe: … Arbeitsliste: … Karten in: …“.

Ein komplettes Setup für eine Person mit mehreren Arbeitsbereichen, zum Anpassen statt von vorn: [`examples/multi-line-desk/`](../../examples/multi-line-desk/).

tmux kurz: Sitzungen laufen weiter, wenn das Terminal geschlossen wird; ein Fenster pro Agent. Installation: `sudo apt install tmux` · `sudo dnf install tmux` · `brew install tmux` · Windows: in WSL. Bedienung: `shepherd attach`, dann `Ctrl-b w` Fensterliste, `Ctrl-b <Zahl>` wechseln, `Ctrl-b d` lösen.

Sprache: Die Agenten sprechen Ihre Sprache; Statuswörter und Schlüsselwörter bleiben wie konfiguriert.

## Neben wombat, dingo, boobook

wombat-gate: Commits und Worktrees · dingo-pack: lokaler Speicher und CPU (`launcher_prefix`) ·
boobook-watch: entfernte GPU-Maschinen (Ereignisdatei als weitere Posteingangsquelle).

## Was wir von ähnlichen Werkzeugen übernommen haben

Siehe die Tabelle in [`../en/operating-model.md`](../en/operating-model.md#what-we-took-from-similar-tools):
übernommen – Zustände inkl. „wartet auf Eingabe“, Fortsetzen per nativer ID, Aufgabe vor dem Lauf,
Rollen; geändert – Status aus dem Log des Workers, werkzeugübergreifend, Karten mit Abnahme; bewusst
nicht – eigene TUI, Board-Server, Cloud-Flotten, Worktree pro Session als Pflicht.

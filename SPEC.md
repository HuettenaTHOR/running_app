# SPEC – KI-Laufplaner

Selbst gehostete Web-App (PWA), die für zwei Läufer (Frederik, Hannah) einen **gemeinsamen**, KI-generierten Trainingsplan auf ein Wettkampfziel erstellt, Strava-Daten damit abgleicht und den Plan mit einem Google-Kalender synchronisiert.

Stand: 2026-11-30

---

## 1. Rahmen

| Thema | Entscheidung |
|---|---|
| Nutzer | 2 Profile: Frederik, Hannah. Kein Login. |
| Zugang | Ausschließlich über Tailscale. Profilwechsel per Dropdown (wechselt nur die Ansicht). |
| Hosting | Raspberry Pi 4 (4 GB), Docker Compose. |
| Client | PWA, mobil optimiert. HTTPS über `tailscale serve` (nötig für Service Worker + Google OAuth). |
| Sprache | UI und KI-Texte Deutsch. Code, DB, Bezeichner Englisch. |
| Backup | Keins. Strava-Daten sind jederzeit neu ladbar. |
| KI-Budget | Claude API (~20 $). Keine Kostenanzeige, kein Limit. |

## 2. Tech-Stack

- **Backend:** Python, FastAPI, SQLite (SQLAlchemy oder SQLModel), APScheduler für Hintergrundjobs.
- **Frontend:** Svelte (Vite), statisch vom Backend ausgeliefert, PWA-Manifest + Service Worker.
- **KI:** Anthropic Python SDK. Opus für Makro- und Blockplanung, ein günstiges Modell (Haiku/Sonnet) für den Chat. Strukturierte Ausgaben (JSON-Schema / Tool-Use).
- **Integrationen:** Strava API v3, Google Calendar API.
- **Deployment:** Ein Container (Backend + gebautes Frontend), SQLite-Datei auf einem Volume. Secrets per `.env`.

## 3. Domäne

### 3.1 Ziel (Goal)
- Ein aktives **Team-Ziel**: Name, Datum, Distanz, Zielzeit. Konfigurierbar.
- Eigentliches Ziel: **Halbmarathon Köln, 03.10.2027, Zielzeit < 2:10:00** (für beide). Hannah bekommt den Lauf zum Geburtstag (Dezember 2026); bis dahin steht in der App ein Platzhalterziel ohne Hinweis auf den Halbmarathon. Danach wird das echte Ziel gesetzt und der Makroplan neu erstellt.
- Im Datenmodell sind mehrere Ziele möglich, aktiv ist immer nur eins.

### 3.2 Verfügbarkeit (Einstellungen)
- Läufe pro Woche (z. B. 3–4).
- Gemeinsame Trainingstage (z. B. Di, Do, So). Keine Uhrzeiten: Einheiten hängen nur am Tag.
- Tag für den langen Lauf.
- Optional pro Person: Solo-Tage für Zusatzumfänge.
- Pro Person ein Freitextfeld für Einschränkungen und feste Termine außerhalb von Strava (z. B. „Handball Di + Do“, „Knie nach >15 km empfindlich“).

### 3.3 Gemeinsamer Plan
- **Ein Makroplan**: Phasen/Blöcke bis zum Wettkampf, je Block mit Dauer (z. B. 6 Wochen), Fokus (z. B. „Grundlage Zone 2“) und Leistungszielen.
- **Blöcke** enthalten **Einheiten** (Sessions). Jede Einheit gibt es einmal für beide, mit:
  - gemeinsamer Struktur: Datum/Uhrzeit, Typ (locker, lang, Intervall, Tempo, Test, …), Dauer bzw. Distanz, Intervallstruktur;
  - **Zielwerten pro Person**: HF-Bereich (aus den individuellen Zonen), optional Pace-Bereich (bei Intervallen/Tempo individuell);
  - optionalen **Solo-Extras pro Person** (z. B. „+15 min auslaufen“, zusätzliche Solo-Einheit), falls einer deutlich fitter ist.
- Grundsatz: **Zusammen laufen hat Vorrang.** Leichte Zonenabweichungen bei gemeinsamen Läufen werden toleriert und als Hinweis angezeigt.
- Pro Block wird **ein Testlauf** eingeplant (z. B. 5 km / 10 km, später Testwettkampf), gemeinsam gelaufen, pro Person ausgewertet.

### 3.4 HF-Zonen
- Initial aus Strava (`GET /athlete/zones`), pro Person in den Einstellungen überschreibbar.
- Frederik und Hannah messen beide Puls (Gurt bzw. Uhr).

## 4. KI-Komponenten

Alle KI-Texte: Deutsch, sachlich, knapp (Auswertungen max. 3–5 Sätze), keine Floskeln, keine Emojis. Die KI plant und interpretiert, **gerechnet wird im Code**.

### 4.1 Makroplaner (Opus)
- **Auslöser:** Anlegen bzw. Ändern des Ziels; auf Wunsch; wenn ein Block klar verfehlt oder übertroffen wurde (Vorschlag, nicht automatisch).
- Bei einer Neuerstellung bleiben bestätigte Blöcke erhalten; der neue Plan beginnt nach dem letzten bestätigten Block.
- **Input:** Ziel, Verfügbarkeit, pro Person eine Zusammenfassung der **letzten 6 Monate** aus Strava (Wochenumfang, längster Lauf, Pace @ Zone 2, Best Efforts, andere Sportarten als Belastung), Freitext zu Einschränkungen.
- **Output (JSON):** Liste der Blöcke mit Start/Ende, Fokus, Leistungszielen, Kurzbegründung.

### 4.2 Blockplaner (Opus)
- **Auslöser:** Beim Anlegen des Ziels für Block 1; danach automatisch **2–3 Tage vor Blockende** für den nächsten Block.
- **Input:** Makroplan, Fokus des neuen Blocks, deterministische Auswertung des alten Blocks pro Person (Erfüllungsquote, Umfang Soll/Ist, Pace-@-Zone-Trend, Testergebnis), andere Belastungen, Verfügbarkeit, Freitext.
- **Output (JSON):** Einheiten mit Struktur, Ziel-HF-Zone, Pace-Zielen pro Person, Solo-Extras, Testlauf. Den HF-Bereich pro Person leitet der Code aus Zielzone und den individuellen Zonen ab, so bleiben die Werte bei geänderten Zonen aktuell.
- Ergebnis ist ein **Entwurf**. Er wird erst nach Bestätigung in der App aktiv und in den Kalender geschrieben.

### 4.3 Chat (Claude Sonnet 5.5, Effort low)
- Für kleine Anpassungen: „Einheit auf Donnerstag“, „Woche 20 % weniger, erkältet“, „Hannah krank bis Mittwoch“, „Intervall durch lockeren Lauf ersetzen“.
- Arbeitet per Tool-Use **nur auf Einheiten des aktuellen Blocks** (verschieben, ändern, streichen – für beide oder eine Person).
- Jede Änderung wird als **Vorschau** angezeigt und erst nach Klick übernommen. Danach erfolgt der Kalender-Sync.
- Größere Umplanungen laufen nicht über den Chat, sondern über den Blockplaner.
- Änderungen erfolgen **an der bestehenden Einheit** (gleiche ID), nie durch Löschen und Neuanlegen. So wird der zugehörige Kalendertermin aktualisiert statt dupliziert.
- Chat-Verlauf wird gespeichert (gemeinsam, mit Absender-Profil).
- Technik: Messages-API mit eigenem Tool-Loop und einem Tool `propose_changes` (move, update, skip, add). Claude bekommt bei jeder Nachricht den aktuellen Stand (Einheiten bestätigter Blöcke ab 14 Tage zurück, mit IDs und Ergebnissen); der Verlauf wird als reiner Text übergeben. Ein neuer Vorschlag ersetzt einen offenen älteren; beim Übernehmen wird erneut gegen den aktuellen Plan geprüft.

## 5. Strava-Integration

- **Eine gemeinsame Strava-API-App (Frederik).** Eine eigene App braucht seit Juni 2026 ein Strava-Abo, das Autorisieren einer fremden App nicht. Hannah verbindet sich deshalb mit Frederiks App (Athletenlimit der App auf mindestens 2 erhöhen, bis 10 ohne Prüfung). Optional kann jedes Profil eigene Zugangsdaten in `.env` bekommen. Profile auf derselben App teilen sich deren Rate-Limit.
- OAuth-Callback-Domain: Tailscale-Hostname (`<pi>.<tailnet>.ts.net`).
- Scopes: `read`, `activity:read_all`, `profile:read_all`.
- **Sync:** Polling alle 15 min (APScheduler) + manueller Sync-Button. Kein Webhook (Pi ist nicht öffentlich erreichbar). Pro Durchlauf max. 80 Requests je Strava-App; offene Details werden im nächsten Durchlauf fortgesetzt.
- **Initialer Import:** letzte 6 Monate inkl. Streams, gedrosselt gemäß Rate-Limit (100 Requests / 15 min, 1000 / Tag pro App).
- Pro Aktivität gespeichert: Metadaten (Typ, Start, Distanz, Bewegungszeit, Höhenmeter, Ø-HF). Nur bei Läufen zusätzlich Best Efforts und Streams (`time`, `heartrate`, `velocity_smooth`, `moving`, `distance`, zlib-komprimiert).
- HF-Zonen werden beim ersten Verbinden aus Strava übernommen, sofern noch keine eingetragen sind.
- **Alle Sportarten** werden importiert. Läufe gehen in den Soll/Ist-Vergleich, alle anderen (Rolle, Handball, Gym, …) nur als Belastung in die Planung und in die Wochenübersicht.

## 6. Soll/Ist-Abgleich (deterministisch)

### 6.1 Zuordnung
- Automatisch: Lauf-Aktivität am selben Tag (Datum der Einheit, ggf. nach Verschiebung) → geplante Einheit. Mehrere am selben Tag: Paare mit der ähnlichsten Distanz.
- Einheiten lassen sich in der App auf einen anderen Tag im selben Block verschieben.
- Mehrere Kandidaten oder keine Einheit an dem Tag → manuelle Zuordnung in der App.
- Ungeplante Läufe zählen als **Extra** ins Wochenvolumen.

### 6.2 Bewertung pro Person und Einheit
- **Erfüllt**, wenn ≥ 90 % der Soll-Distanz bzw. -Dauer **und** ≥ 80 % Qualität erreicht sind (Schwellen konfigurierbar). Qualität je Typ:
  - locker / lang / Regeneration: Anteil der Zeit **bis zur Obergrenze** der Zielzone (langsamer ist kein Fehler).
  - Intervalle / Tempo: Zeit im Pace-Fenster (±10 s/km) im Verhältnis zur geplanten Belastungszeit; ohne Pace-Ziel Zeit ab der Ziel-HF-Zone.
  - Test / Wettkampf: nur absolviert ja/nein.
- Ergebnisse werden nach jedem Strava-Sync, bei Zonen-/Schwellenänderung und bei manueller Korrektur neu berechnet; nur bestätigte Blöcke.
- Intervalle/Tempo: Pace der Belastungsabschnitte gegen den Ziel-Pace-Bereich.
- Status: `planned`, `done`, `partial`, `missed`, `skipped` (bewusst ausgelassen, z. B. krank).
- Ohne Aktion gilt eine vergangene Einheit pro Person als `missed`.

### 6.3 Kennzahlen
- **Pace @ Zone:** pro Person und Woche die Median-Pace in Zone 2 (optional 3/4). Die ersten 10 Minuten und Pausen (`moving = false`) werden ignoriert.
- **Wettkampf-Prognose:** Riegel-Formel (`T2 = T1 · (D2/D1)^1.06`) auf die Zieldistanz, aus Testläufen (ganze Aktivität, ≥ 3 km) und Strava-Bestzeiten ab 5 km. Pro Woche die beste Prognose der letzten 8 Wochen; Testläufe zusätzlich als Punkte.
- Block-Erfüllungsquote, Wochenumfang Soll/Ist.

## 7. Kalender-Sync (Google)

- **Ein geteilter Google-Kalender „Lauftraining“** in Frederiks Google-Konto, geteilt mit Hannah und mit einem **Service-Konto** der App (jeweils „Änderungen an Terminen vornehmen“). Kein OAuth-Login: vermeidet Domainprüfung, Warnseiten und ablaufende Tokens.
- Konfiguration: `GOOGLE_CALENDAR_ID` in `.env`, Schlüsseldatei unter `/data/google-service-account.json`.
- Apple: Google-Konto in der iOS-Kalender-App hinzufügen, dann funktioniert dort auch das Verschieben in beide Richtungen.
- **App → Kalender:** Ein ganztägiger Termin pro Einheit bestätigter Blöcke („Lauf: …“, Solo: „Lauf Frederik solo: …“), Beschreibung mit Struktur und Zielwerten pro Person. Keine Angaben zum Wettkampfziel. Aktualisiert wird nur bei geänderten Inhalten (Hash).
- **Kalender → App:** alle 15 min inkrementell über `syncToken`, sofort nach Bestätigen eines Blocks bzw. Verschieben in der App.
  - Termin verschoben → neues Datum der Einheit, Soll/Ist neu berechnet.
  - Termin gelöscht → Einheit `skipped` für alle, die sie noch nicht gelaufen sind; wird nicht neu angelegt.
  - Eigene Schreibvorgänge werden über das zuletzt geschriebene Datum erkannt und nicht als Verschiebung gewertet.
- **Keine Duplikate:** Jede Einheit merkt sich ihre Termin-ID; Änderungen an Inhalt, Datum oder Zielwerten aktualisieren denselben Termin. Vor einem Neuanlegen wird im Kalender nach einem vorhandenen Termin der Einheit gesucht.
- Ein neuer Blockentwurf wird in der App per Banner angezeigt (kein Kalendertermin).

## 8. UI

### 8.1 Designprinzipien
- Funktional, angelehnt an Trainingslogs: dichte Informationen, Zahlen im Vordergrund, tabellarische Ansichten.
- Neutrale Palette, Hell- und Dunkelmodus. **Farbe nur mit Bedeutung:** HF-Zonen, erfüllt/teilweise/verfehlt, Personen in Diagrammen.
- Systemschrift, Zahlen mit `font-variant-numeric: tabular-nums`.
- **Nicht:** Gradients, Emojis, Glassmorphism, „✨ AI“-Badges, Hero-Texte, Deko-Illustrationen.
- Eigene, schlichte Komponenten, keine schwere UI-Library.

### 8.2 Screens
**Start** (von oben nach unten):
1. **Heute:** Einheit mit Zielwerten des gewählten Profils. Nach dem Lauf Soll/Ist für beide.
2. **Diese Woche:** 7 Zeilen, je Tag die Einheit + Status pro Person, Umfang Soll/Ist (inkl. Extras und anderer Sportarten).
3. **Block-Fortschritt:** Block X/Y, Fokus, Erfüllungsquote pro Person.
4. **Fortschritt:**
   - Prognose über die Zeit vs. Ziellinie (beide Personen).
   - Pace @ Zone 2 pro Woche (Zone 3/4 umschaltbar, beide Personen, schneller = oben, mind. 10 min in der Zone pro Woche).
   - Diagramme: eigenes SVG, Legende + Direktbeschriftung, Fadenkreuz mit Tooltip, Tabellenansicht; Personenfarben validiert (CVD/Kontrast) für hell und dunkel.
5. Banner, wenn ein Blockentwurf auf Bestätigung wartet.

**Plan:** Makroplan (Blöcke als Zeitleiste), Blockdetail mit allen Einheiten, Blockentwurf bestätigen/verwerfen.

**Verlauf:** Aktivitätenliste pro Person, Detail mit Zuordnung (manuell änderbar) und Zonenverteilung.

**Chat:** Verlauf, Eingabe, Änderungsvorschläge mit „Übernehmen“/„Verwerfen“.

**Einstellungen:** Ziel, Verfügbarkeit, HF-Zonen pro Person, Freitext pro Person, Bewertungsschwellen, Strava verbinden (pro Profil), Google-Kalender verbinden, Sync-Status.

## 9. Datenmodell (Entwurf)

```
athlete          id, name, strava_athlete_id, strava_tokens, hr_zones (json),
                 constraints_text, solo_days (json)
goal             id, name, race_date, distance_m, target_time_s, is_active
availability     id, weekday, is_long_run, athlete_id (null = gemeinsam)
macro_plan       id, goal_id, created_at, model, raw_json, rationale, is_current
block            id, macro_plan_id, idx, start_date, end_date, focus, targets (json),
                 status (draft|active|done), review_text
session          id, block_id, date, type, title, structure (json), is_test,
                 status_shared, gcal_event_id, athlete_id (null = gemeinsam, sonst Solo-Extra)
session_target   session_id, athlete_id, hr_min, hr_max, pace_min_s_km, pace_max_s_km,
                 distance_m, duration_s
activity         id (strava), athlete_id, sport_type, start_time, distance_m,
                 moving_time_s, elevation_m, avg_hr, best_efforts (json), streams (json/blob)
session_result   session_id, athlete_id, activity_id, time_in_zone_pct, distance_pct,
                 status, is_manual
chat_message     id, athlete_id, role, content, created_at
plan_change      id, chat_message_id, payload (json), status (proposed|applied|rejected)
sync_state       key, value   (Strava last sync pro Athlet, Google syncToken, …)
```

## 10. Hintergrundjobs

| Job | Intervall |
|---|---|
| Strava-Sync (beide Profile) | alle 15 min + manuell |
| Abgleich neuer Aktivitäten | nach jedem Strava-Sync |
| Google-Kalender einlesen | alle 15 min |
| Status `missed` setzen | täglich nachts |
| Blockplaner auslösen | täglich prüfen: Blockende in ≤ 3 Tagen und kein Entwurf vorhanden |

## 11. Umsetzung in Etappen

1. **Grundgerüst:** FastAPI + SQLite + Svelte-PWA, Profile, Einstellungen, Docker Compose, Deployment auf dem Pi mit `tailscale serve`.
2. **Strava:** OAuth pro Profil, initialer Import (6 Monate inkl. Streams), Polling, Verlauf-Ansicht.
3. **Ziel & KI-Planung:** Ziel/Verfügbarkeit erfassen, 6-Monats-Zusammenfassung, Makroplaner, Blockplaner (Entwurf → Bestätigung), Plan-Ansichten.
4. **Soll/Ist:** Zuordnung, Bewertung, Start-Screen (Heute, Woche, Block).
5. **Google-Kalender:** Schreiben, Einlesen von Verschiebungen/Löschungen, Bestätigungstermin.
6. **Chat:** Tool-Use auf aktuellen Block, Vorschau/Übernehmen, Kalender-Sync.
7. **Fortschritt:** Wettkampf-Prognose und Pace-@-Zone-Diagramme.

## 12. Bewusst nicht im Umfang

- Login / Nutzerverwaltung, mehr als zwei Profile
- Strava-Webhooks, öffentlicher Zugang
- iCloud/CalDAV-Anbindung (läuft über das Google-Konto)
- Push-Benachrichtigungen
- Export auf Uhren (Garmin/Coros)
- Backup
- Kostenanzeige / Budgetlimit
- Erfassung von Aktivitäten, die nicht auf Strava landen (nur als Freitext)

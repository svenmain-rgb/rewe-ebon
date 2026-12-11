# REWE eBon für Home Assistant

Liest die REWE-Kassenbons (PDF aus den eBon-Mails der REWE-App) aus einem eigenen
Postfach, ordnet jeden Artikel einer Kategorie zu und zeigt die Ausgaben pro Monat,
Kategorie und Person im Dashboard.

## 1. Postfach vorbereiten

1. Neues Mailkonto anlegen (z. B. GMX, Web.de, Posteo, Gmail). IMAP muss aktiv sein.
   Bei Gmail, GMX und Web.de braucht ihr meist ein **App-Passwort** bzw. müsst
   „Zugriff über IMAP/POP3“ in den Einstellungen einschalten.
2. Beide richten in ihrem eigenen Mailprogramm eine **automatische Weiterleitung**
   für die REWE-eBon-Mails an dieses Konto ein (Filter auf den Absender der eBon-Mails
   bzw. Betreff „eBon“). Manuelles Weiterleiten geht auch, wichtig ist nur, dass das PDF
   als Anhang mitkommt.
3. Die **Absenderadresse der Weiterleitung** bestimmt die Person. Leitet Alex von
   `alex@…` weiter, zählt der Bon für Alex.

Wird derselbe Bon zweimal weitergeleitet, zählt er nur einmal (Markt, Kasse, Bon-Nr.
und Zeit sind die ID).

## 2. Integration installieren

1. **HACS:** *HACS → ⋮ → Benutzerdefinierte Repositories*, URL dieses Repos eintragen,
   Typ *Integration*. Dann „REWE eBon“ suchen, herunterladen.
   *Ohne HACS:* den Ordner `custom_components/rewe_ebon` nach
   `/config/custom_components/rewe_ebon` kopieren.
2. Home Assistant neu starten. Updates erscheinen danach automatisch unter
   *Einstellungen → Updates*.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → „REWE eBon“*.
   IMAP-Server (z. B. `imap.gmx.net`, `imap.web.de`, `imap.gmail.com`), Port 993,
   Benutzername, Passwort, Ordner `INBOX`.
4. Optional: Wenn ihr getrennte Weiterleitungen habt und pro Person auswerten wollt, bei der
   Integration auf **Konfigurieren** klicken und die Personen eintragen, eine Zeile pro
   Adresse (ohne Eintrag gibt es keine Personen-Sensoren):

   ```
   alex@example.de = Alex
   kim@example.de = Kim
   ```

Abgerufen wird alle 15 Minuten (einstellbar). Sofort geht es mit dem Dienst
`rewe_ebon.abrufen`.

## 3. Sensoren

| Entity | Inhalt |
|---|---|
| `sensor.rewe_ausgaben_monat` | Summe aktueller Monat, Attribute `kategorien`, `personen` |
| `sensor.rewe_ausgaben_vormonat` | Summe letzter Monat |
| `sensor.rewe_ausgaben_jahr` | Summe laufendes Jahr |
| `sensor.rewe_durchschnitt_monat` | Ø der abgeschlossenen Monate (max. 12) |
| `sensor.rewe_einkaeufe_monat` | Anzahl Bons diesen Monat |
| `sensor.rewe_letzter_einkauf` | Betrag, Attribute: Zeitpunkt, Markt, Person, Artikelliste |
| `sensor.rewe_monatsuebersicht` | Attribut `monate` (13 Monate mit Kategorien/Personen), `top_produkte` |
| `sensor.rewe_unkategorisiert` | Produkte, die in *Sonstiges* landen |
| `sensor.rewe_kategorie_<name>` | aktueller Monat je Kategorie, z. B. `sensor.rewe_kategorie_obst_gemuese` |
| `sensor.rewe_person_<name>` | aktueller Monat je Person, z. B. `sensor.rewe_person_alex` |

Dazu kommen **Langzeitstatistiken**, die auch nachgetragene alte Bons im richtigen Monat
zeigen: `rewe_ebon:gesamt`, `rewe_ebon:kategorie_<name>`, `rewe_ebon:person_<name>`.
Umlaute werden in IDs zu ae/oe/ue, Sonderzeichen zu `_`.

## 4. Dashboard

* `dashboard/rewe_dashboard.yaml`: komplette Ansicht nur mit Bordmitteln (Kacheln,
  Statistik-Balken pro Monat, Kategorie-Tabelle, letzter Bon, Top-Produkte).
  *Dashboard → Bearbeiten → ⋮ → Raw-Konfigurationseditor*. Personennamen anpassen.
* `dashboard/rewe_apexcharts_karten.yaml`: optional, braucht **apexcharts-card** aus
  HACS. Donut für die Kategorien diesen Monat, gestapelte Monatsbalken und Personen.

## 5. Kategorien anpassen

Die eingebaute Stichwortliste deckt die üblichen REWE-Abkürzungen ab. Was nicht passt,
steht im Sensor *Nicht zugeordnete Produkte* (und in der Karte *Nicht zugeordnet*).

**In der Oberfläche (einfachster Weg):** Unterseite `dashboard/rewe_ansicht_zuordnen.yaml`
als zusätzliche Ansicht einfügen (Knopf „Produkte zuordnen“ auf der REWE-Ansicht öffnet sie).
Links Produkt wählen (nicht zugeordnete stehen oben), rechts Kategorie wählen oder neue
eintippen, **Zuordnen**. Gilt sofort auch für alle alten Bons. Dahinter stecken die
Entitäten `select.rewe_produkt`, `select.rewe_kategorie`, `text.rewe_neue_kategorie` und
`button.rewe_zuordnen`; alternativ geht die Aktion `rewe_ebon.produkt_zuordnen`.

**Per Datei (für viele Regeln oder Stichwörter):**

1. `rewe_ebon_kategorien.yaml` nach `/config/` kopieren und ergänzen (exakte
   Produktnamen und/oder Stichwörter, auch neue Kategorien).
2. Dienst `rewe_ebon.neu_kategorisieren` ausführen. Alle alten Bons werden neu
   zugeordnet. Neue Kategorien bekommen automatisch einen Sensor.

Rabatte auf dem Bon werden der Kategorie des Artikels darüber zugeordnet, Pfand und
Leergut landen in *Pfand*.

## 6. Alte Bons nachtragen

PDFs (z. B. aus der REWE-App exportiert) nach `/config/rewe_ebon_import/` legen und den
Dienst `rewe_ebon.ordner_importieren` mit `person: Alex` ausführen. Fehlimporte entfernt
ihr mit `rewe_ebon.bon_loeschen` (Bon-ID steht im Attribut `bon_id`).

## Hinweise

* Funktioniert mit allen Installationsarten (HAOS, Supervised, Container, Core).
  Benötigt das Python-Paket `pypdf`, das HA beim ersten Start selbst installiert.
* Die Bons liegen in `/config/.storage/rewe_ebon.<id>` und werden mit dem normalen
  HA-Backup gesichert.
* Getestet mit dem REWE-Markt-eBon-Layout (Stand Dezember 2026). Bons vom REWE
  Lieferservice oder anderen Händlern haben ein anderes Format und werden übersprungen
  (Warnung im Log).
* Tests: `pip install pytest-homeassistant-custom-component reportlab && pytest tests`

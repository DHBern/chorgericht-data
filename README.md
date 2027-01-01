# Berner Chorgerichtsmanuale (Daten, Lesungen, Viewer)

Prototyp der [Digital Humanities der Universität Bern](https://www.dh.unibe.ch/): 30 Bände der Manuale
des Berner Oberchorgerichts (Staatsarchiv des Kantons Bern, zwischen B III 458 und B III 666, 1544 bis 1751, mit Lücken),
5827 Aufnahmen aus der Transkribus-Sammlung 112481, maschinell neu gelesen, in Einträge gegliedert
und erschlossen. Aufbau und Viewer folgen den [Berner Turmbüchern](https://github.com/DHBern/turmbuecher-data).

Viewer: <https://dhbern.github.io/chorgericht-data/>

**Alles hier ist maschinell erzeugt und ungeprüft.** Es ist weder eine Edition noch Ground Truth.

## Stand (1. Januar 2027)

- 30 Bände, 5827 Aufnahmen (meist Doppelseiten), davon 5781 mit Text; 401'368 gelesene Zeilen.
- 20'929 Einträge, davon 20'871 mit Titel und Kurzregest (der Rest sind Titelblätter und sehr kurze Vermerke).
- 186'142 ausgezeichnete Personen, Orte, Organisationen und Daten; 63 % davon fanden beide Modelle gleich.
- 1462 Orte auf der Karte, mit 76 % der Ortsnennungen verknüpft.
- 264 Einträge sind mit 178 Einträgen der [Turmbücher](https://dhbern.github.io/turmbuecher-data/) zum selben Fall verbunden
  (391 Paare, `entries/gleiche_faelle.csv`), maschinell vorgeschlagen und von Claude Opus 5.6 gelesen, ungeprüft. Die Liste
  kommt aus [vernetzte-vormoderne](https://github.com/thodel/vernetzte-vormoderne/blob/main/docs/dasselbe.md); ändern sich die Nummern der Einträge, bricht der
  Bau ab: dann dort nachführen und `scripts/gleiche_faelle.py` laufen lassen.

## Wie die Daten entstehen

| Schritt | Skript | Ergebnis |
|---|---|---|
| Verzeichnis, PAGE XML und Bilder aus Transkribus holen | `ops/ingest_transkribus.py`, `ops/fetch_images.py` | lokal, nicht im Repo |
| Zeilen im Bild erkennen (kraken, Modell blla) | `ops/seg_kraken.py`, `scripts/geo.py` | lokal |
| Jede Seite neu lesen (Claude Opus 5.6) | `scripts/read_opus.py`, `scripts/run_opus.py`, `prompts/chorgericht_page_v1.md` | lokal |
| Lesung und Zeilenumrisse schreiben | `scripts/build_reading.py` | `readings/claude-opus-5-6.jsonl`, `readings/lines/`, `readings/pages.tsv` |
| Einträge abgrenzen, beschreiben, zusammenstellen (Claude Opus 5.6) | `scripts/entries.py segment`, `describe`, `build` | `entries/`, `regests/`, `readings/units.tsv`, `taxonomy/bandjahre.json` |
| Namen erkennen: Claude Opus 5.6 und [turmbuecher-ner-v1](https://huggingface.co/dh-unibe/turmbuecher-ner-v1) | `scripts/ner_opus.py`, `scripts/ner_flair.py` | `ner/` |
| Beide zusammenführen; Streitfälle sieht Opus ein zweites Mal an | `scripts/ner_merge.py cases`, `ask`, `build` | `entities/claude-opus-5-6.jsonl` |
| Namen je Eintrag, Orte (swisstopo), Register mit Normdaten | `scripts/ner_entries.py`, `scripts/places.py`, `scripts/register.py` | `entries/namen.jsonl`, `register/` |
| TEI und Daten des Viewers | `scripts/tei_export.py`, `scripts/build_site.py` | `site/data/` (erzeugt GitHub Actions) |

- Das Modell bekommt eine Übersicht der Seite, vergrösserte Ausschnitte und die Nummern der erkannten
  Zeilen, **nicht den Text aus Transkribus**. Jede gelesene Zeile hängt so an einer Stelle im Bild.
- Umrisse stehen in Zehntausendsteln der Bildbreite (`readings/lines/`), `spans` eines Eintrags sind
  Zeilen der Lesung, ab 0 gezählt.
- Claude Opus ist ein geschlossenes Modell von Anthropic. `turmbuecher-ner-v1` ist ein eigenes,
  an den Turmbüchern trainiertes Modell; an den Chorgerichtsmanualen ist es nicht gemessen.

## Was fehlt und was zu beachten ist

- **Ground Truth:** In Transkribus sind 127 Seiten als Ground Truth und 5 als fertig markiert. Ihr Text
  ging an kein Modell und ist hier nicht veröffentlicht; er dient nur zum Messen.
- **Zeichenfehler:** Gemessen an den 127 Ground-Truth-Seiten (Bände B III 556, 588, 603, 632, 666) weicht
  die Lesung zeilenweise im Mittel um 8,5 % der Zeichen ab (Median der Seiten 8,8 %, Gross-/Kleinschreibung, Zeichensetzung und
  Zeichenvarianten angeglichen). Für die Bände des 16. Jahrhunderts gibt es keine Messung.
- **Quer fotografiert:** B III 633 und B III 647. Die Aufnahmen wurden zum Lesen aufgerichtet
  (`ops/turn_upright.py`, Spalte `rot` in `readings/pages.tsv`); die Umrisse gelten für das veröffentlichte Bild.
- **Vokabular** (`taxonomy/delikte.json`): Gegenstände, Verfahren und Ausgang sind ein eigener,
  vorläufiger Entwurf, fachlich nicht abgenommen.
- **Jahre** eines Bandes sind aus den gelesenen Datumszeilen erschlossen, nicht aus dem Archivkatalog.
- **Einträge sind keine Fälle:** Eine Sache kann sich über mehrere Einträge ziehen.
- **Gleichnamige Orte:** «Niederried» heissen vier Orte; welcher gemeint ist, steht Eintrag für Eintrag mit Beleg in `taxonomy/orte_eintrag.tsv`
  (bis 1.1.2027 stand jedes bei Interlaken), offene Fälle bleiben ohne Ort. `taxonomy/kirchenbuecher.json` nennt die Orte, deren
  Kirchenbücher gelesen sind; das Ortsregister verweist darauf (Abgleich: `vv/pfarreien.py` in vernetzte-vormoderne).
- **Register:** Ein Eintrag ist eine Namensform, keine identifizierte Person; Verknüpfungen sind Vorschläge.
- **Bilder** liefert `tei.dh.unibe.ch` (`ops/nginx-chorgericht-images.conf`).

## Lizenz

CC BY-SA 4.0 für Lesungen, Erschliessung und Code (`LICENSE`).

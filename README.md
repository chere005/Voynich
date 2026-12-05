# Voynich manuscript workspace

A research workspace for the Voynich manuscript, Beinecke MS 408. Search and graph live SQLite data, select words on the Yale scans, compare transliteration systems, and compose with an EVA keyboard. The [research library](EXTERNALRESEARCH/) includes the source corpora used by the workspace, selected openly licensed research, and a catalog of additional publications.

[Open the hosted workspace](https://seancheren.com/voynich/). The workspace uses the SIL Open Font Licensed Fairfax EVA HD font.

## Open the workspace

For local use, double-click **Open Manuscript.command** on macOS or start the server from the repository root with Python 3.9 or newer.

```sh
python3 -m web
```

Open [the local workspace](http://127.0.0.1:8769/). Python’s standard library and the included data are sufficient for rankings and composition. All facsimile thumbnails and reading-size images work offline, both in the browser and in the NoteMind volume. The browser requests Yale’s original full-resolution images on demand.

## Explore the manuscript

| Workspace | What to do |
| --- | --- |
| Rankings | Choose a transliteration alphabet and edition. Switch among words, glyph units, and individual encoded characters. Search within the results or select a word to see its original transcription loci. |
| Compose | Type Basic EVA or use the glyph keyboard. The parser shows the glyph segmentation and the attested count for each word. |
| Context | Choose a word attested in Zandbergen–Landini 3b. Request words before and after it and optionally exclude the folio you started from. The synthesizer samples attested neighbors and cites loci for each step. The same parser validates the generated text. |
| Facsimile | Search the 213 scans by Yale label or IVTFF page ID. Select an image word or transcript token. Copy the folio’s ZL3b text, or download all 227 transcription surfaces as plain text or original IVTFF. [Text and alignment provenance](facsimile/TEXT.md) |
| Graphs | View neighbors, a word hypergraph, the full corpus hypergraph, or frequency across folios. Filter by Currier group or export CSV. |
| Convert | Round-trip Extended EVA into explicit units, apply archived transliteration rules with loss diagnostics, or read parallel editions of one shared source locus. |
| Language Research | Compare Latin, Hebrew, Italian, and Parsīg. Inspect historical specimens, read published evidence, and test patterns on real text. [Sources and methods](EXTERNALRESEARCH/languages/README.md) |
| Numbers | Inspect foliation, quire marks, and marginal sequences, then compare published numerical hypotheses. [Source ledger](EXTERNALRESEARCH/numbers/README.md) |

EVA is a transliteration convention, and the parser identifies transliterated word forms and conventional glyph units. The synthesizer recombines observed context on manuscript pages. Its output carries no proposed translation.

The full corpus hypergraph keeps every word and every eligible two- to five-word window in the selected scope. Identical ordered sequences share a count. The overview draws shared transitions once. Select a word or relation to trace its paths and inspect source examples. JSON includes every sequence and isolated word. The word-centered hypergraph groups windows by their shared members.

The spatial view follows the ordered-path convention in [WolframModelPlot](https://resources.wolframcloud.com/FunctionRepository/resources/WolframModelPlot/) and the Physics Project’s [spatial hypergraph gallery](https://www.wolframphysics.org/visual-gallery/downloads?i=0008-dark). The Wolfram script beside the JSON export renders a retained copy of that data locally with the official resource when Wolfram Engine is active.

## Use the databases directly

The files in [`data/`](data/) are regular SQLite databases for EVA, Currier, FSG, Voynich 101, STA, Slot, Cuva, and AAA. Cuva and AAA use published conversion rules to derive readings from Zandbergen–Landini 3b. Explicit edition selection keeps the counts for separate readings comparable. The source locus text, source line, transcriber, and folio metadata are stored separately from the normalized word occurrences and frequency results. The `editions` table records source file, hash, and coverage.

```sql
SELECT rank, value AS eva_word, count
FROM frequency
WHERE edition = 'ZL3b' AND kind = 'words'
ORDER BY rank, value
LIMIT 25;
```

```python
from voynich import Research

research = Research()
print(research.rankings("eva", "ZL3b", "glyphs", limit=10)["rows"])
result = research.context("daiin", exclude="f1r", before=4, after=4, seed=42)
print(result["generated"])
print(research.parse(result["generated"]))
```

`words` counts normalized word forms, `glyphs` counts units defined by each system, and `characters` exposes the encoded units used to calculate those counts. Ties share the first ordinal rank in their frequency group. Ranks and case apply within the selected edition and policy. Check the [research library](EXTERNALRESEARCH/) for other segmentations, comparable historical-language samples, scribal and Currier assignments, word and glyph coordinates, proposed layouts, and editions that have only a partial or unavailable corpus.

## Rebuild and audit

```sh
python3 -m voynich.build
python3 -m voynich.audit
python3 EXTERNALRESEARCH/verify-sources.py
python3 -m unittest discover -s tests -v
```

The build uses the pinned IVTFF inputs in `EXTERNALRESEARCH`. The independent audit recounts the archived source and compares every word, glyph, and character rank with SQLite. The [verification notes](data/README.md) explain the counting conventions. The [ranking audit](data/ranking-audit.json) preserves totals, top ranks, and full-table digests. It checks published locus, word, and STA character totals for six reference editions and reproduces the independently published ZL3b word and character counts under both of that release’s spacing policies.

The tests run against local data. The facsimile index comes from Yale’s original IIIF manifest. The embedded `.wm` is ready to open. Rebuilding its scan assets via `python3 tools/build_facsimile.py` uses Pillow and Yale’s IIIF server. See [facsimile provenance](facsimile/README.md) for coverage and image credits.

`tools/deploy-nfs.sh` builds the hosted edition from the committed source and publishes it at `/voynich/`.

## Offline NoteMind volume

[Voynich Manuscript — Beinecke MS 408.wm](<notes/Voynich Manuscript — Beinecke MS 408.wm>) contains the 213 scans in catalog order. Each image embeds a larger reading copy and is displayed at a smaller width in the document. Its adjacent Yale link opens the original catalog entry for that scan.

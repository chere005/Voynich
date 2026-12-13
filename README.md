# Voynich manuscript workspace

A reproducible corpus workspace for the Voynich manuscript, Beinecke MS 408. It builds SQLite databases from pinned, published transliterations, recounts every table from the source bytes, and checks the totals against independently published figures. A local or hosted browser reads those databases for rankings, concordance, word positions on the Yale scans, parallel readings, and notation conversion. A robustness report recomputes published statistics across every transliteration, alphabet, and spacing rule.

The workspace reports what the transliterations contain. It proposes no reading, language, or cipher.

[Open the hosted workspace](https://seancheren.com/voynich/). [Credits and licenses](NOTICE.md)

## Open the workspace

For local use, double-click **Open Manuscript.command** on macOS or start the server from the repository root with Python 3.9 or newer.

```sh
python3 -m web
```

Open [the local workspace](http://127.0.0.1:8769/). Python’s standard library and the included data are sufficient. All facsimile thumbnails and reading-size images work offline, both in the browser and in the NoteMind volume. The browser requests Yale’s original full-resolution images on demand.

## What it does

| Workspace | What to do |
| --- | --- |
| Corpus | Choose a transliteration alphabet and edition. Rank words, glyph units, or individual encoded characters. Filter the ranks, or select a word to see every occurrence with its locus and source line. Download any database. |
| Manuscript | Search the 213 scans by Yale label or IVTFF page ID. Open a scan in **Full screen** and toggle **Word boxes** and the **EVA sidebar** independently. Hide the sidebar to see facing pages when space permits. Select either page or a word on it before reopening the transcript. Hold Ctrl and scroll over a scan to zoom at the pointer. Copy the folio’s ZL3b text, or download all 227 transcription surfaces as plain text or original IVTFF. [Text and alignment provenance](facsimile/TEXT.md) |
| Graphs | Explore a [word hypergraph](https://seancheren.com/voynich/graph?mode=hypergraph) or the [full corpus hypergraph](https://seancheren.com/voynich/graph?mode=corpus) with Voynichese glyphs beside the transcription. Inspect immediate neighbors or compare word frequencies across folios. |
| Robustness | Compare seven published statistics across every large edition in every alphabet, on matched lines and under both spacing rules. See which ones move with the transcriber, the alphabet, or the spacing, and export the full table. |
| Agreement | See which STA-1 glyph distinctions seven transcribers reproduce, scored with κ on aligned lines. Choose a merge threshold to see the merged alphabet and how many aligned words then read the same. |
| Convert | Round-trip Extended EVA into explicit glyph units, apply the archived Bitrans rules with loss diagnostics, or read every archived edition of one locus side by side. |

EVA is a transliteration convention. Its letters label glyph shapes and carry no sound values. Counts depend on the edition, the segmentation, and the spacing policy, so every table names all three.

The word hypergraph groups consecutive runs of three to five words by their distinct members. It shows the seven most frequent groups with at least three distinct words containing the selected word. Choose a diamond to see the original word order and open the source scans. Switch between a 3D view and an ordered diagram.

The full corpus hypergraph keeps every readable word and counts ordered sequences of two to five words. Runs stop at locus boundaries, transcription breaks and excluded readings. Filter by folio or Currier group, trace a word, or select a relation for examples. Download the relations as CSV or the graph as JSON. The accompanying Wolfram script renders the JSON with Wolfram Engine.

## Use the databases directly

The files in [`data/`](data/) are regular SQLite databases for EVA, Currier, FSG, Voynich 101, STA, Slot, Cuva, and AAA. Cuva and AAA use published conversion rules to derive readings from Zandbergen–Landini 3b. Explicit edition selection keeps the counts for separate readings comparable. The source locus text, source line, transcriber, and folio metadata are stored separately from the normalized word occurrences and frequency results. The `editions` table records source file, hash, and coverage. [Tables and counting rules](data/README.md)

```sql
SELECT rank, value AS eva_word, count
FROM frequency
WHERE edition = 'ZL3b' AND kind = 'words'
ORDER BY rank, value
LIMIT 25;
```

```python
from voynich import Research
from voynich.graphs import word_graph

research = Research()
print(research.rankings("eva", "ZL3b", "glyphs", limit=10)["rows"])
print(research.occurrences("daiin", limit=3)["rows"])
print(word_graph(research, word="daiin", mode="neighbors", language="B")["after"])
```

`words` counts normalized word forms, `glyphs` counts units defined by each system, and `characters` exposes the encoded units used to calculate those counts. Ties share the first ordinal rank in their frequency group. Ranks and case apply within the selected edition and policy.

## Rebuild and audit

```sh
python3 -m voynich.build
python3 -m voynich.audit
python3 -m voynich.confusion --check
python3 -m voynich.robustness --check
python3 EXTERNALRESEARCH/verify-sources.py
python3 -m unittest discover -s tests -v
```

The build uses the pinned IVTFF inputs in [`EXTERNALRESEARCH`](EXTERNALRESEARCH/). The audit is a second implementation. It reads the archived source again, recounts every word, glyph, and character rank, and compares the result with SQLite. The [verification notes](data/README.md) explain the counting conventions. The [ranking audit](data/ranking-audit.json) preserves totals, top ranks, and full-table digests. It checks published locus, word, and STA character totals for six reference editions and reproduces the independently published ZL3b word and character counts under both of that release’s spacing policies.

The [glyph agreement report](data/confusion.json) aligns seven STA-1 transcriptions pairwise and scores each glyph distinction over the independent pairs. A test with its own parser and aligner recounts it from the archived sources. The [robustness report](data/robustness.json) recomputes seven published statistics for 27 editions in eight alphabets and for the seven transcriptions in the merged STA alphabet, so rebuild the agreement report first. Its baselines are seeded, so `--check` compares the recomputed report byte for byte. A test with its own parser recounts the unseeded numbers from the source bytes. The [verification notes](data/README.md#robustness-checks) define each statistic and name the claim it tests.

The tests run against local data. The facsimile index comes from Yale’s original IIIF manifest. The embedded `.wm` is ready to open. Rebuilding its scan assets via `python3 tools/build_facsimile.py` uses Pillow and Yale’s IIIF server. See [facsimile provenance](facsimile/README.md) for coverage and image credits.

The graphs and readings draw the same Voynichese outlines even when the browser blocks web fonts. Rebuild the transcription tables with `python3 tools/build_transcription_glyphs.py` and the outlines with `python3 tools/build_glyph_outlines.py`. Only the second command requires fontTools.

`tools/deploy-nfs.sh` builds the hosted edition from the committed source and publishes it at `/voynich/`.

## Sources and reading

[`EXTERNALRESEARCH`](EXTERNALRESEARCH/) holds only the inputs the build, the audit, and the viewer read, each with its origin, terms, and SHA-256 in the [source lock](EXTERNALRESEARCH/source-lock.json). Its [README](EXTERNALRESEARCH/README.md) also lists the published studies most relevant to corpus work on the manuscript.

## Offline NoteMind volume

[Voynich Manuscript — Beinecke MS 408.wm](<notes/Voynich Manuscript — Beinecke MS 408.wm>) contains the 213 scans in catalog order. Each image embeds a larger reading copy and is displayed at a smaller width in the document. Its adjacent Yale link opens the original catalog entry for that scan.

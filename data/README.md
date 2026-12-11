# Corpus and ranking verification

The SQLite library covers eight encodings and 57 edition or reader profiles. Each frequency table is tied to one dated source edition or a named interlinear reader. ZL3b is the default for EVA. Separate reader profiles keep competing versions of a line from inflating the counts. [Transliteration catalog and Table 9](https://www.voynich.nu/transcr.html)

| Database | Material |
| --- | --- |
| `eva.sqlite3` | Zandbergen–Landini, Takahashi, Voynichese.com, Reference Basic and Extended, and 18 Landini–Stolfi readers |
| `currier.sqlite3`, `fsg.sqlite3`, `v101.sqlite3` | The Currier–D’Imperio, Friedman Study Group, and Glen Claston source editions in their own encodings |
| `sta.sqlite3` | Nine published STA-1 editions and regularization levels |
| `slot.sqlite3` | Zattera’s Slot alphabet with concordance, majority, and individual reader profiles |
| `cuva.sqlite3`, `aaa.sqlite3` | ZL3b converted with the published Cuva and Analytical Alignment Alphabet rules. See [how these editions were derived](../EXTERNALRESEARCH/derive-alphabets.py). |

[Published STA editions](https://www.voynich.nu/extra/sta.html) · [Zattera’s Slot paper](https://ceur-ws.org/Vol-3313/paper10.pdf) · [Cuva definition](https://www.voynich.nu/extra/sp_analysis.html) · [AAA definition](https://www.voynich.nu/extra/sta-aaa.html)

## How the counts work

- Periods and both drawing interruptions separate word groups. A comma marks a possible space, so the main rankings join across it and the audit reports the split count as a sensitivity check. Each bracketed alternative contributes its preferred reading. The archived notation and page metadata remain available in `loci`. [IVTFF format](https://www.voynich.nu/software/ivtt/IVTFF_format.pdf)
- A word counts if its characters are legible under that edition’s encoding. Readable parts of a damaged word still contribute to the glyph and character counts. Counts for the historical alphabets preserve case, digits, punctuation glyphs and high-ASCII escapes as their native encodings require.
- EVA characters count each atomic code. EVA glyphs group an explicit ligature or one of the six conventional joins `ch sh cth ckh cph cfh`. The alphabet leaves sequences such as `iin` segmented in this view. STA-1 counts its two-character codes as units. AAA reports individual strokes as characters and colon- or tilde-linked stroke groups as glyphs. Cuva’s unmapped EVA `c` and `h` are retained in raw text as residual characters, and the affected word groups are excluded from Cuva word rankings.
- Defined but unused signs appear with count zero where the published encoding supplies an inventory. Equal counts share a competition rank, and spelling orders rows within a tie.

## Results reproduced from the archived bytes

The separate audit reads the archived text again, checks every folio and locus key and source SHA-256, independently recounts and ranks every word, glyph and encoding character, and checks the word occurrence index against the same source. The [machine-readable report](ranking-audit.json) records sums, top rows and a fingerprint of the complete ordered table for every edition.

| Table 9 edition | Loci | Long words | STA units |
| --- | ---: | ---: | ---: |
| CD 2a | 2,196 | 16,258 | 65,167 |
| FG 2a | 4,060 | 33,332 | 135,568 |
| IT 2a | 5,215 | 37,919 | 155,292 |
| ZL 3b | 5,385 | 36,278 | 157,304 |
| GC 2a | 5,367 | 38,242 | 157,096 |
| RF 1b | 5,385 | 37,848 | 157,254 |

The literal CD file contains 16,260 groups, including two groups made entirely of three unknown signs. Omitting those two groups reproduces its published long-word total. Collapsing triples of unknown signs reproduces the published STA unit totals for CD, FG and IT. The literal unit totals for those files are 65,173, 135,640 and 155,352. The audit records both forms. The Slot concordance also reproduces the paper’s 31,317 readable tokens and 5,105 readable types when possible spaces are split. [Table 9](https://www.voynich.nu/transcr.html#table9) · [Slot paper §2](https://ceur-ws.org/Vol-3313/paper10.pdf)

For ZL3b the database ranks **daiin** first with **788** readable occurrences and **o** first with **25,619** glyph occurrences. The default 36,128 readable words come from 36,278 groups across 5,385 loci on 227 surfaces. Splitting all possible spaces raises the group count to 39,026. The Evidence Atlas publishes 36,272 joined and 39,020 split groups from the same source bytes. Its parser joins six `<~>` drawing interruptions, reduces extended codes to `?`, drops apostrophes, and flattens explicit ligatures. Applying that convention independently matches **every** Atlas word-count row and every U0 character-count row in both spacing modes. [Evidence Atlas data and reuse](https://simoneresearch.com/research/voynich/atlas/data/)

The coverage audit verifies the 21 archived IVTFF sources used to build these databases. [Sources](../EXTERNALRESEARCH/) lists their origins, terms, and hashes.

## Tables

Every database has the same four tables.

| Table | One row per | Columns |
| --- | --- | --- |
| `editions` | Source edition or reader profile | `id`, `label`, `source_url`, `source_file`, `source_sha256`, `header`, coverage and unit totals, `profile`, `is_default` |
| `loci` | Transcribed text item in one edition | `edition`, `folio`, `locus`, `transcriber`, `source_line`, `raw` (the IVTFF text as published), `metadata` (page variables such as Currier group `L` and hand `H`, as JSON) |
| `word_occurrences` | Word group in a locus | `locus_id`, `position`, `word` (normalized), `form` (as written, with alternatives), `certain`, `readable`, `break_before` (a drawing interrupts the line before this word) |
| `frequency` | Value in one edition and kind | `edition`, `kind` (`words`, `glyphs`, or `characters`), `value`, `count`, `rank` |

## Query and rebuild

```sql
SELECT rank, value AS word, count
FROM frequency
WHERE edition = 'ZL3b' AND kind = 'words'
ORDER BY rank, value
LIMIT 20;
```

```sql
SELECT l.folio, l.locus, w.position, w.certain, l.raw
FROM word_occurrences AS w
JOIN loci AS l ON l.id = w.locus_id
WHERE l.edition = 'ZL3b' AND w.readable = 1 AND w.word = 'daiin'
ORDER BY w.locus_id, w.position;
```

```sql
-- Occurrences per Currier group
SELECT json_extract(l.metadata, '$.L') AS currier, COUNT(*) AS occurrences
FROM word_occurrences AS w
JOIN loci AS l ON l.id = w.locus_id
WHERE l.edition = 'ZL3b' AND w.readable = 1 AND w.word = 'qokeedy'
GROUP BY currier;
```

```sh
python3 -m voynich.build
python3 -m voynich.audit --report data/ranking-audit.json
python3 -m unittest discover -s tests
```

## Query in Python

```python
from voynich import Research
from voynich.graphs import word_graph

research = Research()
ranks = research.rankings("eva", "ZL3b", "words", limit=20)
lines = research.occurrences("daiin", limit=25)
after = word_graph(research, word="daiin", mode="neighbors")["after"]
by_folio = word_graph(research, word="qokeedy", compare="chedy", mode="folios")["folios"]
```

`rankings` and `occurrences` page through the same tables the browser shows. `word_graph` counts the words directly before and after a word within one locus, never across a drawing interruption, or reports a word’s count and rate per 1,000 readable words on every folio. Both accept a Currier group and can exclude uncertain readings.

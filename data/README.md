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

## Robustness checks

`python3 -m voynich.robustness` recomputes seven published statistics for every edition with at least 10,000 readable words. That is 27 editions in eight alphabets. The seven reference transcriptions are also recomputed in the merged STA alphabet from the [glyph agreement report](#glyph-agreement). Each runs on three sets of lines and under both spacing rules, 204 cases in all. `--check` recomputes the [report](robustness.json) and compares the bytes. A [separate recount](../tests/test_robustness_recount.py) with its own parser reproduces the unseeded numbers for ZL 3b and Takahashi from the archived source.

| Lines | Meaning |
| --- | --- |
| `all` | The whole edition |
| `shared` | The 2,185 lines present in all seven transcriptions: ZL 3b, RF 1b, IT 2a, VT 0e, GC 2a, FG 2a and CD 2a |
| `rk_b` | The 43 Biological and Stars pages that Reddy and Knight analysed |

| Statistic | Definition | Published claim |
| --- | --- | --- |
| `entropy` | Conditional entropy of a character, or a glyph, given the one before it, with the word break counted as a sign | Voynichese has 1.91 to 2.56 bits against 2.77 to 6.14 for 311 language samples, and the gap does not come from the transcription system. [Lindemann & Bowern 2020](https://arxiv.org/abs/2010.14697), §4.3, §4.4 and §4.7 |
| `word_length` | Mean, variance and skewness of the length of distinct words, and the total variation distance from a binomial fitted by moments | Word lengths follow a narrow binomial distribution. [Reddy & Knight 2011](https://aclanthology.org/W11-1511/), §4.1 |
| `zipf` | Unigram word entropy, the share of words occurring once, and the least-squares slope of log frequency on log rank over the 1,000 most frequent words | Word frequencies follow Zipf’s law, and word entropy is 9.666 bits on the `rk_b` pages. Reddy & Knight, §4.1 |
| `adjacent` | Identical neighbouring words, against the count expected when the words of each line are shuffled | Sequences of repeated words occur. Reddy & Knight, §5.1 |
| `repeats` | Share of two- and three-word sequences that occur more than once, against 20 seeded shuffles within lines | Repeated word bigrams and trigrams are very few. Reddy & Knight, §5.1 |
| `currier` | Jensen–Shannon divergence between the pooled A pages and the pooled B pages, for words and for glyphs, against 200 seeded reassignments of the page labels | The text is in two “languages”, A and B. Currier 1976 |
| `line_edges` | Divergence between the first glyph of line-initial words and of all other words, and between last glyphs at line ends, against 200 seeded random choices of the edge word | The line is a functional unit. Currier 1976. Reddy & Knight, §6.2 |

A word that contains an unreadable sign is excluded, and no pair or sequence spans one. For a line of n words in which a word occurs c times, a shuffle is expected to place c(c − 1)/n identical neighbours.

The committed report shows:

- The Takahashi reading reproduces Reddy and Knight’s corpus: 225 pages and 37,919 word groups, 43 pages and 17,597 groups in the Biological and Stars sections, and their word entropy of 9.666 bits. It has 3,924 distinct groups on those pages where they report 3,920.
- Character entropy is below 2.77 bits in all 204 cases, from 1.72 to 2.61. The low entropy does not depend on the transliteration.
- The A–B divergence and both line-edge divergences exceed every random baseline in every case.
- On the 43 pages, word entropy runs from 9.51 bits in FG 2a to 10.25 in GC 2a among the editions that cover them. Reddy and Knight’s comparison values for Arabic (9.645) and English (10.07) both fall inside that range.
- Word-length skewness runs from −0.05 to 0.65. Splitting possible spaces moves ZL 3b from 0.49 to 0.05, so the symmetric shape depends on the transcriber and the spacing rule.
- Adjacent repeats are at or below the shuffled count in 39 of 204 cases and never more than 14 percent above it.
- Repeated two-word sequences occur 1.18 to 1.47 times as often as in shuffled lines.
- In the merged STA alphabet the seven transcriptions differ less. Character entropy runs from 2.34 to 2.39 bits instead of 2.34 to 2.53, and word entropy from 9.71 to 10.05 instead of 9.71 to 10.32. Repeated three-word sequences spread wider, from 3.71 to 4.58 times the shuffled rate instead of 3.84 to 4.43.

The transcriptions are not independent. VT 0e derives from Takahashi, and later transcribers consulted earlier ones. The entropy threshold is the lowest language sample in Lindemann and Bowern’s corpus, and their text preparation may differ from the one used here.

## Glyph agreement

`python3 -m voynich.confusion` measures which STA-1 glyph distinctions the seven reference transcriptions reproduce on the 2,185 lines they share. `--check` recomputes the [report](confusion.json) and compares the bytes. A [separate recount](../tests/test_confusion_recount.py) with its own parser and aligner reproduces every pair, distinction and merged alphabet from the archived IVTFF files.

- Each line becomes a sequence of STA-1 codes and space marks. Inline comments and paragraph markers are dropped, each bracketed alternative contributes its first reading, both drawing interruptions count as a space, and the uncertain space `,` stays a separate mark.
- Each of the 21 pairs of transcriptions is aligned line by line with unit-cost Needleman–Wunsch: a match costs 0, a substitution or a gap 1. Among equal-cost alignments the traceback from the line end takes a substitution first, then a gap in the second transcription, then a gap in the first. The alignment assumes nothing about glyph families.
- RF 1b and VT 0e repeat other readings, so their pairs are reported but held out of the pooled counts. RF 1b was generated by aligning ZL 3b and GC 2a. VT 0e derives from Takahashi and agrees with IT 2a on every aligned glyph, and IT 2a stands for that reading.
- For glyphs a and b, with C(a,a), C(b,b) and C(a,b) aligned positions pooled over the 10 pairs among ZL 3b, IT 2a, GC 2a, FG 2a and CD 2a: N = C(a,a) + C(b,b) + C(a,b), s = C(a,b)/N, p = (2C(a,a) + C(a,b))/2N and κ = 1 − s/(2p(1 − p)).
- A distinction needs at least 100 aligned occurrences of its rarer glyph, the smaller of 2C(a,a) + C(a,b) and 2C(b,b) + C(a,b). Rarer distinctions are reported as too rare to tell and never merged.
- A merged alphabet takes the distinctions with enough evidence from the lowest κ up, ties in STA code order. Each one below the threshold joins the groups of its two glyphs, unless the joined group would hold a distinction at or above the threshold. Distinctions too rare to tell neither join nor block. Each group is named by its most frequent member. Because weak pairs come in ascending κ, a glyph at chance with two groups joins the one it scores lower against. The robustness report uses κ < 0.2.
- Identical words compares aligned word pairs cut where both transcriptions place a space. A pair containing an unreadable sign is skipped.

| Merge | Pairs merged | Kept apart | Glyph types | Identical words |
| --- | ---: | ---: | ---: | ---: |
| None | 0 | 0 | 233 | 78.7% |
| κ < 0 | 16 | 1 | 217 | 84.7% |
| κ < 0.2 | 19 | 1 | 214 | 85.3% |
| κ < 0.4 | 20 | 1 | 213 | 85.3% |
| κ < 0.6 | 22 | 1 | 211 | 85.5% |
| κ < 0.8 | 22 | 1 | 211 | 85.5% |

The committed report shows:

- Glyph agreement between independent transcribers runs from 91.8% (GC 2a with FG 2a) to 98.5% (ZL 3b with IT 2a). 74% of pooled disagreements keep the STA family letter, as Zandbergen observed on one line. [STA](https://www.voynich.nu/extra/sta.html)
- The common distinctions are reproduced. EVA o against a has the most swaps, 2,138, and κ 0.97. k against t has 0.97, ch against sh 0.98, r against s 0.94, p against f 0.92, in against iin 0.83 and m against g 0.53.
- Every distinction below κ 0.2 involves a variant GC 2a writes. 13 of the 19 merges at κ < 0.2 are also merges in Zandbergen’s reduced alphabet STA1R. Variants only GC 2a writes among the independent transcriptions score below 0: ee against {ee} has 3,211 swaps and κ −0.14.
- ZL 3b and GC 2a both write d and @152;. Pooled κ is −0.04 over 4,554 swaps, and ZL 3b against GC 2a alone gives −0.10.
- Pooled over 10 pairs, 135,379 spaces agree, 10,272 face no space and 3,330 are certain against uncertain. The certain–uncertain distinction has κ 0.13.
- o and a never share a group. @221; scores just below 0 against both and joins a, the lower, so o against @221; is kept apart at every threshold.
- c joins e at κ < 0.4. {cthh} joins e and g joins m at κ < 0.6.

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

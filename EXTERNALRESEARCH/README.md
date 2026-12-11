# Voynich manuscript sources

This folder holds the inputs the build, the audit, and the viewer read. Nothing else is archived here. The [source lock](source-lock.json) records each file’s published origin, license terms, byte length, and SHA-256.

| Material | Used for | Source and terms |
| --- | --- | --- |
| `corpora/ivtff/` | The 21 IVTFF editions behind the eight databases | René Zandbergen and the credited transcribers. The published canonical files are CC0. Cuva and AAA derive from ZL3b using the published Bitrans rules. [Transliteration inventory](https://www.voynich.nu/transcr.html) · [Source reuse terms](https://www.voynich.nu/roadmap.html#lic) |
| `corpora/ivtff/Interlinear_slot_ivtff_1.5.txt` | The Slot database | Michele Zattera’s Slot transcription of Jorge Stolfi’s interlinear. The code is GPL-3.0. [Data notice](specifications/slot-data-notice.txt) · [Code license](specifications/slot-code-license.txt) |
| `specifications/` | Conversion rules, the Cuva and AAA derivations, and the glyph crosswalk | René Zandbergen’s Bitrans tables and program, and Zattera’s Slot alphabet table. [Bitrans rules](https://www.voynich.nu/software/bitrans/bitfiles.zip) · [v4j](https://github.com/mzattera/v4j) |
| `datasets/simone-explorer-v1.zip` | Preferred Yale canvas per folio and word boxes on the scans | Jonathan Simone, *Voynich Explorer*, data v1, decomposition v1.3.1, with Ryan Allen’s glyph map. [Source and attribution](https://simoneresearch.com/research/voynich/explorer/data/) · [Glyph map](https://ryanallen.com/voynich/glyph-map.html) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `datasets/simone-glyph-word-counts-v1.zip` | Independent benchmark for the ZL3b word and character counts | Jonathan Simone, CC0. [Evidence Atlas data](https://simoneresearch.com/research/voynich/atlas/data/) |
| `fonts/voynich-unicode.zip` | Glyph lookup tables for EVA and v101 | Rebecca Bettencourt’s Fairfax EVA HD, SIL OFL 1.1. [Typeface source](https://www.kreativekorp.com/software/fonts/voynich/) · [Font license](../web/static/voynich-font-license.txt) |

The manuscript images come from the Beinecke Rare Book and Manuscript Library, Yale University. [Facsimile provenance](../facsimile/README.md)

Run `python3 EXTERNALRESEARCH/verify-sources.py` from the project root to check the archived inputs and reference counts. `python3 EXTERNALRESEARCH/derive-alphabets.py` reproduces the Cuva and AAA IVTFF inputs using Bitrans and the archived rules.

## Reading list

Published work that bears directly on corpus study of the manuscript. Each link goes to the publisher. None of it is redistributed here.

### Transliteration and notation

- René Zandbergen, [transliteration register and Table 9](https://www.voynich.nu/transcr.html). The editions, alphabets, and published totals this workspace reproduces.
- René Zandbergen, [IVTFF format specification](https://www.voynich.nu/software/ivtt/IVTFF_format.pdf). Loci, uncertain spaces, alternative readings, and extended character codes.
- René Zandbergen, [STA-1](https://www.voynich.nu/extra/sta.html), [Cuva](https://www.voynich.nu/extra/sp_analysis.html), and [the Analytical Alignment Alphabet](https://www.voynich.nu/extra/sta-aaa.html).
- René Zandbergen, [keynote on transliteration](https://ceur-ws.org/Vol-3313/keynote1.pdf), Voynich 2022.
- Michele Zattera, [the Slot alphabet and word structure](https://ceur-ws.org/Vol-3313/paper10.pdf), Voynich 2022. The audit reproduces its token and type counts.

### The manuscript, its hands, and its structure

- Prescott Currier, [papers on the two “languages”](https://www.voynich.nu/extra/curr_main.html). The origin of the Currier A and B groups recorded in IVTFF page headers.
- Mary E. D’Imperio, [*The Voynich Manuscript: An Elegant Enigma*](https://www.govinfo.gov/content/pkg/GOVPUB-D-PURL-gpo58694/pdf/GOVPUB-D-PURL-gpo58694.pdf), 1978.
- Lisa Fagin Davis, [keynote on Voynich paleography](https://ceur-ws.org/Vol-3313/keynote2.pdf), Voynich 2022. The five scribal hands.
- Colin Layfield and Lisa Fagin Davis, [Singulion Structure and the Voynich Manuscript](https://doi.org/10.4000/16k0a), *Digital Medievalist* 19, 2026. Physical order of the leaves.

### Statistical and linguistic studies

- Sravana Reddy and Kevin Knight, [What We Know About the Voynich Manuscript](https://aclanthology.org/W11-1511/), 2011.
- Marcelo Montemurro and Damián Zanette, [keywords and co-occurrence patterns](https://doi.org/10.1371/journal.pone.0066344), *PLOS ONE*, 2013.
- Diego Amancio and colleagues, [statistical properties of unknown texts](https://doi.org/10.1371/journal.pone.0067310), *PLOS ONE*, 2013.
- Bradley Hauer and Grzegorz Kondrak, [Decoding Anagrammed Texts Written in an Unknown Language and Script](https://aclanthology.org/Q16-1006/), *TACL*, 2016.
- Luke Lindemann and Claire Bowern, [character entropy in modern and historical texts](https://arxiv.org/abs/2010.14697), 2020. A comparison corpus and method for historical-language controls.
- Claire Bowern and Luke Lindemann, [The Linguistics of the Voynich Manuscript](https://doi.org/10.1146/annurev-linguistics-011619-030613), *Annual Review of Linguistics*, 2021.
- Vladimír Matlach, Barbora Anna Janečková, and Daniel Dostál, [The Voynich manuscript: Symbol roles revisited](https://doi.org/10.1371/journal.pone.0260948), *PLOS ONE*, 2022.
- Claire Bowern and Daniel Gaskell, [cipher controls on known text](https://ceur-ws.org/Vol-3313/paper6.pdf), Voynich 2022.
- Michael Greshko, [the Naibbe cipher](https://doi.org/10.1080/01611194.2025.2566408), *Cryptologia*, 2025. A hand cipher that turns Latin or Italian into Voynich-like text, useful as a control.
- [Proceedings of the International Conference on the Voynich Manuscript 2022](https://ceur-ws.org/Vol-3313/).

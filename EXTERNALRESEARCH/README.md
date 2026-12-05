# Voynich manuscript research sources

This edition includes the sources used by the application and its rebuild, independent
research data, and selected openly licensed papers. The [source lock](source-lock.json)
records the published origins, license terms, and hashes of the archived inputs.
[Additional sources](upstream-sources.md) lists original editions, data, papers,
and alphabet references available from their publishers.

| Material | Source and terms |
| --- | --- |
| Manuscript and scan catalog | Beinecke Rare Book and Manuscript Library, Yale University, MS 408. [Yale Digital Collections](https://collections.library.yale.edu/catalog/2002046) · [Yale reuse policy](https://www.library.yale.edu/policies/reuse) |
| IVTFF readings | René Zandbergen and the credited transcribers. The published canonical files are CC0. Cuva and AAA derive from ZL3b using the published Bitrans rules. [Transliteration inventory](https://www.voynich.nu/transcr.html) · [Source reuse terms](https://www.voynich.nu/roadmap.html#lic) |
| Slot edition | Michele Zattera’s Slot transcription of Jorge Stolfi’s interlinear. The code is GPL-3.0. [Data notice](specifications/slot-data-notice.txt) · [Code license](specifications/slot-code-license.txt) |
| Canvas and word alignment | Jonathan Simone, *Voynich Explorer*, data v1, decomposition v1.3.1, with Ryan Allen’s glyph map. The app uses the published data to align preferred Yale canvases and show matching scan coordinates. Its separately published CC0 word and glyph counts serve as ranking benchmarks. [Source and attribution](https://simoneresearch.com/research/voynich/explorer/data/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Glyph map | Ryan Allen’s glyph map is independently credited. [Attribution and terms](source-lock.json) |
| Typeface and notation rules | Rebecca Bettencourt’s Fairfax EVA HD is distributed under SIL OFL 1.1. The glyph crosswalk uses its EVA and V101 maps, the Slot table, and René Zandbergen’s Bitrans tables. [Typeface source](https://www.kreativekorp.com/software/fonts/voynich/) · [Font license](../web/static/voynich-font-license.txt) |
| Comparative languages | Historical Latin, Hebrew, Italian, and Parsīg data, specimens, and references. [Language sources](languages/README.md) · [Parsīg sources and font notices](parsig/README.md) · [Numbers sources](numbers/README.md) |
| Published studies | The collection includes selected papers from Voynich 2022 and studies of keywords, co-occurrence and symbol roles. [Conference proceedings](https://ceur-ws.org/Vol-3313/) · [Paper citations and terms](source-lock.json) |

Run `python3 EXTERNALRESEARCH/verify-sources.py` from the project root to check
the archived inputs and reference counts. `python3 EXTERNALRESEARCH/derive-alphabets.py`
reproduces the Cuva and AAA IVTFF inputs using Bitrans and the archived rules.

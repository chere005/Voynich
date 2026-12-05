from collections import Counter
import json
from pathlib import Path
import unittest

from voynich import Research
from voynich.facsimile_text import corpus_text, page_text

ROOT = Path(__file__).resolve().parents[1]


class FacsimileTextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.research = Research()
        pages = json.loads((ROOT / "facsimile/pages.json").read_text())
        cls.scans = {page["id"]: page for page in pages}

    def test_archived_and_preferred_exports_cover_every_locus(self):
        source = ROOT / "EXTERNALRESEARCH/corpora/ivtff/ZL3b-n.txt"
        self.assertEqual(corpus_text(self.research, raw=True).encode("ascii"), source.read_bytes())
        plain = corpus_text(self.research)
        lines = [line for line in plain.splitlines() if "\t" in line]
        self.assertEqual(len(lines), 5385)
        self.assertEqual(len({line.split("\t", 1)[0] for line in lines}), 5385)
        self.assertEqual(plain.count("\n# ") + 1, 227)
        self.assertIn("fachys ykal ar ataiin", plain)
        self.assertIn("@132;", plain)

    def test_every_surface_on_its_exact_scan_preserves_locus_text(self):
        seen = set()
        stats = Counter()
        for scan in self.scans.values():
            result = page_text(self.research, scan)
            stats.update(result["totals"])
            stats["scans"] += bool(result["surfaces"])
            for surface in result["surfaces"]:
                self.assertNotIn(surface["folio"], seen)
                seen.add(surface["folio"])
        self.assertEqual(len(seen), 227)
        self.assertEqual(stats, {"scans": 204, "loci": 5385, "located": 37875, "default_boxes": 32731})

    def test_first_image_has_exact_coordinates_and_transcription_token(self):
        result = page_text(self.research, self.scans["1006076"])
        first_row = result["surfaces"][0]["loci"][0]
        self.assertEqual(result["scan"], {"id": "1006076", "width": 2972, "height": 3766})
        self.assertEqual(first_row["locus"], "f1r.1,@P0")
        self.assertEqual(first_row["tokens"][0]["word"], "fachys")
        match = first_row["matches"][0]
        self.assertEqual(match["word"], first_row["tokens"][0]["word"])
        self.assertEqual(match["box"], [541, 362, 791, 591])
        self.assertEqual(match["position"], first_row["tokens"][0]["position"])

    def test_foldout_preserves_text_without_fabricating_boxes(self):
        foldout = self.scans["1006231"]
        text = page_text(self.research, foldout)
        self.assertEqual(text["surfaces"][0]["folio"], "fRos")
        self.assertEqual(text["totals"], {"loci": 160, "located": 37, "default_boxes": 0})
        for wrong_scan in [{**foldout, "id": "1006076"}, {**foldout, "width": foldout["width"] + 1}]:
            unaligned = page_text(self.research, wrong_scan)
            self.assertEqual(unaligned["totals"], {"loci": 160, "located": 0, "default_boxes": 0})
        without_archive = page_text(self.research, foldout, ROOT / "unavailable-alignment.zip")
        self.assertEqual(without_archive["totals"], unaligned["totals"])


if __name__ == "__main__":
    unittest.main()

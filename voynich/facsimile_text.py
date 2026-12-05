"""Read the complete ZL3b transcription and attach source-backed canvas coordinates."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_ZL3B = _ROOT / "EXTERNALRESEARCH/corpora/ivtff/ZL3b-n.txt"
_EXPLORER = _ROOT / "EXTERNALRESEARCH/datasets/simone-explorer-v1.zip"
_EXTENDED_CODE = re.compile(r"@\d{3};")
_EDITION = "ZL3b"
_SOURCE = {
    "edition": _EDITION,
    "transcription": "Zandbergen–Landini 3b · Extended EVA",
    "transcription_url": "https://www.voynich.nu/data/ZL3b-n.txt",
    "alignment": "J. Simone, Voynich Explorer data v1 · decomposition 1.3.1, with Ryan Allen’s glyph map",
    "alignment_url": "https://simoneresearch.com/research/voynich/explorer/data/",
    "alignment_license": "https://creativecommons.org/licenses/by/4.0/",
}


def _loci(db, folios=None):
    sql = """
        SELECT l.locus, l.folio, l.raw, w.position, w.word, w.form, w.readable, w.certain
          FROM loci AS l
          LEFT JOIN word_occurrences AS w ON w.locus_id = l.id
         WHERE l.edition = ?
    """
    parameters = [_EDITION]
    if folios is not None:
        if not folios:
            return {}
        sql += " AND l.folio IN (" + ",".join("?" for _ in folios) + ")"
        parameters.extend(folios)
    sql += " ORDER BY l.source_line, w.position"

    surfaces = defaultdict(dict)
    for row in db.execute(sql, parameters):
        locus, folio, raw, position, word, form, readable, certain = row
        lines = surfaces[folio]
        if locus not in lines:
            lines[locus] = {"locus": locus, "raw": raw, "tokens": [], "matches": []}
        if position is not None:
            lines[locus]["tokens"].append({
                "position": position, "word": word, "form": form,
                "readable": bool(readable), "certain": bool(certain),
            })
    return {folio: list(lines.values()) for folio, lines in surfaces.items()}


@lru_cache(maxsize=48)
def _explorer_page(path, folio):
    try:
        with zipfile.ZipFile(path) as archive:
            return json.loads(archive.read(f"data/v1/folio/{folio}.json"))
    except (FileNotFoundError, KeyError, json.JSONDecodeError, zipfile.BadZipFile):
        return None


def _valid_box(box, width, height):
    if (isinstance(box, list) and len(box) == 4 and all(type(value) is int for value in box)
            and 0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
        return box
    return None


def _match_positions(tokens, groups):
    """Cross-reference positions only when the entire normalized sequence agrees."""
    normalized = [_EXTENDED_CODE.sub("?", token["word"]).replace("'", "") for token in tokens]
    readings = ["".join(word[3] or "" for word in parts) for parts in groups.values()]
    if normalized != readings:
        return {}
    return {key: token["position"] for key, token in zip(groups, tokens)}


def _layer(archive, folio, scan, loci):
    page = _explorer_page(archive, folio)
    width, height = scan["width"], scan["height"]
    if (not page or page["folio"] != folio or page["canvas"].rsplit("/", 1)[-1] != scan["id"]
            or (page["width"], page["height"]) != (width, height)):
        return None

    lines = {line["locus"].split(",", 1)[0]: line for line in loci}
    off_image = set(page.get("off_image_lines", ()))
    by_line = defaultdict(dict)
    for word in page["words"]:
        by_line[word[1]].setdefault(word[6], []).append(word)
    for line_index, groups in by_line.items():
        source_line = page["lines"][line_index][0]
        if source_line in off_image or source_line not in lines:
            continue
        line = lines[source_line]
        positions = _match_positions(line["tokens"], groups)
        for group, parts in groups.items():
            for word_id, _, full, zl, it, rf, _, tiers, safe, _ in parts:
                box = _valid_box(full, width, height)
                safe_box = _valid_box(safe, width, height)
                if box or safe_box:
                    line["matches"].append({
                        "id": word_id, "word": zl, "takahashi": it, "reference": rf,
                        "position": positions.get(group), "box": box,
                        "safe_box": safe_box, "tiers": tiers,
                    })
    return page["grade"]


def page_text(research, scan, archive=_EXPLORER):
    """Use the scan's exact canvas coordinate space while keeping unaligned loci copyable."""
    with closing(research._open("eva")) as db:
        readings = _loci(db, scan["folios"])
    surfaces = []
    for folio in scan["folios"]:
        loci = readings.get(folio, [])
        if not loci:
            continue
        grade = _layer(archive, folio, scan, loci)
        matches = [match for line in loci for match in line["matches"]]
        surfaces.append({"folio": folio, "grade": grade, "loci": loci,
                         "located": len(matches), "default_boxes": sum(bool(m["safe_box"]) for m in matches)})
    return {
        "scan": {key: scan[key] for key in ("id", "width", "height")},
        "source": _SOURCE,
        "surfaces": surfaces,
        "totals": {"loci": sum(len(s["loci"]) for s in surfaces),
                   "located": sum(s["located"] for s in surfaces),
                   "default_boxes": sum(s["default_boxes"] for s in surfaces)},
    }


def corpus_text(research, raw=False):
    """Export every locus in source order or return the unmodified canonical release."""
    with closing(research._open("eva")) as db:
        if raw:
            file = _ZL3B.read_bytes()
            expected = db.execute("SELECT source_sha256 FROM editions WHERE id = ?", (_EDITION,)).fetchone()
            if not expected or hashlib.sha256(file).hexdigest() != expected[0]:
                raise ValueError("The archived ZL3b release and the selected database differ.")
            return file.decode("ascii")
        surfaces = _loci(db)
    sections = []
    for folio, lines in surfaces.items():
        body = [f"# {folio}"]
        for line in lines:
            reading = " ".join(token["word"] for token in line["tokens"])
            body.append(f'{line["locus"]}\t{reading}')
        sections.append("\n".join(body))
    return "\n\n".join(sections) + "\n"

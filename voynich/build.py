"""Build reproducible, read-only research databases from local published corpora."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from .ivtff import BASIC_CHARACTERS, JOINS, UNKNOWN_CODES, is_basic_word, read_ivtff, tokenize, units
from .sources import ALPHABETS, DEFAULT_EDITION, EDITIONS

ROOT = Path(__file__).resolve().parent.parent

# STA1_def.pdf v1.03. Z1 and Z5 describe illegible text rather than visible signs.
STA_INVENTORY = frozenset("""
    A1 A2 A3 A4 Aa Ab Ac Ad Ae Af Ag Ah Ai Aj Ak Al Am An
    B1 B2 B3 B4 B5 B6 B7 B8 Ba Bb Bc Bd Be Bf Bg Bh Bi Bj
    C1 C2 Ca Cb Cc Cd Ce Cf Cg Ch Ci Cj Ck Cl Cm Cn Co Cp Cq
    D1 Da Db Dc
    E1 E2 E3 Ea Eb Ec Ed Ee Ef
    F1 F2 F3 F4 F5 Fa Fb Fc
    G1 G2 G3 G4 Ga Gb Gc Gd
    H1 H2 H3 Ha Hb Hc Hd
    J1 J2 Ja Jb Jc Jd
    K1 K2 K3 Ka Kb Kc Kd Ke Kf Kg Kh Ki Kj Kk Kl Km Kn
    L1 La Lb Lc Ld Le Lf Lg Lh Li Lj Lk Ll Lm Ln Lo Lp Lq Lr Ls Lt Lu
    M1 M2 M3 M4 M5 Ma Mb Mc Md Me
    N1 N2 Na Nb Nc Nd
    P1 P2 P3 P4 Pa Pb Pc Pd Pe Pf Pg Ph Pi Pj Pk Pl
    Q1 Q2 Qa Qb Qc Qd Qe Qf Qg Qh Qi Qj Qk Ql
    Ra Rb Rc Rd Re Rf Rg
    S1 S2 Sa Sb Sc Sd Se Sf Sg
    T1 T2 T3 T4 T5 T6 Ta Tb Tc Td Te Tf Tg Th Ti Tj Tk Tl Tm Tn To Tp Tq Tr Ts Tt
    U1 U2 U3 U4 U5 U6 U7 Ua Ub Uc Ud Ue Uf Ug Uh Ui Uj Uk Ul Um Un Uo Up
    V1 V2 Va Vb Vc Vd Ve
    W1 W2 Wa Wb Wc Wd We Wf Wg Wh Wi Wj Wk Wl Wm Wn Wo Wp Wq Wr
    X1 X2 Xa Xb Xc Xd Xe Xf Xg Xh Xi Xj Xk Xl Xm Xn Xo Xp
    Y8 Yd Yn Yp Ys Yx Yy Yz
""".split())

SCHEMA = """
PRAGMA user_version = 1;
PRAGMA foreign_keys = ON;
CREATE TABLE editions (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, source_url TEXT NOT NULL,
    source_file TEXT NOT NULL, source_sha256 TEXT NOT NULL, header TEXT NOT NULL,
    folios INTEGER NOT NULL, loci INTEGER NOT NULL, readings INTEGER NOT NULL,
    words INTEGER NOT NULL, glyphs INTEGER NOT NULL, characters INTEGER NOT NULL,
    unique_words INTEGER NOT NULL, unique_glyphs INTEGER NOT NULL,
    profile TEXT NOT NULL, is_default INTEGER NOT NULL
);
CREATE TABLE loci (
    id INTEGER PRIMARY KEY, edition TEXT NOT NULL REFERENCES editions(id),
    folio TEXT NOT NULL, locus TEXT NOT NULL, transcriber TEXT, source_line INTEGER NOT NULL,
    raw TEXT NOT NULL, metadata TEXT NOT NULL,
    UNIQUE(edition, locus, transcriber)
);
CREATE TABLE word_occurrences (
    locus_id INTEGER NOT NULL REFERENCES loci(id), position INTEGER NOT NULL,
    word TEXT NOT NULL, form TEXT NOT NULL, certain INTEGER NOT NULL, readable INTEGER NOT NULL,
    break_before INTEGER NOT NULL, PRIMARY KEY(locus_id, position)
) WITHOUT ROWID;
CREATE INDEX words_by_value ON word_occurrences(word, locus_id) WHERE readable = 1;
CREATE TABLE frequency (
    edition TEXT NOT NULL REFERENCES editions(id), kind TEXT NOT NULL,
    value TEXT NOT NULL, count INTEGER NOT NULL, rank INTEGER NOT NULL,
    PRIMARY KEY(edition, kind, value)
) WITHOUT ROWID;
CREATE INDEX frequency_by_rank ON frequency(edition, kind, rank, value);
CREATE TABLE context_evidence (
    locus_id INTEGER NOT NULL REFERENCES loci(id), folio TEXT NOT NULL,
    position INTEGER NOT NULL, first TEXT NOT NULL, second TEXT NOT NULL, third TEXT,
    PRIMARY KEY(locus_id, position)
) WITHOUT ROWID;
CREATE INDEX context_forward ON context_evidence(first, second, third);
CREATE INDEX context_backward ON context_evidence(second, first);
CREATE INDEX context_back_three ON context_evidence(third, second, first);
"""


def _inventories(alphabet):
    if alphabet == "eva":
        # Table 4 includes the 2025 additions and leaves 160, 173 and 205 unassigned.
        rare_codes = set(range(130, 217)) - {141, 142, 143, 144, 157, 158, 160, 173, 205}
        rare_codes.update((221, 222, 223, *range(240, 247)))
        rare = {f"@{number};" for number in rare_codes}
        basic = set(BASIC_CHARACTERS) | {"I"} | rare
        return {"characters": basic, "glyphs": basic | set(JOINS)}
    if alphabet == "aaa":
        with ZipFile(ROOT / "EXTERNALRESEARCH/specifications/bitfiles.zip") as archive:
            rules = archive.read("STA-aaa.bit").decode("ascii")
        assigned = re.findall(r"^[A-Z][a-z0-9]\s+([^\s]+)", rules, re.MULTILINE)
        glyphs, strokes = set(), set()
        for item in assigned:
            codes, components = units(item, "aaa")
            glyphs.update(codes)
            strokes.update(components)
        return {"glyphs": glyphs - set(UNKNOWN_CODES), "characters": strokes - set(UNKNOWN_CODES)}
    # Tables 6–7 v101 and Table 1 for the historical alphabets.
    v101_low = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNPQRSTUVWXYZ123456789!#$%^&*(\\|+"
    v101_rare = set(range(149, 256)) - {152, 157, 159, 160, 205}
    inventories = {
        "currier": set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789nv"),
        "fsg": set("ACDEFGHIKLMNOPRSTVYZ24678"),
        "v101": set(v101_low) | {f"@{number};" for number in v101_rare},
        "sta": STA_INVENTORY,
        "slot": set("oeEBCSyadiJUkKlrstTnqpPmfF"),
        "cuva": set("ABCDEFGHIJKLMNOPQRSTUVXYZ"),
    }
    assigned = inventories.get(alphabet, set())
    return {"characters": assigned, "glyphs": assigned}


def _frequency_rows(edition, counts):
    for kind, counter in counts.items():
        previous = None
        rank = 0
        for position, (value, count) in enumerate(sorted(counter.items(), key=lambda item: (-item[1], item[0])), 1):
            if count != previous:
                rank = position
                previous = count
            yield edition, kind, value, count, rank


def _context_rows(locus_id, folio, tokens):
    def eligible(token):
        return token.certain and is_basic_word(token.text) and "{" not in token.raw

    for position, first in enumerate(tokens[:-1]):
        second = tokens[position + 1]
        if not (eligible(first) and eligible(second)) or second.break_before:
            continue
        third = None
        if position + 2 < len(tokens):
            following = tokens[position + 2]
            if eligible(following) and not following.break_before:
                third = following.text
        yield locus_id, folio, position + 1, first.text, second.text, third


def _store_edition(db, source, payload, loci, profile=""):
    selected = [locus for locus in loci if not profile or locus.transcriber == profile]
    counts = {kind: Counter() for kind in ("words", "characters", "glyphs")}
    for kind, assigned in _inventories(source.alphabet).items():
        counts[kind].update(dict.fromkeys(assigned, 0))
    occurrences = []
    normalized_loci = []
    contexts = []
    first_id = db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM loci").fetchone()[0]
    for locus_id, locus in enumerate(selected, first_id):
        try:
            tokens = tokenize(locus.raw, source.alphabet, source.header, legacy=bool(profile))
        except ValueError as error:
            raise ValueError(f"{source.filename}:{locus.source_line} ({locus.id}): {error}") from error
        for position, token in enumerate(tokens, 1):
            if token.readable:
                counts["words"][token.text] += 1
            counts["glyphs"].update(value for value in token.glyphs if value not in UNKNOWN_CODES)
            counts["characters"].update(value for value in token.characters if value not in UNKNOWN_CODES)
            occurrences.append((locus_id, position, token.text, token.raw, token.certain, token.readable, token.break_before))
        if source.alphabet == "eva" and source.id == DEFAULT_EDITION:
            contexts.extend(_context_rows(locus_id, locus.folio, tokens))
        normalized_loci.append((locus_id, None, locus.folio, locus.id, locus.transcriber,
                                locus.source_line, locus.raw, json.dumps(locus.metadata, sort_keys=True)))

    edition = source.id + (f"-{profile}" if profile else "")
    profile_label = {"c": "concordance", "m": "majority"}.get(profile, f"reading {profile}")
    label = source.label + (f" · {profile_label}" if profile else "")
    db.execute("INSERT INTO editions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
        edition, label, source.url, source.filename, hashlib.sha256(payload).hexdigest(), source.header,
        len({locus.folio for locus in selected}), len({locus.id for locus in selected}), len(selected),
        sum(counts["words"].values()), sum(counts["glyphs"].values()), sum(counts["characters"].values()),
        len(counts["words"]), sum(count > 0 for count in counts["glyphs"].values()),
        profile, source.default and source.default_profile == profile,
    ))
    db.executemany("INSERT INTO loci VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   ((row[0], edition, *row[2:]) for row in normalized_loci))
    db.executemany("INSERT INTO word_occurrences VALUES (?, ?, ?, ?, ?, ?, ?)", occurrences)
    db.executemany("INSERT INTO frequency VALUES (?, ?, ?, ?, ?)", _frequency_rows(edition, counts))
    db.executemany("INSERT INTO context_evidence VALUES (?, ?, ?, ?, ?, ?)", contexts)


def build(source_dir: Path, output: Path) -> None:
    editions_by_alphabet = defaultdict(list)
    for edition in EDITIONS:
        editions_by_alphabet[edition.alphabet].append(edition)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".voynich-build-", dir=output) as work:
        stage = Path(work)
        for alphabet in ALPHABETS:
            path = stage / (alphabet + ".sqlite3")
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript(SCHEMA)
                for source in editions_by_alphabet[alphabet]:
                    payload = (source_dir / source.filename).read_bytes()
                    loci = read_ivtff(payload, source.header)
                    coverage = len({locus.folio for locus in loci}), len({locus.id for locus in loci})
                    if coverage != (source.folios, source.loci):
                        raise ValueError(f"{source.filename}: expected {(source.folios, source.loci)} coverage, got {coverage}")
                    profiles = sorted({locus.transcriber for locus in loci if locus.transcriber})
                    for profile in profiles or [""]:
                        _store_edition(db, source, payload, loci, profile)
                db.execute("ANALYZE")
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError(f"SQLite integrity check failed for {alphabet}")
        for path in stage.glob("*.sqlite3"):
            path.replace(output / path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "EXTERNALRESEARCH/corpora/ivtff")
    parser.add_argument("--output", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    build(args.source, args.output)


if __name__ == "__main__":
    main()

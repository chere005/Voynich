"""Source editions and published completeness checkpoints."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Edition:
    id: str
    alphabet: str
    label: str
    url_path: str
    header: str
    folios: int
    loci: int
    default: bool = False
    default_profile: str = ""
    external_url: str = ""

    @property
    def filename(self):
        return self.url_path.split("/")[-1]

    @property
    def url(self):
        return self.external_url or f"https://www.voynich.nu/data/{self.url_path}"


ALPHABETS = {
    "eva": "Extensible Voynich Alphabet",
    "currier": "Currier",
    "fsg": "Friedman Study Group",
    "v101": "Voynich 101",
    "sta": "Super Transliteration Alphabet",
    "slot": "Zattera Slot",
    "cuva": "Cuva · derived",
    "aaa": "Analytical Alignment Alphabet · derived",
}

EDITIONS = (
    Edition("ZL3b", "eva", "Zandbergen–Landini 3b", "ZL3b-n.txt", "Eva-", 227, 5385, True),
    Edition("IT2a", "eva", "Takahashi 2a (interlinear extraction)", "IT2a-n.txt", "EvaT", 225, 5215),
    Edition("VT0e", "eva", "Voynichese.com 0e", "VT0e-n.txt", "EvaT", 225, 5207),
    Edition("RF1b-e", "eva", "Reference 1b · Extended EVA", "RF1b-e.txt", "Eva-", 227, 5385),
    Edition("RF1b-er", "eva", "Reference 1b · Basic EVA", "RF1b-er.txt", "Eva-", 227, 5385),
    Edition("LSI0d", "eva", "Landini–Stolfi 0d", "beta/LSI_ivtff_0d.txt", "Eva-", 227, 5341),
    Edition("CD2a", "currier", "Currier–D’Imperio 2a", "CD2a-n.txt", "Curr", 131, 2196, True),
    Edition("FG2a", "fsg", "First Study Group 2a", "FG2a-n.txt", "FSG-", 202, 4060, True),
    Edition("GC2a", "v101", "Glen Claston 2a", "GC2a-n.txt", "v101", 226, 5367, True),
    Edition("RF1b", "sta", "Reference 1b", "sta/RF1b.txt", "STA1", 227, 5385, True),
    Edition("CD2a-0", "sta", "Currier–D’Imperio 2a · Level 0", "sta/CD2a_0.txt", "STA1", 131, 2196),
    Edition("CD2a-1", "sta", "Currier–D’Imperio 2a · Level 1", "sta/CD2a_1.txt", "STA1", 131, 2196),
    Edition("FG2a", "sta", "First Study Group 2a", "sta/FG2a.txt", "STA1", 202, 4060),
    Edition("IT2a", "sta", "Takahashi 2a", "sta/IT2a.txt", "STA1", 225, 5215),
    Edition("VT0e", "sta", "Voynichese.com 0e", "sta/VT0e.txt", "STA1", 225, 5207),
    Edition("ZL3b", "sta", "Zandbergen–Landini 3b", "sta/ZL3b.txt", "STA1", 227, 5385),
    Edition("GC2a-0", "sta", "Glen Claston 2a · Level 0", "sta/GC2a_0.txt", "STA1", 226, 5367),
    Edition("GC2a-1", "sta", "Glen Claston 2a · Level 1", "sta/GC2a_1.txt", "STA1", 226, 5367),
    Edition("Slot1.5", "slot", "Zattera / Landini–Stolfi 1.5", "Interlinear_slot_ivtff_1.5.txt", "Slot", 227, 5341,
            True, "c", "https://raw.githubusercontent.com/mzattera/v4j/f3387f112402c3f724d1264aae24c69336c7daca/"
            "eclipse/io.github.mzattera.v4j/src/main/resources/Transcriptions/Interlinear_slot_ivtff_1.5.txt"),
    Edition("ZL3b-Cuva", "cuva", "Zandbergen–Landini 3b · Cuva conversion", "CUVA_ZL3b.txt", "Cuva", 227, 5385,
            True, "", "https://www.voynich.nu/extra/sp_analysis.html"),
    Edition("ZL3b-AAA", "aaa", "Zandbergen–Landini 3b · AAA conversion", "AAA_ZL3b.txt", "aaa-", 227, 5385,
            True, "", "https://www.voynich.nu/extra/sta-aaa.html"),
)

REFERENCE = {
    "CD2a": (2196, 16258, 65167),
    "FG2a": (4060, 33332, 135568),
    "IT2a": (5215, 37919, 155292),
    "ZL3b": (5385, 36278, 157304),
    "GC2a-0": (5367, 38242, 157096),
    "RF1b": (5385, 37848, 157254),
}

DEFAULT_ALPHABET = "eva"
DEFAULT_EDITION = "ZL3b"

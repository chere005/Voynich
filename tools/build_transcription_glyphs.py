"""Build browser glyph lookups from the archived transcription and font tables."""

import json
import re
from pathlib import Path
from struct import unpack_from
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
RESEARCH = ROOT / 'EXTERNALRESEARCH'
STATIC = ROOT / 'web/static'
ESCAPE = re.compile(r'@[0-9]{3};|[^{}]')
EVA_HAND = frozenset("'abcdefghijklmnopqrstuvxyzAEFHIKOPSTY")
EVA_CONNECTORS = {letter.lower(): letter for letter in EVA_HAND if letter.isupper()}
EVA_JOINS = {'sh': 'Sh', 'ckh': 'cKh', 'cth': 'cTh', 'cph': 'cPh', 'cfh': 'cFh'}
EVA_GROUPS = re.compile(r'\{([^{}]+)\}|' + '|'.join(EVA_JOINS))
AAA_STROKE = re.compile('[a-z][0-9]')


def eva_display(value):
    """Apply the five implicit IVTT joins and explicit EVA ligatures."""
    def connect(match):
        if match[1] is None:
            return EVA_JOINS[match[0]]
        units = ESCAPE.findall(match[1])
        return ''.join(EVA_CONNECTORS.get(unit, unit) for unit in units[:-1]) + units[-1]

    return EVA_GROUPS.sub(connect, value)


def native_map(font, name):
    entries = {}
    for line in font.read(f'Mappings/{name}.TXT').decode('ascii').splitlines():
        if not line.startswith('0x'):
            continue
        code, target = (int(field, 16) for field in line.split()[:2])
        if 0xFF400 <= target <= 0xFF51F:
            key = chr(code) if code < 128 else f'@{code};'
            entries[key] = chr(target)
    return entries


def extended_hand(data):
    """Read Fairfax EVA HD’s Windows extended encoding."""
    def short(offset):
        return unpack_from('>H', data, offset)[0]

    def word(offset):
        return unpack_from('>I', data, offset)[0]

    offset = next(word(at + 8) for at in range(12, 12 + 16 * short(4), 16) if data[at:at + 4] == b'cmap')
    cmap = next(offset + word(at + 4) for at in range(offset + 4, offset + 4 + 8 * short(offset + 2), 8)
                if (short(at), short(at + 2)) == (3, 1))
    if short(cmap) != 4:
        raise ValueError('The EVA font Windows encoding is no longer a format 4 cmap.')
    count = short(cmap + 6) // 2
    ends = cmap + 14
    starts = ends + count * 2 + 2
    deltas = starts + count * 2
    ranges = deltas + count * 2
    extended = {}
    for code in range(128, 256):
        letter = bytes([code]).decode('cp1252', errors='ignore')
        # Browsers hide the soft hyphen. Keep the native private-use mapping for @173;.
        if not letter or letter.isspace() or letter == '\u00ad':
            continue
        point = ord(letter)
        for index in range(count):
            low, high = short(starts + index * 2), short(ends + index * 2)
            if not low <= point <= high:
                continue
            address = ranges + index * 2
            glyph_range = short(address)
            glyph = short(address + glyph_range + 2 * (point - low)) if glyph_range else point
            if glyph and (glyph + short(deltas + index * 2)) & 0xffff:
                extended[f'@{code};'] = letter
            break
    return extended


def rules(archive, name):
    rows = archive.read(name + '.bit').decode('ascii').splitlines()[4:]
    return dict(tuple(line.split()) for line in rows if line.strip())


def shapes(table, render):
    return {source: glyph for source, target in table.items() if (glyph := render(target))}


def representatives(table, equivalents):
    result = {}
    for source, target in table.items():
        if source in equivalents:
            result.setdefault(target, equivalents[source])
    return result


def build_glyph_maps(font, bitrans, slot_source):
    eva_font = {**native_map(font, 'EVA'), **extended_hand(font.read('Fairfax/FairfaxEVAHD.ttf'))}
    v101_font = native_map(font, 'V101')
    eva = {**eva_font, **{letter: letter for letter in EVA_HAND}}

    def native_render(table, value):
        signs = [table.get(unit) for unit in ESCAPE.findall(value)]
        return ''.join(signs) if signs and all(signs) else None

    def render_eva(value):
        return native_render(eva, eva_display(value))

    def render_v101(value):
        return native_render(v101_font, value)

    sta_eva = rules(bitrans, 'STA-Eva_def')
    sta_v101 = shapes(rules(bitrans, 'STA-v101_def'), render_v101)
    # A few rare EVA signs have no outline in the EVA encoding. Use only
    # documented V101 equivalents for the very same STA sign.
    alternatives = {
        reading.strip('{}'): sta_v101[code] for code, reading in sta_eva.items()
        if code in sta_v101 and '@' in reading and not render_eva(reading)
    }
    sta = {
        **shapes(rules(bitrans, 'STA-Eva_Eint'), render_eva),
        **sta_v101,
        **shapes(sta_eva, render_eva),
    }
    slot_to_eva = slot_source.split('public static String toEva(String txt)', 1)[1].split('return txt;', 1)[0]
    slot_codes = dict(re.findall(r'txt\.replace\("([A-Z])", "([a-z]+)"\)', slot_to_eva))
    if len(slot_codes) != 10:
        raise ValueError('The archived Slot inverse table changed.')
    slot_codes.update({code: code for code in 'adefiklmnopqrsty'})

    eva_to_cuva = rules(bitrans, 'Eva-Cuva')
    cuva = representatives(eva_to_cuva, shapes({code: code for code in eva_to_cuva}, render_eva))
    # Published Cuva alphabet table, common terminal minim sequences.
    cuva.update({'N': 'in', 'M': 'iin', 'NN': 'iiin'})
    # Use the reduced canonical families wherever the expanded AAA table merges shapes.
    aaa = {
        **representatives(rules(bitrans, 'STA-aaa'), sta),
        **representatives(rules(bitrans, 'STAR-aaa'), sta),
    }
    strokes = {key: glyph for key, glyph in aaa.items() if AAA_STROKE.fullmatch(key)}
    context = {}
    for group, glyph in sorted(aaa.items(), key=lambda item: (len(item[0]), item[0])):
        for stroke in AAA_STROKE.findall(group):
            if stroke not in strokes:
                strokes[stroke] = glyph
                context[stroke] = group
    fsg = shapes(rules(bitrans, 'FSG-Eva_def'), render_eva)
    # The standalone Z denotes the pedestal in the FSG alphabet description.
    fsg.setdefault('Z', 'ch')
    return {
        'eva': {'extended': eva_font, 'glyphs': alternatives, 'joins': EVA_JOINS, 'connectors': EVA_CONNECTORS},
        'currier': {'glyphs': shapes(rules(bitrans, 'Curr-Eva_def'), render_eva)},
        'fsg': {'glyphs': fsg},
        'v101': {'glyphs': v101_font},
        'sta': {'glyphs': sta},
        'slot': {'glyphs': shapes(slot_codes, render_eva)},
        'cuva': {'glyphs': cuva, 'characters': {key: glyph for key, glyph in cuva.items() if len(key) == 1}},
        'aaa': {'glyphs': aaa, 'characters': strokes, 'context': context},
    }


def generate():
    with ZipFile(RESEARCH / 'fonts/voynich-unicode.zip') as font, ZipFile(RESEARCH / 'specifications/bitfiles.zip') as bitrans:
        slot = (RESEARCH / 'specifications/SlotAlphabet.java').read_text(encoding='utf-8')
        maps = build_glyph_maps(font, bitrans, slot)
        (STATIC / 'voynich-unicode.ttf').write_bytes(font.read('Fairfax/FairfaxEVAHD.ttf'))
        license_lines = font.read('Fairfax/OFL.txt').decode('utf-8').splitlines()
        (STATIC / 'voynich-font-license.txt').write_text('\n'.join(line.rstrip() for line in license_lines) + '\n', encoding='utf-8')
    body = json.dumps(maps, indent=2, sort_keys=True)
    (STATIC / 'transcription-glyphs.js').write_text(
        '// Generated by tools/build_transcription_glyphs.py from the archived font and conversion tables.\n'
        f'window.VoynichTranscriptionGlyphs = {body};\n', encoding='utf-8')


if __name__ == '__main__':
    generate()

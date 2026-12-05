#!/usr/bin/env python3
"""Rebuild the ZL3b derivatives from Zandbergen's published Bitrans rules."""
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IVTFF = ROOT / 'corpora' / 'ivtff'
SOURCE = IVTFF / 'ZL3b.txt'
RULES = ROOT / 'specifications' / 'bitfiles.zip'
STA_SYMBOL_OR_OTHER = re.compile(r'<[^>]*>|[A-Z][a-z0-9]|[^A-Z<]+|.')


def derive_aaa(rule_text):
    mappings = {}
    for row in rule_text.splitlines():
        fields = row.split()
        if fields and re.fullmatch(r'[A-Z][a-z0-9]', fields[0]):
            mappings[fields[0]] = fields[1]

    def encode_reading(text):
        preferred = re.sub(r'\[([^:\]]+)(?::[^\]]*)?\]', r'\1', text)
        return ''.join(mappings.get(fragment, fragment) for fragment in STA_SYMBOL_OR_OTHER.findall(preferred))

    output = []
    for line in SOURCE.read_text(encoding='ascii').splitlines():
        if line.startswith('#=IVTFF'):
            output.extend((line.replace('STA1', 'aaa-', 1),
                           '# VoynichLab derivative of ZL3b STA1 (Zandbergen-Landini), using STA-aaa.bit.',
                           '# Preferred alternative readings only. Stroke connections use : and close strokes use ~.'))
        elif re.match(r'^<f[^>]+\.\d+,', line):
            locus, text = line.split('>', 1)
            output.append(locus + '>' + encode_reading(text))
        else:
            output.append(line)
    return '\n'.join(output) + '\n'


def derive_cuva(temp):
    compiler = [os.environ.get('CC', 'cc')]
    if Path('/usr/bin/xcrun').exists() and 'CC' not in os.environ:
        sdk = subprocess.check_output(['xcrun', '--sdk', 'macosx', '--show-sdk-path'], text=True).strip()
        compiler = ['xcrun', '--sdk', 'macosx', 'clang', '-isysroot', sdk]
    bitrans = temp / 'bitrans'
    subprocess.run([*compiler, '-O2', '-o', bitrans, ROOT / 'specifications' / 'bitrans.c'], check=True)
    basic_eva = temp / 'basic-eva.txt'
    cuva = temp / 'cuva.txt'
    for rule, source, target in [('STA-Eva_Bint.bit', SOURCE, basic_eva), ('Eva-Cuva.bit', basic_eva, cuva)]:
        subprocess.run([bitrans, '-1', '-s', '-w1', '-f', temp / rule, source, target], check=True)
    first_line, text = cuva.read_bytes().split(b'\n', 1)
    note = b'# VoynichLab derivative of ZL3b STA1 (Zandbergen-Landini): STA-Eva_Bint.bit, then Eva-Cuva.bit.\n'
    return first_line + b'\n' + note + text


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='voynich-alphabets-') as tempdir:
        temp = Path(tempdir)
        with zipfile.ZipFile(RULES) as archive:
            aaa_rules = archive.read('STA-aaa.bit').decode('latin-1')
            for member in ('STA-Eva_Bint.bit', 'Eva-Cuva.bit'):
                (temp / member).write_bytes(archive.read(member))
        aaa = derive_aaa(aaa_rules)
        cuva = derive_cuva(temp)
    (IVTFF / 'AAA_ZL3b.txt').write_text(aaa, encoding='ascii')
    (IVTFF / 'CUVA_ZL3b.txt').write_bytes(cuva)

"""Render the workspace icon family from icons/mark.svg on macOS."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ICONS = ROOT / 'icons'
WEB = ROOT / 'web' / 'static'


def write_svg(path, shape, *, radius=0, background=True, foreground=True, adaptive=False):
    fill = f'<rect width="128" height="128" rx="{radius}" fill="#23382d"/>' if background else ''
    mark = shape.replace('currentColor', '#f4daa1') if foreground else ''
    if adaptive and mark:
        mark = f'<g transform="translate(20.5 20.5) scale(.68)">{mark}</g>'
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 128 128">'
        f'{fill}{mark}</svg>\n'
    )


def raster(svg, target):
    subprocess.run(['sips', '-s', 'format', 'png', str(svg), '-o', str(target)],
                   check=True, stdout=subprocess.DEVNULL)
    return Image.open(target)


def main():
    paths = list(ElementTree.parse(ICONS / 'mark.svg').getroot())
    for mark in paths:
        mark.tag = 'path'
        mark.tail = None
    shape = ''.join(ElementTree.tostring(mark, encoding='unicode') for mark in paths)
    with TemporaryDirectory() as directory:
        work = Path(directory)
        rounded_svg = WEB / 'icon.svg'
        write_svg(rounded_svg, shape, radius=28)
        rounded = raster(rounded_svg, work / 'rounded.png')
        rounded.resize((256, 256), Image.Resampling.LANCZOS).save(
            WEB / 'favicon.ico', sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        )
        rounded.resize((256, 256), Image.Resampling.LANCZOS).save(ICONS / 'macos' / 'icon.png')
        rounded.save(ICONS / 'macos' / 'icon.icns', sizes=[(128, 128), (256, 256), (512, 512), (1024, 1024)])
        for size in (192, 512):
            rounded.resize((size, size), Image.Resampling.LANCZOS).save(WEB / f'icon-{size}.png')
        opaque_svg = work / 'opaque.svg'
        write_svg(opaque_svg, shape)
        opaque = raster(opaque_svg, work / 'opaque.png').convert('RGB')
        opaque.save(ICONS / 'ios' / 'AppIcon-1024.png')
        opaque.resize((180, 180), Image.Resampling.LANCZOS).save(WEB / 'apple-touch-icon.png')
        android = ICONS / 'android'
        write_svg(work / 'foreground.svg', shape, background=False, adaptive=True)
        write_svg(work / 'background.svg', shape, foreground=False)
        for layer in ('foreground', 'background'):
            image = raster(work / f'{layer}.svg', work / f'{layer}.png')
            image.resize((432, 432), Image.Resampling.LANCZOS).save(android / f'icon-{layer}.png')


if __name__ == '__main__':
    main()

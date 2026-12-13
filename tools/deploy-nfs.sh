#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"

host=ssh.nyc1.nearlyfreespeech.net
bundle=$(mktemp -d "${TMPDIR:-/tmp}/voynich.XXXXXXXX")
stage=
cleanup() {
  rm -rf "$bundle"
  if [ -n "$stage" ]; then ssh -o BatchMode=yes "$host" rm -rf "$stage"; fi
}
trap cleanup EXIT

git archive HEAD > "$bundle/source.tar"
mkdir "$bundle/source"
tar -xf "$bundle/source.tar" -C "$bundle/source"
python3 "$bundle/source/tools/build_hosted_payload.py" "$bundle/release"

stage=$(ssh -o BatchMode=yes "$host" 'mktemp -d /home/protected/voynich-stage.XXXXXXXX')
suffix=${stage#/home/protected/voynich-stage.}
if [ "$suffix" = "$stage" ] || [ "${#suffix}" -ne 8 ]; then stage=; exit 1; fi
case "$suffix" in
  *[!A-Za-z0-9]*) stage=; exit 1 ;;
esac
rsync -rptz -e 'ssh -o BatchMode=yes' "$bundle/release/" "$host:$stage/"

ssh -o BatchMode=yes "$host" sh -s -- "$stage" <<'REMOTE'
set -eu
stage=$1
incoming=$stage/protected/voynich-app
front=$stage/public/voynich
app=/home/protected/voynich-app
live=/home/public/voynich

test -x "$front/workspace.cgi"
test -s "$front/assets/transcription-glyphs.js"
test -s "$front/assets/glyph-outlines.js"
test -s "$front/assets/corpus-layout.js"
test -s "$front/assets/corpus-graph.js"
test -s "$front/assets/corpus-wire.js"
test -s "$incoming/tools/wolfram_hypergraph.wls"
grep -Fxq "sys.path.insert(0, '$app')" "$front/workspace.cgi"
test ! -L "$app" && test ! -L "$live"
(cd "$incoming" && REQUEST_METHOD=GET REQUEST_URI=/voynich/api/catalog \
  /usr/local/bin/python3 -B -m web.hosted > "$stage/catalog.http")
grep -q '^Status: 200 ' "$stage/catalog.http"
grep -q 'ZL3b' "$stage/catalog.http"
chmod 755 "$incoming" "$front"

backup=$(mktemp -d /home/protected/voynich-previous.XXXXXXXX)
app_installed=no
restore() {
  if [ "$?" -eq 0 ]; then return; fi
  if [ "$app_installed" = yes ]; then mv "$app" "$incoming"; fi
  if [ -d "$backup/app" ]; then mv "$backup/app" "$app"; fi
  if [ -d "$backup/web" ]; then mv "$backup/web" "$live"; fi
}
trap restore EXIT
if [ -d "$app" ]; then mv "$app" "$backup/app"; fi
if [ -d "$live" ]; then mv "$live" "$backup/web"; fi
mv "$incoming" "$app"
app_installed=yes
mv "$front" "$live"
trap - EXIT
if [ ! -e "$backup/app" ] && [ ! -e "$backup/web" ]; then rmdir "$backup"; fi
REMOTE

for path in '' graph facsimiles convert robustness confusion guide api/catalog api/robustness api/confusion \
  'api/graph?mode=hypergraph&word=daiin' 'api/corpus-hypergraph?folio=f1r&window=0&ordered=1' \
  docs/wolfram-hypergraph.wls; do
  curl --fail --silent --show-error --retry 4 --retry-delay 1 --max-time 20 \
    -o /dev/null "https://seancheren.com/voynich/$path"
done

# The host caches static files. Each page must name assets whose served bytes match its version.
python3 - <<'CHECK'
import hashlib
import re
import urllib.request

def served(path):
    request = urllib.request.Request('https://seancheren.com' + path, headers={'User-Agent': 'voynich-deploy-check'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()

checked = set()
for page in ('/voynich/', '/voynich/graph', '/voynich/facsimiles', '/voynich/convert', '/voynich/robustness',
             '/voynich/confusion', '/voynich/guide'):
    links = set(re.findall(r'(?:href|src)="(/voynich/assets/[^"?]+\?v=([0-9a-f]{12}))"', served(page).decode()))
    if not links:
        raise SystemExit(f'{page}: no versioned assets')
    for url, version in sorted(links - checked):
        if hashlib.sha256(served(url)).hexdigest()[:12] != version:
            raise SystemExit(f'{url}: served bytes differ from the version the page names')
    checked |= links
print(f'Verified {len(checked)} served assets against their page versions.')
CHECK

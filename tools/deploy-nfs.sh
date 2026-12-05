#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"

host=ssh.nyc1.nearlyfreespeech.net
bundle=$(mktemp -d)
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

for path in '' graph facsimiles api/catalog assets/lab.js; do
  curl --fail --silent --show-error --retry 4 --retry-delay 1 --max-time 20 \
    -o /dev/null "https://seancheren.com/voynich/$path"
done

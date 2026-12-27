#!/usr/bin/env bash
# The `pnpm` and `yarn` of the action (action.yml installs this file under both names), run by tare in the folder of a
# measured project's lockfile. Corepack runs the version the nearest `packageManager` field at or above names. Without
# one it is a pinned version that reads the lockfile: pnpm refuses the lockfiles of other majors, and Yarn 1 and Yarn 2+
# each other's.
set -euo pipefail
name="$(basename "$0")"

# Never ask before a download, never write the field into the measured package.json, and run pnpm or yarn for its
# lockfile even where the field names another manager
export COREPACK_ENABLE_DOWNLOAD_PROMPT=0 COREPACK_ENABLE_AUTO_PIN=0 COREPACK_ENABLE_STRICT=0

field() {
  node -e 'try { console.log(JSON.parse(fs.readFileSync(process.argv[1], "utf8")).packageManager ?? "") } catch {}' "$1"
}

folder="$PWD"
while true; do
  named="$(field "$folder/package.json")"
  if [[ -n "$named" || "$folder" == / ]]; then break; fi
  folder="$(dirname "$folder")"
done
if [[ "$named" == "$name@"* ]]; then
  exec corepack "$name" "$@"
fi

case "$name" in
  pnpm)
    case "$(grep -m1 '^lockfileVersion:' pnpm-lock.yaml 2> /dev/null || true)" in
      *" 5."* | *"'5."*) version=7.33.7 ;;
      *" 6."* | *"'6."*) version=8.15.9 ;;
      *) version=10.34.10 ;;
    esac
    ;;
  yarn)
    case "$(grep -m1 -A1 '^__metadata:' yarn.lock 2> /dev/null || true)" in
      "") version=1.22.22 ;;
      *"version: "[4-6]*) version=3.8.7 ;;
      *"version: "[78]*) version=4.9.2 ;;
      *) version=4.19.0 ;;
    esac
    ;;
esac
# Yarn 2+ writes a lockfile its own way at almost every minor version, so a frozen one would be refused: let it be
# rewritten, in tare's temporary worktree. The versions it locks stay.
export YARN_ENABLE_IMMUTABLE_INSTALLS=false
exec corepack "$name@$version" "$@"

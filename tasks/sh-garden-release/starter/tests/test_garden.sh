#!/usr/bin/env bash
# Tests for garden. Run with: bash tests/test_garden.sh
# Prints one TAP line per check and exits non-zero if any check fails.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
GARDEN=$ROOT/bin/garden
count=0
failures=0

# check NAME EXPECTED ACTUAL
check() {
  count=$((count + 1))
  if [ "$2" == "$3" ]; then
    echo "ok $count - $1"
  else
    echo "not ok $count - $1"
    diff <(printf '%s\n' "$2") <(printf '%s\n' "$3") | sed 's/^/#   /'
    failures=$((failures + 1))
  fi
}

# --- the command -------------------------------------------------------------------

check "plots lists every plot" "P01  Zoë Fairweather (tomatoes), waters on monday, thursday
P02  Owen Hartigan (lettuce), waters on monday, wednesday, friday
P03  Renée Whitlock (beans), waters on tuesday, friday
P04  Felix Okafor (peppers), waters on wednesday, sunday
P05  Carol Pennington (courgettes), waters on thursday
P06  Ivor Greaves (onions), waters on friday" "$("$GARDEN" plots)"

check "rota lists who waters on a day" "P02  Owen Hartigan (lettuce)
P03  Renée Whitlock (beans)
P06  Ivor Greaves (onions)" "$("$GARDEN" rota friday)"

check "rota says when nobody waters" "nobody waters on saturday" "$("$GARDEN" rota saturday)"

check "rota rejects an unknown day" "2" "$("$GARDEN" rota someday 2>/dev/null; echo $?)"

check "template prints a sheet whose name has a space" "WEEKLY WATERING SHEET" \
  "$("$GARDEN" template "weekly watering" | head -n 1)"

check "template lists the sheets when the name is unknown" "garden: no template 'compost'; available:
  autumn sowing for the café
  weekly watering" "$("$GARDEN" template compost 2>&1)"

check "a checkout is a development copy" "garden (development copy)" "$("$GARDEN" version)"

check "no arguments prints the usage and fails" "2" "$("$GARDEN" 2>/dev/null; echo $?)"

# --- the release script --------------------------------------------------------------

# A throwaway repository holding this project, so releases can be tagged and built.
repo=$(mktemp -d)
trap 'rm -rf "$repo"' EXIT
(cd "$ROOT" && tar -cf - --exclude=./.git --exclude=./dist .) | tar -xf - -C "$repo"
git -C "$repo" init -q
git -C "$repo" add -A
git -C "$repo" -c user.name=Garden -c user.email=garden@example.invalid -c commit.gpgsign=false \
  commit -q -m "garden 1.0.0"
git -C "$repo" tag v1.0.0

"$repo/scripts/release.sh" > /dev/null
check "release writes the tarball and its checksum" "garden-1.0.0.tar.gz
garden-1.0.0.tar.gz.sha256" "$(ls "$repo/dist")"

listing=$(tar -tzf "$repo/dist/garden-1.0.0.tar.gz")
check "the tarball ships the command" "garden-1.0.0/bin/garden" "$(grep '/bin/garden$' <<<"$listing")"
check "the tarball ships both templates" "2" "$(grep -c '/templates/.*\.txt$' <<<"$listing")"
check "the tarball records its version" "1.0.0" \
  "$(tar -xzOf "$repo/dist/garden-1.0.0.tar.gz" garden-1.0.0/VERSION)"

echo "1..$count"
[ "$failures" -eq 0 ]

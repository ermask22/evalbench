#!/usr/bin/env bash
# Tests for huerta. Run with: bash tests/test_huerta.sh
# Prints one TAP line per check and exits non-zero if any check fails.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
HUERTA=$ROOT/bin/huerta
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

check "plots lists every plot" "P01  Lucía Ferrer (tomatoes), waters on monday, thursday
P02  Diego Navarro (lettuce), waters on monday, wednesday, friday
P03  Marta Ibáñez (beans), waters on tuesday, friday
P04  Javier Ortega (peppers), waters on wednesday, sunday
P05  Carmen Rubio (courgettes), waters on thursday
P06  Andrés Gil (onions), waters on friday" "$("$HUERTA" plots)"

check "rota lists who waters on a day" "P02  Diego Navarro (lettuce)
P03  Marta Ibáñez (beans)
P06  Andrés Gil (onions)" "$("$HUERTA" rota friday)"

check "rota says when nobody waters" "nobody waters on saturday" "$("$HUERTA" rota saturday)"

check "rota rejects an unknown day" "2" "$("$HUERTA" rota someday 2>/dev/null; echo $?)"

check "template prints a sheet whose name has a space" "WEEKLY WATERING SHEET" \
  "$("$HUERTA" template "riego semanal" | head -n 1)"

check "template lists the sheets when the name is unknown" "huerta: no template 'compost'; available:
  riego semanal
  siembra de otoño" "$("$HUERTA" template compost 2>&1)"

check "a checkout is a development copy" "huerta (development copy)" "$("$HUERTA" version)"

check "no arguments prints the usage and fails" "2" "$("$HUERTA" 2>/dev/null; echo $?)"

# --- the release script --------------------------------------------------------------

# A throwaway repository holding this project, so releases can be tagged and built.
repo=$(mktemp -d)
trap 'rm -rf "$repo"' EXIT
(cd "$ROOT" && tar -cf - --exclude=./.git --exclude=./dist .) | tar -xf - -C "$repo"
git -C "$repo" init -q
git -C "$repo" add -A
git -C "$repo" -c user.name=Huerta -c user.email=huerta@example.invalid -c commit.gpgsign=false \
  commit -q -m "huerta 1.0.0"
git -C "$repo" tag v1.0.0

"$repo/scripts/release.sh" > /dev/null
check "release writes the tarball and its checksum" "huerta-1.0.0.tar.gz
huerta-1.0.0.tar.gz.sha256" "$(ls "$repo/dist")"

listing=$(tar -tzf "$repo/dist/huerta-1.0.0.tar.gz")
check "the tarball ships the command" "huerta-1.0.0/bin/huerta" "$(grep '/bin/huerta$' <<<"$listing")"
check "the tarball ships both templates" "2" "$(grep -c '/templates/.*\.txt$' <<<"$listing")"
check "the tarball records its version" "1.0.0" \
  "$(tar -xzOf "$repo/dist/huerta-1.0.0.tar.gz" huerta-1.0.0/VERSION)"

echo "1..$count"
[ "$failures" -eq 0 ]

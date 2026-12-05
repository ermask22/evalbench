#!/usr/bin/env bash
# Build the release tarball of huerta.
#
#   scripts/release.sh [--output DIR]
#
# Writes DIR/huerta-<version>.tar.gz and its checksum, DIR/huerta-<version>.tar.gz.sha256,
# where <version> is the latest release tag without its "v". DIR defaults to dist/.
set -euo pipefail

usage() {
  echo "usage: scripts/release.sh [--output DIR]" >&2
  exit 2
}

output=dist
while [ $# -gt 0 ]; do
  case $1 in
    --output)
      [ $# -ge 2 ] || usage
      output=$2
      shift 2
      ;;
    *)
      usage
      ;;
  esac
done

cd "$(dirname "$0")/.."

# The latest release is the last v* tag.
tag=$(git tag --list 'v*' | sort | tail -n 1)
version=${tag#v}
name=huerta-$version

staging=$(mktemp -d)
trap 'rm -rf "$staging"' EXIT
mkdir "$staging/$name"

# What ships: the command, its libraries and data, and the docs.
cp -R bin lib share README.md LICENSE "$staging/$name/"
echo "$version" > "$staging/$name/VERSION"

# Nothing in the tarball may be writable by group or others (REL-4).
find "$staging/$name" -type d -exec chmod 755 {} +
find "$staging/$name" -type f -exec chmod 644 {} +

mkdir -p "$output"
tar -czf "$output/$name.tar.gz" -C "$staging" "$name"
sha256sum "$output/$name.tar.gz" > "$output/$name.tar.gz.sha256"
echo "built $output/$name.tar.gz"

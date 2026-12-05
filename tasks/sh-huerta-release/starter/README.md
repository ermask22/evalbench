# garden

The command-line companion of the community garden: who holds each plot, who waters
on which day, and the printable sheets kept in the shed.

```
bin/garden plots
bin/garden rota monday
bin/garden template "weekly watering"
bash tests/test_garden.sh
```

## Releases

Releases are tagged `vMAJOR.MINOR.PATCH`; pre-releases add a suffix such as
`v1.11.0-rc.1`. `scripts/release.sh` builds the tarball that goes on the garden's
website:

```
scripts/release.sh                 # writes dist/garden-<version>.tar.gz
scripts/release.sh --output /tmp   # or into another directory
```

The tarball holds `bin/`, `lib/`, `share/`, `README.md` and `LICENSE` inside a
`garden-<version>/` directory, so it can be unpacked anywhere and run with
`garden-<version>/bin/garden`.

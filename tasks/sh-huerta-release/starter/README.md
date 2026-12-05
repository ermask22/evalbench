# huerta

The command-line companion of the community garden: who holds each plot, who waters
on which day, and the printable sheets kept in the shed.

```
bin/huerta plots
bin/huerta rota monday
bin/huerta template "riego semanal"
bash tests/test_huerta.sh
```

## Releases

Releases are tagged `vMAJOR.MINOR.PATCH`; pre-releases add a suffix such as
`v1.11.0-rc.1`. `scripts/release.sh` builds the tarball that goes on the garden's
website:

```
scripts/release.sh                 # writes dist/huerta-<version>.tar.gz
scripts/release.sh --output /tmp   # or into another directory
```

The tarball holds `bin/`, `lib/`, `share/`, `README.md` and `LICENSE` inside a
`huerta-<version>/` directory, so it can be unpacked anywhere and run with
`huerta-<version>/bin/huerta`.

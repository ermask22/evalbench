# Progress

Status of each phase. Update after every phase so work can resume after an interruption.

| phase | status | notes |
|-------|--------|-------|
| 1. Plan | done | `PLAN.md`, `DECISIONS.md` |
| 2. Harness + `py-facturas-iva` | in progress | |
| 3. Remaining tasks | pending | |
| 4. Docs and DEMO with real output | pending | |
| 5. Self-review | pending | |
| 6. Fresh-copy acceptance | pending | |

## Environment used for development

- WSL 2, Ubuntu, Python 3.14, Node 22.23.5, Go 1.26.11, git 2.53, GNU make 4.4.
- Python 3.11 compatibility is checked in a `python:3.11-slim` container and in CI.

## Resume notes

- Run everything from the repository root inside Linux or WSL.
- `make setup` then `make check`.

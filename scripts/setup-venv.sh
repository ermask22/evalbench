#!/usr/bin/env bash
# Create the development virtual environment, even where the ensurepip module is missing
# (Debian and Ubuntu without the python3-venv package): in that case create the venv
# without pip and install pip into it with the system pip.
#
# Usage: scripts/setup-venv.sh [PYTHON] [VENV_DIR]
set -euo pipefail
python=${1:-python3}
venv=${2:-.venv}

"$python" -c 'import sys; sys.exit("error: Python 3.11+ is required, found %d.%d" % sys.version_info[:2] if sys.version_info < (3, 11) else 0)'

if [ -x "$venv/bin/python" ] && "$venv/bin/python" -m pip --version >/dev/null 2>&1; then
  echo "using existing $venv"
  exit 0
fi

rm -rf "$venv"
if "$python" -m venv "$venv" >/dev/null 2>&1; then
  echo "created $venv"
  exit 0
fi

echo "ensurepip is not available; creating $venv without pip and installing pip with the system pip" >&2
rm -rf "$venv"
"$python" -m venv --without-pip "$venv"
if ! "$python" -m pip --version >/dev/null 2>&1; then
  echo "error: $python has neither ensurepip nor pip." >&2
  echo "Install the venv module (on Debian and Ubuntu: the python3-venv package) and run make setup again." >&2
  exit 1
fi
"$python" -m pip --python "$venv/bin/python" install --quiet --disable-pip-version-check pip
echo "created $venv"

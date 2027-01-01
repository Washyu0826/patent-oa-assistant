# Sourced by the start and check scripts, from the top folder of the project.
# `python` is then the project's own, in .venv, so nothing is installed into the computer's Python.

own_python() { [ -x .venv/bin/python ] || [ -x .venv/Scripts/python.exe ]; }

# The start scripts call this: makes .venv the first time and fills it.
need_python() {
  if ! own_python && [ -z "${VIRTUAL_ENV:-}" ]; then
    local try base=
    for try in python3.13 "py -3.13" python3 python; do
      # On Windows `python3` is often a stub of the Microsoft Store, which prints nothing.
      if [ "$($try -c 'import sys; print(sys.version_info[:2] == (3, 13))' 2>/dev/null)" = "True" ]; then
        base=$try
        break
      fi
    done
    if [ -z "$base" ]; then
      echo "Python 3.13 is needed (3.14 is too new for some packages): https://www.python.org/downloads/" >&2
      exit 1
    fi
    echo "  making .venv (Python 3.13) ..."
    $base -m venv .venv
  fi
  use_python
  if ! python -c "import fastapi, uvicorn, jwt, numpy, httpx, pypdfium2, PIL, docx, yaml" 2>/dev/null; then
    echo "  installing the packages (once, a minute or two) ..."
    python -m pip install -q --disable-pip-version-check -r backend/requirements.txt
  fi
}

use_python() {
  if own_python; then export PATH="$PWD/.venv/Scripts:$PWD/.venv/bin:$PATH"; fi
}
use_python

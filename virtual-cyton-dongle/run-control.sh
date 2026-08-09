#!/bin/sh

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LOCAL_PACKAGES=${VIRTUAL_CYTON_PACKAGES:-$SCRIPT_DIR/.local_packages}

if [ ! -d "$LOCAL_PACKAGES/PySide6" ]; then
  ALTERNATIVE_PACKAGES="$SCRIPT_DIR/../homemade-openbci-gui/.local_packages"
  if [ -d "$ALTERNATIVE_PACKAGES/PySide6" ]; then
    LOCAL_PACKAGES=$ALTERNATIVE_PACKAGES
  fi
fi

if [ ! -d "$LOCAL_PACKAGES/PySide6" ]; then
  echo "PySide6 is missing. Install the project with: python3 -m pip install -e ." >&2
  exit 2
fi

PYTHONPATH="$SCRIPT_DIR:$LOCAL_PACKAGES${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH
exec python3 -m virtual_cyton.control "$@"

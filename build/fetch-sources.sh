#!/bin/bash
set -euo pipefail
umask 022
exec python3 /workspace/build/source_downloads.py "$@"

#!/bin/bash
set -euo pipefail
umask 022
cd /sources/nasm-2.16.03
./configure --prefix=/usr
make
make install
install -Dm644 LICENSE /usr/share/licenses/nasm/LICENSE
nasm --version

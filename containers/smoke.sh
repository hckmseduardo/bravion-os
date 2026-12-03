#!/bin/bash
set -euo pipefail
[[ $(id -u) == 1000 && $(id -g) == 1000 && $HOME == /home/bravion ]]
[[ $PWD == /workspace && -w $HOME && -w /workspace ]]
source /etc/os-release
[[ $ID == bravion && $VARIANT_ID == container ]]
[[ -s /etc/resolv.conf && -s /etc/ssl/certs/ca-certificates.crt ]]
for tool in bash gcc g++ make python3 git curl rustc cargo node npm just; do
  "$tool" --version >/dev/null
done
[[ $(npm config get prefix) == "$HOME/.local" ]]
python3 -c 'import ssl; assert ssl.create_default_context().get_ca_certs()'
printf 'int main(void) { return 0; }\n' >/tmp/bravion-smoke.c
gcc /tmp/bravion-smoke.c -o /tmp/bravion-smoke
/tmp/bravion-smoke
printf 'fn main() { println!("Bravion"); }\n' >/tmp/bravion-smoke.rs
rustc /tmp/bravion-smoke.rs -o /tmp/bravion-rust-smoke
/tmp/bravion-rust-smoke
node -e 'if (2 + 2 !== 4) process.exit(1)'
printf 'BRAVION_CONTAINER_OK\n'

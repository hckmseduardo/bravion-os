#!/bin/bash
# Run inside Windows WSL2 after import and account creation.
set -euo pipefail
trap 'code=$?; printf "FAIL: WSL acceptance at line %s (exit %s)\n" "$LINENO" "$code" >&2; exit "$code"' ERR
echo 'CHECK: native WSL2 kernel and default user'
[[ $(uname -r | tr '[:upper:]' '[:lower:]') == *microsoft*wsl2* ]]
[[ $(id -u) == 1000 ]]
echo 'CHECK: systemd, Windows drive and generated DNS'
[[ $(cat /proc/1/comm) == systemd ]]
[[ -d /mnt/c && -s /etc/resolv.conf ]]
getent hosts github.com >/dev/null
echo 'CHECK: developer tools and sudo authentication'
for command in gcc git rustc cargo node npm python3 sudo; do
    command -v "$command" >/dev/null
done
sudo -n -l >/dev/null 2>&1 || sudo -v
sudo -l >/dev/null
gcc --version | head -n 1
git --version
rustc --version
cargo --version
node --version
npm --version
python3 --version
echo 'CHECK: native C and Rust compilation and Node runtime'
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
printf 'int main(void){return 0;}\n' > "$work/check.c"
gcc "$work/check.c" -o "$work/check"
"$work/check"
printf 'fn main() { assert_eq!(2 + 2, 4); }\n' > "$work/check.rs"
rustc "$work/check.rs" -o "$work/check-rust"
"$work/check-rust"
node -e 'if (process.platform !== "linux") process.exit(1)'
if [[ ${1:-} == --require-wslg ]]; then
    [[ -n ${DISPLAY:-} && -n ${WAYLAND_DISPLAY:-} ]]
    [[ -S ${XDG_RUNTIME_DIR:-/run/user/1000}/$WAYLAND_DISPLAY || -S /mnt/wslg/runtime-dir/$WAYLAND_DISPLAY ]]
    command -v pi-ai-tools >/dev/null
    # This proves GUI plumbing only. A human must confirm an actual app window.
fi
echo 'PASS: WSL2, user, systemd, DNS, Windows drive, sudo and developer tools'

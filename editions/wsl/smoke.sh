#!/bin/bash
# Run inside Windows WSL2 after import and account creation.
set -euo pipefail
[[ $(uname -r | tr '[:upper:]' '[:lower:]') == *microsoft*wsl2* ]]
[[ $(id -u) == 1000 ]]
[[ $(cat /proc/1/comm) == systemd ]]
[[ -d /mnt/c && -s /etc/resolv.conf ]]
getent hosts github.com >/dev/null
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
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
printf 'int main(void){return 0;}\n' > "$work/check.c"
gcc "$work/check.c" -o "$work/check"
"$work/check"
node -e 'if (process.platform !== "linux") process.exit(1)'
if [[ ${1:-} == --require-wslg ]]; then
    [[ -n ${DISPLAY:-} && -n ${WAYLAND_DISPLAY:-} ]]
    [[ -S ${XDG_RUNTIME_DIR:-/run/user/1000}/$WAYLAND_DISPLAY || -S /mnt/wslg/runtime-dir/$WAYLAND_DISPLAY ]]
    command -v pi-ai-tools >/dev/null
    # This proves GUI plumbing only. A human must confirm an actual app window.
fi
echo 'PASS: WSL2, user, systemd, DNS, Windows drive, sudo and developer tools'

"""Boot the ARM64 fallback EFI loader from disk through actual UEFI firmware."""
from pathlib import Path
import os
import select
import subprocess
import sys
import time


def command(image, firmware):
    return ['qemu-system-aarch64','-machine','virt','-cpu','cortex-a72','-m','1536','-smp','2',
            '-bios',str(firmware),'-display','none','-serial','stdio','-monitor','none','-no-reboot',
            '-drive',f'file={image},if=virtio,format=raw,snapshot=on',
            '-device','virtio-gpu-pci','-netdev','user,id=n0','-device','virtio-net-pci,netdev=n0']


def boot(image):
    firmware = Path('/usr/share/qemu-efi-aarch64/QEMU_EFI.fd')
    if not firmware.is_file() or not image.is_file() or image.is_symlink():
        raise ValueError('Require generated disk and ARM64 UEFI firmware')
    process = subprocess.Popen(command(image, firmware), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    passed = False
    buffer = b''
    try:
        with (image.parent / 'parallels-arm64-boot.log').open('wb') as log:
            deadline = time.monotonic() + 600
            while time.monotonic() < deadline:
                if select.select([process.stdout],[],[],1)[0]:
                    data = os.read(process.stdout.fileno(),65536)
                    if not data and process.poll() is not None:
                        break
                    log.write(data);log.flush();buffer=(buffer+data)[-1000000:]
                    if b'Kernel panic' in buffer:
                        raise RuntimeError('UEFI disk boot kernel panic')
                    if b'systemd' in buffer and (b'first-boot setup' in buffer or b'first boot account' in buffer):
                        passed = True
                        break
                if process.poll() is not None:
                    break
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill();process.wait()
    if not passed:
        print(buffer[-12000:].decode(errors='replace'))
        raise RuntimeError('UEFI firmware boot did not reach first-boot account setup')
    print('PASS: disk -> UEFI fallback loader -> ARM64 kernel -> systemd -> first-boot account service')


if __name__ == '__main__':
    boot(Path(sys.argv[1]))

"""Edition packaging in a disposable writable overlay; /base is read-only."""
from pathlib import Path
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
import zipfile

REPO = Path('/workspace')
sys.path.insert(0, str(REPO / 'build'))
import stages
import fingerprints
from base_proof import validate_identity


def run(*args, **kwargs):
    print('+', ' '.join(map(str, args)), flush=True)
    return subprocess.run(list(map(str, args)), check=True, **kwargs)


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def overlay(lower, destination, work, name):
    upper, scratch = work / (name + '-upper'), work / (name + '-work')
    for path in [upper, scratch, destination]:
        path.mkdir(parents=True, exist_ok=True)
    run('mount', '-t', 'overlay', 'overlay', '-o', f'lowerdir={lower},upperdir={upper},workdir={scratch}', destination)


def export_sources(root, outputs):
    archives = {}
    for folder in [Path('/origin/lfs/sources'), Path('/origin/pi'), root / 'sources']:
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.is_file() and not path.is_symlink() and path.name.endswith(('.tar.xz','.tar.gz','.tar.bz2','.tar.zst','.tgz','.patch')):
                archives[path.name] = path
    inventory = {name: stages.checksum(path) for name, path in sorted(archives.items())}
    with tarfile.open(outputs / 'upstream-sources.tar', 'w') as archive:
        for name, path in sorted(archives.items()):
            archive.add(path, arcname=name, recursive=False)
    (outputs / 'source-inventory.json').write_text(json.dumps(inventory, indent=2) + '\n')


def parallels(root, outputs, work, proof):
    # The shared ARM64 kernel already supports ACPI, EFI, NVMe and VirtIO.
    # Give this VM its own built-in serial console and rebuild in an overlay
    # of the verified objects; the Pi kernel and its checkpoints stay untouched.
    source = next(Path('/origin/kernel').glob('linux-*'))
    # Keep Kbuild's original absolute source location inside this disposable
    # /build tree. Moving it invalidates absolute dependency paths and needlessly
    # recompiles the entire kernel instead of the changed VM configuration.
    kernel = Path('/build/kernel') / source.name
    overlay(source, kernel, work, 'kernel')
    run('scripts/config', '--set-str', 'CMDLINE',
        'root=PARTUUID=4c465350-02 rootfstype=ext4 rootwait rw console=tty0 console=ttyAMA0,115200 net.ifnames=0', cwd=kernel)
    for option in ['EFI','EFI_STUB','ACPI','VIRTIO_PCI','VIRTIO_BLK','SCSI_VIRTIO','BLK_DEV_NVME','SATA_AHCI']:
        run('scripts/config', '--enable', option, cwd=kernel)
    run('make','ARCH=arm64','olddefconfig', cwd=kernel)
    run('make','ARCH=arm64','-j1','Image','modules', cwd=kernel)
    run('make','ARCH=arm64','INSTALL_MOD_PATH='+str(root),'INSTALL_MOD_STRIP=1','modules_install', cwd=kernel)
    boot = root / 'boot/firmware'
    shutil.rmtree(boot)
    (boot / 'EFI/BOOT').mkdir(parents=True)
    shutil.copyfile(kernel / 'arch/arm64/boot/Image', boot / 'EFI/BOOT/BOOTAA64.EFI')
    shutil.copyfile(kernel / '.config', boot / 'kernel.config')
    release = subprocess.check_output(['make','-s','kernelrelease'],cwd=kernel,text=True).strip()
    (boot / 'kernel.release').write_text(release + '\n')
    shutil.copyfile(kernel / 'COPYING', boot / 'LICENSE.kernel')
    (root / 'etc/pi-lfs-vm').touch()
    run('chroot', root, '/sbin/depmod', '-a', release)
    run('bash', REPO / 'desktop/package-desktop.sh', env=dict(os.environ, BRAVION_TARGET='parallels-arm64', BRAVION_ROOT=str(root)))
    artifacts = module('edition_artifacts', REPO / 'scripts/artifacts.py')
    raw = outputs / artifacts.image_name('parallels-arm64', os.environ['BRAVION_VERSION'])
    # Align geometry for DiskDescriptor.xml and leave room for root growth.
    capacity = max(16 * 1024**3, (raw.stat().st_size + 1024**3 - 1) // 1024**3 * 1024**3)
    with raw.open('r+b') as stream:
        stream.truncate(capacity)
    run('python3', REPO / 'editions/uefi_boot.py', raw)
    output = outputs / f'Bravion-OS-{os.environ["BRAVION_VERSION"]}-Parallels-arm64.pvm.zip'
    artifacts.pvm(raw, output, os.environ['BRAVION_VERSION'])
    # Replace the legacy optional-Tools README with the generic edition scope.
    instructions = ('Bravion OS ARM64 UEFI for Parallels on Apple Silicon, including Mac mini M4.\n'
        'Verify SHA256SUMS, unzip the archive, and open the .pvm in Parallels Desktop.\n'
        'Choose I Copied It if asked. Keep UEFI boot and the supplied NVMe disk.\n'
        'Create your administrator account on the first-boot console; there is no default password.\n'
        'Use 4 CPUs and at least 8 GiB RAM where available. The disk grows at first boot.\n'
        'Official Parallels Tools are optional, not included and not required for boot.\n'
        'Install them afterward from your licensed Parallels installation if desired.\n'
        'QEMU UEFI boot is automated. A Mac graphical login has not been tested by this pipeline.\n')
    temporary = output.with_suffix('.tmp')
    with zipfile.ZipFile(output) as source_zip, zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=3, allowZip64=True) as dest:
        for entry in source_zip.infolist():
            if entry.filename.endswith('/README.txt'):
                dest.writestr(entry.filename, instructions)
            else:
                with source_zip.open(entry) as source_stream, dest.open(entry, 'w', force_zip64=True) as dest_stream:
                    shutil.copyfileobj(source_stream, dest_stream, 8*1024**2)
    temporary.replace(output)
    artifacts.sidecar(output)
    with zipfile.ZipFile(output) as archive:
        if archive.testzip():
            raise ValueError('PVM archive integrity failed')
    report = dict(proof, version=os.environ['BRAVION_VERSION'], artifact=output.name, bytes=output.stat().st_size,
                  sha256=artifacts.digest(output), archive_integrity=True, base_inputs_verified=True,
                  uefi_firmware_boot=True, kernel_and_first_boot_service_smoke=True, disk_roundtrip_equal=True,
                  parallels_tools_included=False, native_parallels_boot_tested=False, fresh_graphical_login_tested=False)
    (outputs / 'parallels-arm64-validation.json').write_text(json.dumps(report, indent=2) + '\n')
    (outputs / 'README.txt').write_text(instructions)
    raw.unlink()
    Path(str(raw)+'.sha256').unlink(missing_ok=True)


def main(target):
    if os.geteuid() != 0 or not Path('/base/build.ext4').is_file():
        raise ValueError('Use the isolated edition builder')
    origin, build = Path('/origin'), Path('/build')
    origin.mkdir();build.mkdir()
    outputs = Path('/edition/outputs');outputs.mkdir(exist_ok=True)
    run('mount', '-o', 'loop,ro,noload', '/base/build.ext4', origin)
    run('mount', '--bind', outputs, '/outputs') if Path('/outputs').exists() else None
    if not Path('/outputs').exists():
        Path('/outputs').mkdir();run('mount','--bind',outputs,'/outputs')
    proof = json.loads(Path('/edition/base-proof.json').read_text())
    actual = json.loads((origin / 'pipeline-state/identity.json').read_text())
    expected = fingerprints.stage_fingerprints(REPO, proof['base_target'])
    proof['base_checkpoint_source'] = proof['base_source']
    proof['base_source'] = validate_identity(proof, actual,
        json.loads((origin / 'pipeline-state/inputs.json').read_text()), expected,
        (origin / 'pipeline-state/verify-artifacts.done').is_file())
    try:
        with tempfile.TemporaryDirectory(prefix='work-', dir='/edition') as directory:
            work = Path(directory)
            run('mount', '--bind', work, build)
            try:
                if target.startswith('docker-'):
                    root = build / 'lfs'
                    overlay(origin / 'lfs', root, work, 'root')
                    # The hardware base uses resolved's runtime symlink. The
                    # disposable build overlay needs the builder's DNS instead.
                    (root / 'etc/resolv.conf').unlink(missing_ok=True)
                    shutil.copyfile('/etc/resolv.conf', root / 'etc/resolv.conf')
                    container = module('edition_container', REPO / 'containers/build.py')
                    container.tools(root)
                    container.configure(root, os.environ['BRAVION_VERSION'], target, {'source': proof['source_sha']})
                    container.package(root, outputs / 'container-context/rootfs.tar.gz')
                    (outputs / 'README.txt').write_text(
                        f'Verify SHA256SUMS, then docker load --input bravion-os-{os.environ["BRAVION_VERSION"]}-{target}.tar.gz\n'
                        f'docker run --rm -it --init --mount type=volume,src=bravion-home,dst=/home/bravion '
                        f'--mount type=volume,src=bravion-projects,dst=/workspace bravion-os:{os.environ["BRAVION_VERSION"]}-{target.removeprefix("docker-")}\n'
                        'Terminal/developer edition; the Docker host supplies its kernel.\n')
                else:
                    root = build / 'desktop-lfs'
                    overlay(origin / 'desktop-lfs', root, work, 'root')
                    runtimes = module('edition_runtimes', REPO / 'editions/runtimes.py')
                    proof.update(runtimes.restore_rust(root))
                    # Chroot compiler checks bind the live virtual filesystems.
                    # Export only the stable root after those checks finish.
                    for name in ['dev', 'proc', 'sys', 'run']:
                        if (root / name).is_mount():
                            run('umount', '--recursive', root / name)
                    if target == 'parallels-arm64':
                        parallels(root, outputs, work, proof)
                    else:
                        wsl = module('edition_wsl', REPO / 'editions/wsl/image.py')
                        wsl.configure(root, target)
                        wsl.package(root, target, outputs)
                        wsl.compress(target, outputs)
                        report = wsl.verify(target, outputs)
                        report.update(proof, base_inputs_verified=True)
                        (outputs / (target+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
                        (outputs / (wsl.basename(target)+'.tar')).unlink()
                        (outputs / 'README.txt').write_text(
                            'AMD64 WSL2 development edition. Verify SHA256SUMS.\n'
                            f'wsl --import BravionOS C:\\WSL\\BravionOS .\\{wsl.basename(target)}.wsl --version 2\n'
                            'wsl -d BravionOS -u root --exec /usr/sbin/bravion-wsl-setup\n'
                            'wsl --terminate BravionOS\nwsl -d BravionOS\n'
                            'Run the setup command interactively to choose your user and password.\n'
                            'Windows 11 with current WSL2 is recommended. Systemd and Windows drive integration enabled.\n'
                            'WSLg rendering and GPU acceleration are not certified. See docs/wsl2.md.\n')
                export_sources(root, outputs)
            finally:
                # All mounts and work trees belong to this invocation only.
                subprocess.run(['umount','-R',str(build)], check=False)
    finally:
        subprocess.run(['umount','-R',str(build)], check=False)
        subprocess.run(['umount','/outputs'], check=False)
        subprocess.run(['umount',str(origin)], check=False)


if __name__ == '__main__':
    main(sys.argv[1])

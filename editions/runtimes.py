"""Restore pinned Rust payloads after the native base's legacy host strip step."""
from pathlib import Path
import hashlib
import json
import os
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_compiler(root, component):
    """Reject changed compiler/LLVM bytes, including host strip corruption."""
    source = component / 'rustc'
    paths = [source / 'bin/rustc', *sorted((source / 'lib').glob('*.so*'))]
    if (not any(path.name.startswith('librustc_driver-') for path in paths)
            or not any(path.name.startswith('libLLVM.so.') for path in paths)):
        raise ValueError('Pinned Rust compiler and LLVM payloads are incomplete')
    receipts = {}
    for path in paths:
        relative = path.relative_to(source)
        installed = root / 'usr' / relative
        expected = checksum(path)
        if installed.is_symlink() or not installed.is_file() or checksum(installed) != expected:
            raise ValueError('Installed Rust runtime differs from pinned payload: ' + str(relative))
        receipts[str(relative)] = expected
    return receipts


def restore_rust(root):
    # GNU strip 2.40 rewrites the LLVM 23 libraries with overlapping/unmapped
    # sections while returning success. The native compiler worked before that
    # final strip stage; reinstall the SAME pinned version only in this overlay.
    sys.path.insert(0, str(REPO / 'build'))
    import stages
    metadata = json.loads((REPO / 'build/runtimes.json').read_text())[os.uname().machine]
    components = {}
    for package in metadata['rust']:
        name = package['url'].rsplit('/', 1)[-1]
        archive = stages.fetch(package['url'], root / 'sources' / name, package['sha256'])
        stages.extract(archive, root / 'sources')
        component = root / 'sources' / name.removesuffix('.tar.xz')
        stages.guest(root, 'bash', '/sources/' + component.name + '/install.sh',
                     '--prefix=/usr', '--disable-ldconfig')
        components[name.split('-', 1)[0]] = component
    payloads = verify_compiler(root, components['rustc'])
    stages.guest(root, 'ldconfig')
    stages.guest(root, 'rustc', '--version')
    stages.guest(root, 'cargo', '--version')
    with tempfile.TemporaryDirectory(prefix='edition-rust-', dir=root / 'tmp') as folder:
        path = Path(folder)
        (path / 'main.rs').write_text('fn main() { assert_eq!(2 + 2, 4); }\n')
        inside = '/' + str(path.relative_to(root))
        stages.guest(root, 'rustc', inside + '/main.rs', '-o', inside + '/check')
        stages.guest(root, inside + '/check')
    return dict(pinned_rust_payloads_verified=payloads, native_rust_compilation=True)

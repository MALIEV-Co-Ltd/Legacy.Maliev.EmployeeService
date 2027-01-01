"""A single read-only role in a short-lived, isolated namespace. No command or shell input."""
import hashlib
import os
import subprocess
import sys
from time import monotonic_ns

BCL = 'src/Legacy.Maliev.ServiceDefaults/Legacy.Maliev.ServiceDefaults.csproj'
ORDINARY = (
    ('rev-parse', '--show-toplevel'),
    ('rev-parse', 'HEAD'),
    ('rev-list', '--parents', '-n', '1', 'HEAD'),
    ('ls-files', '--stage', '-z'),
    ('ls-files', '-v', '-z'),
    ('diff', '--cached', '--name-only', 'HEAD'),
)
FINAL = (
    ('status', '--porcelain', '--untracked-files=all'),
    ('ls-files', '--others', '--ignored', '--exclude-standard', '-z'),
)


def require(value):
    if not value:
        raise SystemExit(1)


def probe(target, mode, deadline):
    require(__file__ == '/git-queries.py' and target.startswith('/') and os.path.realpath(target) == target
            and os.statvfs(target + '/.git').f_flag & os.ST_RDONLY)
    commands = ORDINARY
    if target.endswith('/review/historical-dependencies/Legacy.Maliev.ServiceDefaults'):
        require(mode in ('original', 'serviced'))
        if mode == 'serviced':
            commands += (('diff', '--name-only', 'HEAD'),)
        commands += FINAL + (('show', 'HEAD:' + BCL),)
    else:
        require(mode == 'plain' and target.endswith((
            '/review/employee-net10-predecessor', '/review/employee-net11-candidate-v4',
            '/review/candidate-dependencies/Legacy.Maliev.ServiceDefaults',
            '/review/candidate-dependencies/Legacy.Maliev.CompatibilityContracts',
            '/review/historical-dependencies/Legacy.Maliev.CompatibilityContracts')))
        commands += FINAL
    for args in commands:
        # The broker sends one digest only after it has accepted the preceding raw response.
        token = hashlib.sha256(b'\0'.join(arg.encode() for arg in args)).digest()
        require(sys.stdin.buffer.read(len(token)) == token)
        remaining = (deadline - monotonic_ns()) / 1_000_000_000
        require(remaining > 0)
        result = subprocess.run(['/usr/bin/git', '-C', target, *args], input=b'', capture_output=True,
                                timeout=min(8, remaining), close_fds=True)
        require(result.returncode == 0 and not result.stderr and len(result.stdout) <= 2 * 1024 * 1024
                and monotonic_ns() < deadline)
        sys.stdout.buffer.write(len(result.stdout).to_bytes(4, 'big') + result.stdout)
        sys.stdout.buffer.flush()
    require(not sys.stdin.buffer.read(1) and monotonic_ns() < deadline)


if __name__ == '__main__':
    require(len(sys.argv) == 4)
    probe(sys.argv[1], sys.argv[2], int(sys.argv[3]))

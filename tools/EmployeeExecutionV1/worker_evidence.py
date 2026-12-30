"""Employee source broker evidence. A matching archive or prior log can never attest a live process."""
from dataclasses import dataclass
import gzip
import hashlib
import os
from pathlib import Path
import re
import stat

from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeProtectedJoinV3 import phase_receiver as receiver
from .material import _within
from .material_files import digest, stable
from .material_inputs import DEFAULTS, CONTRACTS

PUBLIC = 'https://api.nuget.org/v3/index.json'
SERVICES = tuple(p.SERVICE + suffix for suffix in p.PROJECTS)
PROJECTS = (*SERVICES, DEFAULTS, CONTRACTS)


@dataclass(frozen=True)
class ReaderInputs:
    archive_root: Path
    member_ledger: Path


def evidence(kind, **fields):
    return dict(kind=kind, status='HOLD', executionGranted=False, sdkGranted=False,
                runtimeQualified=False, actualProcessVerified=False, **fields)


def packet_inputs(packet):
    contract = p.read_file(Path(p.__file__).with_name('contract.json'), 32768)
    p.require(p.sha(contract) == p.CONTRACT, 'frozen reader contract')
    root = p.directory(packet)
    try:
        return p.read_packet(root, p.decode(contract))
    finally:
        os.close(root)


def projects(build, deps):
    return {n:((build / n) if n in SERVICES else (deps / n / 'src' / n)) / (n + '.csproj')
            for n in PROJECTS}


def audit(raw):
    """Apply #125 project coverage and also reject contradictory, unrelated or partial output."""
    p.require(type(raw) is bytes and 0 < len(raw) <= p.MIB, 'audit bytes')
    names = p.audited_projects(raw)
    lines = [line.strip() for line in raw.decode().splitlines() if line.strip()]
    wanted = ['The following sources were used:', PUBLIC] + [
        f'The given project {chr(96)}{name}{chr(96)} has no vulnerable packages given the current sources.'
        for name in names]
    p.require(lines == wanted, 'unexpected or contradictory audit output')
    return evidence('original-audit-output', projects=names, sha256=p.sha(raw), commandRequired=True)


def build(raw, tfm, *, layout=None):
    receiver.focused_build(raw)
    p.require(tfm in ('net10.0', 'net11.0'), 'unreviewed build framework')
    rows, paths = {}, {}
    lines = [line.strip() for line in raw.decode().splitlines() if line.strip()]
    p.require(len(lines) == 11 and lines[7:10] == ['Build succeeded.', '0 Warning(s)', '0 Error(s)']
              and re.fullmatch(r'Time Elapsed [0-9]+:[0-5][0-9]:[0-5][0-9]\.[0-9]+', lines[-1]),
              'incomplete or contradictory Release log')
    for line in lines[:7]:
        name, sep, filename = line.partition(' -> ')
        target = Path(filename)
        p.require(sep and name in PROJECTS and name not in rows and target.is_absolute()
                  and filename == str(target) and '..' not in target.parts and len(target.parts) >= 6,
                  'unexpected build output')
        config = target.parts[-3]
        p.require(config in ('Debug', 'Release') and (name not in SERVICES or config == 'Release')
                  and target.parts[-5:] == (name, 'bin', config, tfm, name + '.dll'), 'build output scope')
        rows[name] = config
        paths[name] = target.parents[3]
    p.require(len({paths[k].parent for k in SERVICES}) == 1 and
              len({paths[k].parents[2] for k in (DEFAULTS, CONTRACTS)}) == 1, 'build roots')
    if layout is not None:
        p.same({k:str(v) for k,v in paths.items()},
               {k:str(v.parent) for k,v in projects(layout.build, layout.dependency).items()},
               'unbound build output')
    return evidence('original-build-output', tfm=tfm, configurations=rows, sha256=p.sha(raw),
                    completeSevenOutputs=True, loadedCompilerVerified=False)


def _archive(path, row, window):
    owner = p.directory(path.parent)
    try:
        info = os.stat(path.name, dir_fd=owner, follow_symlinks=False)
        p.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == row['bytes']
                  and (not info.st_mode & 0o222 or os.statvfs(owner).f_flag & os.ST_RDONLY), 'SDK archive state')
        h1, h2 = hashlib.sha256(), hashlib.sha512()
        with os.fdopen(os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=owner), 'rb') as stream:
            p.require(stable(os.fstat(stream.fileno())) == stable(info), 'SDK archive replacement')
            while block := stream.read(p.MIB):
                _within(window)
                h1.update(block)
                h2.update(block)
            p.require(stable(os.fstat(stream.fileno())) == stable(info), 'SDK archive changed')
        p.require(stable(os.stat(path.name, dir_fd=owner, follow_symlinks=False)) == stable(info) and
                  h1.hexdigest() == row['sha256'] and h2.hexdigest() == row['sha512'], 'SDK archive digest')
    finally:
        os.close(owner)


class EvidenceReaders:
    def __init__(self, packet, reader_inputs, request):
        p.require(type(reader_inputs) is ReaderInputs, 'exact reader inputs required')
        raw = packet_inputs(packet)
        self.reference = p.decode(raw['toolchains.json'])
        self.graph = p.decode(raw['source-graph.json'])
        self.history = p.decode(raw['historical.json'])
        self._locations = reader_inputs
        self._profiles = request['dependencies']['profiles']
        for item in (self.reference, self.graph, self.history):
            p.closed(item['authority'])
            p.require(item['status'] == 'HOLD' and item['ownerApproval'] is None, 'source authority')
        p.require(self.reference['priorGraphSHA256'] == self.history['earlierGraphSha256'] ==
                  p.sha(raw['source-graph.json']), 'graph provenance')

    def sdk(self, role, window):
        _within(window)
        profile = self._profiles[role]['toolchain']
        sdk, runtime = profile['sdk'], profile['runtime']
        row = self.reference['artifacts'][sdk]
        raw = p.read_file(self._locations.member_ledger, p.MIB)
        p.require(p.sha(raw) == self.reference['memberLedgerSHA256'], 'SDK member ledger digest')
        ledger = p.decode(gzip.decompress(raw))
        p.require(ledger['status'] == 'HOLD' and ledger['installed'] is ledger['extracted'] is False
                  and ledger['SDKCommands'] == 0 and ledger['ownerApproval'] is None
                  and ledger['priorGraphSHA256'] == self.reference['priorGraphSHA256'], 'SDK ledger scope')
        p.closed(ledger['authority'])
        members = ledger['archives'][sdk]
        p.same(members['counts'], row['counts'], 'SDK inventory')
        p.require(row['bytes'] == profile['archiveBytes'] and
                  row['sha256'] == profile['archiveSha256'] == members['archiveSHA256']
                  and row['sha512'] == profile['archiveSha512'] == members['archiveSHA512']
                  and row['release']['runtime'] == runtime and row['release']['version'] == sdk
                  and row['release']['rid'] == profile['rid'] == 'linux-x64'
                  and row['file'] == 'dotnet-sdk-' + sdk + '-linux-x64.tar.gz', 'SDK release binding')
        _archive(self._locations.archive_root / row['file'], row, window)
        paths = ('dotnet', f'host/fxr/{runtime}/libhostfxr.so', f'shared/Microsoft.NETCore.App/{runtime}/libcoreclr.so',
                 f'shared/Microsoft.NETCore.App/{runtime}/libhostpolicy.so', f'sdk/{sdk}/dotnet.dll',
                 f'sdk/{sdk}/MSBuild.dll', f'sdk/{sdk}/Roslyn/bincore/csc.dll', f'sdk/{sdk}/vstest.console.dll')
        p.require(all(path in members['files'] for path in paths), 'SDK host or compiler absent')
        _within(window)
        return evidence('authenticated-archive-only', sdk=sdk, runtime=runtime, role=role, installed=False,
                        fingerprint={n:members['files'][n][0] for n in paths}, members=row['counts'],
                        sha256=row['sha256'], sha512=row['sha512'], ledgerSha256=p.sha(raw))

    def archived(self, sdk_version, build_log, audit_log):
        p.require(type(sdk_version) is bytes and sdk_version in (b'10.0.403\n', b'11.0.100\n'),
                  'original SDK log')
        role = 'historical' if sdk_version == b'10.0.403\n' else 'current'
        expected = self._profiles[role]['toolchain']
        p.require(expected['sdk'] == sdk_version.decode().strip(), 'SDK profile version')
        return evidence('prior-review-only', role=role, sdkVersionSha256=p.sha(sdk_version),
                        build=build(build_log, expected['tfm']), audit=audit(audit_log), restoreDemonstrated=False)

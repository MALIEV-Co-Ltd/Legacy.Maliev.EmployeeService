"""Read-only Employee #98 source review for the protected main that incorporated #118.

This compares immutable files and previously verified evidence. It cannot execute
qualification, accept a failed original job, or grant any permission.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

MAIN = 'e37f7fae012edb0e6c9fce8cfc0da945c44746a9'
MERGED_TREE = '045c6e9cfd3ebb23a98368bccc9bd93402623c9d'
PR_HEAD = '58d817aa6c0ab56ca97e17f50c7246281fdb8f8b'
PREDECESSOR = 'c0b3ae0a8eb91cdfa35173934cd26b18f6c22420'
APPLICATION = 'a3e1f2f25e04a642784bc8d914aea3cd680fbfda'
POLICY = '3b95367e168c681d8aa1f5a9a42ce0df057c96d963cbdcd67eff448154f3a3e2'
INTEGRATION = 'f6fe8e1b6e54baa256a75212ce8510e1e17850daf658417a35911c8ea9fbc0aa'
READBACK = 'f8432df35be0da38adfe1c1e5dc99a3a2ab23c47ef8e5790d85b721b0b9223c0'
EXPECTED_REFUSALS = {159074749559, 159074750146, 159074749598}
GRANTS = dict.fromkeys(('admissionGranted', 'deploymentGranted', 'executionGranted',
                       'mergeGranted', 'originalFocusedGateSatisfied', 'runtimeQualified',
                       'sdkGranted'), False)
CRLF = {
    'Legacy.Maliev.EmployeeService.Data/ScaffoldContext.ps1': ('01ae0a297f09b5c9e3425c02c7c81f06de008a33', 2746),
    'tooling/Test-EmployeeScaffoldContract.ps1': ('036e793a3b54cc6d65c38b274de65e5d638e92b6', 10667),
}
PACKET = 'review/employee-net11-successor-v3-0934/'
CONTROL = 'review/employee-adopted-policy-v1/'


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def object_id(kind, raw):
    return hashlib.sha1(f'{kind} {len(raw)}\0'.encode('ascii') + raw).hexdigest()


def git(repo, *args):
    env = {'PATH': '/usr/bin:/bin', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
           'GIT_OPTIONAL_LOCKS': '0', 'GIT_NO_LAZY_FETCH': '1', 'GIT_TERMINAL_PROMPT': '0',
           'GIT_ALLOW_PROTOCOL': ''}
    return subprocess.check_output(
        ['git', '--no-replace-objects', '-C', str(repo), *args],
        env=env, stderr=subprocess.DEVNULL, timeout=15)


def read_plain(root, name, limit=1024 * 1024, mode=None):
    components = name.split('/')
    require(all(p not in ('', '.', '..') and '\\' not in p for p in components), 'invalid relative path')
    path = root
    for part in components:
        path /= part
        info = path.lstat()
        require(not stat.S_ISLNK(info.st_mode), 'symlink refused')
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit, 'invalid bounded file')
    if mode is not None:
        require(('100755' if info.st_mode & stat.S_IXUSR else '100644') == mode, 'source mode drift')
    def stamp(s):
        return s.st_dev, s.st_ino, s.st_size, s.st_ctime_ns, s.st_mtime_ns
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as handle:
        require(stamp(os.fstat(handle.fileno())) == stamp(info), 'file changed before read')
        data = handle.read(limit + 1)
        require(stamp(info) == stamp(os.fstat(handle.fileno())) == stamp(path.lstat()), 'file changed during read')
    require(len(data) == info.st_size, 'truncated data')
    return data


def checkout(root):
    require(root.is_dir() and not root.is_symlink(), 'invalid checkout')
    require(git(root, 'rev-parse', 'HEAD').decode().strip() == MAIN, 'expected literal protected main')
    raw = git(root, 'cat-file', 'commit', MAIN)
    require(object_id('commit', raw) == MAIN, 'incorrect main object')
    lines = raw.split(b'\n\n', 1)[0].splitlines()
    require([v for v in lines if v.startswith((b'tree ', b'parent '))] ==
            [b'tree ' + MERGED_TREE.encode(), b'parent ' + PREDECESSOR.encode()], 'wrong main tree or base')
    paths = {}
    for entry in git(root, 'ls-tree', '--full-tree', '-r', '-z', MERGED_TREE).split(b'\0')[:-1]:
        prefix, path = entry.decode('utf-8').split('\t', 1)
        mode, kind, identity = prefix.split()
        require(kind == 'blob' and mode == '100644' and path not in paths, 'unexpected source mode or duplicate')
        paths[path] = (mode, identity)
    require(len(paths) == 268, 'expected all integrated source files')
    materialized = set()
    def on_error(exc):
        raise exc
    for parent, dirs, files in os.walk(root, onerror=on_error):
        here = Path(parent)
        if here == root and '.git' in dirs:
            dirs.remove('.git')
        require(all(not (here / d).is_symlink() for d in dirs), 'symlinked directory refused')
        for name in files:
            path = (here / name).relative_to(root).as_posix()
            if path != '.git':
                materialized.add(path)
    require(materialized == paths.keys(), 'unexpected or missing source paths')
    result = {}
    for path, (mode, identity) in paths.items():
        raw = read_plain(root, path, mode=mode)
        actual = object_id('blob', raw)
        if path in CRLF and (actual, len(raw)) == CRLF[path]:
            raw = raw.replace(b'\r\n', b'\n')
            actual = object_id('blob', raw)
        require(actual == identity, 'source content drift in ' + path)
        result[path] = {'mode': mode, 'blob': identity, 'size': len(raw)}
    return result


def verify(root, evidence):
    review = read_plain(evidence, 'results/replay.json')
    require(digest(review) == READBACK, 'prior independent parser receipt changed')
    data = json.loads(review)
    require(data['authority'] == GRANTS and data['ownerApproval'] is None and data['acceptance'] == 'HOLD',
            'unexpected review authority')
    require(data['main'] == MAIN and data['mainTree'] == MERGED_TREE and data['integratedPrHead'] == PR_HEAD
            and data['commitMatches'] is False and data['treeMatches'] is True, 'review identity drift')
    def snapshot(name):
        raw = read_plain(evidence, name)
        require(digest(raw) == data['readbackSHA256'][name], 'record changed ' + name)
        return json.loads(raw)
    def rows(key, head):
        observed = snapshot('trees/' + key + '.json')
        require(observed['commit'] == head, 'source identity mismatch')
        return observed['files']
    source = checkout(root)
    require(source == rows('main', MAIN) == rows('118', PR_HEAD), 'protected source or PR snapshot drift')
    current = rows('113', APPLICATION)
    previous = rows('historical', PREDECESSOR)
    require(len(current) == 225 and len(previous) == 224, 'incorrect application inventory')
    require(all(source[p] == v for p, v in current.items()), 'application drift')
    require(len([p for p in previous if previous[p] != current[p]]) == 14, 'original predecessor comparison failed')
    require(set(current) - set(previous) == {'.gitleaksignore'}, 'scanner file roster drift')
    policy_raw = read_plain(root, PACKET + 'employee-admission-policy-v1-draft.json')
    manifest_raw = read_plain(root, CONTROL + 'integration-manifest-v1.json')
    require(digest(policy_raw) == POLICY and digest(manifest_raw) == INTEGRATION, 'policy or integration drift')
    policy, manifest = json.loads(policy_raw), json.loads(manifest_raw)
    require(policy['authority'] == manifest['grants'] == GRANTS, 'authority drift')
    original = policy['frozenOriginalGateRows']
    require(len(original) == len(set(r['path'] for r in original)) == 58, 'historical gate roster drift')
    for r in original:
        path = r['path']
        require(source[path] == previous[path] == {'mode': r['mode'], 'blob': r['blob'], 'size': r['bytes']}
                and digest(read_plain(root, path)) == r['sha256'], 'historical gate changed')
    packet = rows('117', manifest['reviewedHead'])
    reviewed = {k: v for k, v in packet.items() if k.startswith(PACKET)}
    added = {r['path'] for r in manifest['additions']} | {CONTROL + 'integration-manifest-v1.json'}
    require(len(reviewed) == 37 and all(source[k] == v for k, v in reviewed.items())
            and len(added) == 6 and current.keys() | reviewed.keys() | added == source.keys(), 'integration drift')
    require({f['job'] for f in data['mainOriginalFailures']} == EXPECTED_REFUSALS, 'missing refusal records')
    for job in data['mainOriginalFailures']:
        actual = snapshot('archive/jobs-' + str(job['job']) + '.json')
        require(actual['head_sha'] == MAIN and actual['conclusion'] == 'failure' and not job['nativeStarted']
                and job['trxCount'] == 0, 'unexpected historical execution status')
    require(len(data['verifiedZipFiles']) == 15, 'incomplete verified archive set')
    for identifier, item in data['verifiedZipFiles'].items():
        require(re.fullmatch('[0-9]+', identifier), 'malformed artifact id')
        raw = read_plain(evidence, 'archive/' + identifier + '.zip', 4 * 1024 * 1024)
        require(len(raw) == item['size'] and digest(raw) == item['sha256'], 'archive content drift')
        meta = snapshot('archive/artifacts-' + identifier + '.json')
        job = snapshot('archive/jobs-' + str(item['job']) + '.json')
        run = snapshot('archive/runs-' + str(item['run']) + '.json')
        require(meta['id'] == int(identifier) and meta['digest'] == 'sha256:' + item['sha256'] and
                run['id'] == job['run_id'] == meta['workflow_run']['id'] == item['run'] and
                run['head_sha'] == job['head_sha'] == meta['workflow_run']['head_sha'] == item['head'] and
                job['conclusion'] == item['conclusion'], 'artifact provenance drift')
    require(checkout(root) == source, 'source drift during review')
    return {'outcome': 'HOLD', 'verifiedProtectedSnapshot': MAIN, 'applicationPaths': 225,
            'mergedTree': MERGED_TREE, 'prHead': PR_HEAD, 'integratedPaths': 268, 'frozenGatePaths': 58,
            'priorZipFilesMatched': 15, 'priorParserReceiptSHA256': READBACK,
            'currentOriginalFailedJobs': sorted(EXPECTED_REFUSALS),
            'freshMainFocusedCoverageClaimed': False, 'authority': GRANTS, 'ownerApproval': None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='clean checkout of the exact protected main')
    parser.add_argument('evidence', type=Path, help='retained Employee review directory')
    args = parser.parse_args()
    try:
        result = verify(args.source, args.evidence)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({'outcome': 'INVALID', 'category': type(error).__name__, 'authority': GRANTS}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 2  # A complete review still has unresolved original proofs.


if __name__ == '__main__':
    sys.exit(main())

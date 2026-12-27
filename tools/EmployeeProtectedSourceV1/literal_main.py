"""Read-only EmployeeService #98 source comparison. No positive admission result."""
import hashlib
import json
from pathlib import Path
import sys

LOCK = Path('/locked')
PROFILE = '661a0999837a35e6078c0845404a5bca0bf90f1014cbbc860f87cb949dd0f355'
DENIED = dict.fromkeys(('admissionGranted', 'deploymentGranted', 'executionGranted',
                        'mergeGranted', 'originalFocusedGateSatisfied', 'runtimeQualified',
                        'sdkGranted'), False)


def require(ok, diagnostic):
    if not ok:
        raise ValueError(diagnostic)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def bound(path, digest):
    data = path.read_bytes()
    require(sha(data) == digest, 'Unexpected review input')
    return data


def commit_subject(raw, subject):
    # Inspect the literal object. A shallow checkout can omit the parent from rev-list.
    rows = raw.split(b'\n\n', 1)[0].splitlines()
    parents = [s[7:].decode() for s in rows if s.startswith(b'parent ')]
    require(parents == [subject['parent']], 'Unexpected parent list')
    require([s[5:].decode() for s in rows if s.startswith(b'tree ')] == [subject['tree']], 'Unexpected tree')
    require(sha(raw) == subject['rawCommitSha256'], 'Unexpected commit bytes')


def inventory(reader, root, subject, expected):
    require((root/'.git').is_dir() and not (root/'.git').is_symlink(), 'Local object store required')
    require(not (root/'.git/info/grafts').exists() and
            not reader.git(root, 'for-each-ref', 'refs/replace/'), 'Unexpected history overlay')
    # The pinned reader also verifies the literal HEAD, commit object ID, complete
    # Git tree and working bytes, including the two explicit checkout representations.
    files = reader.checkout(root)
    commit_subject(reader.git(root, 'cat-file', 'commit', subject['commit']), subject)
    require(files == expected and len(files) == 268, 'Subject roster')
    rows = [(p, r['mode'], r['blob'], r['size'], sha(reader.read_plain(root, p)))
            for p, r in sorted(files.items())]
    require(sha(json.dumps(rows, separators=(',', ':')).encode()) == subject['materializedInventorySha256'],
            'Checkout digest')
    # A staged edit can differ from HEAD even when every worktree byte matches.
    # Require the exact stage-zero mode/blob/path rows and ordinary tracked flags.
    index = root/'.git/index'
    require(index.is_file() and not index.is_symlink(), 'Local index required')
    expected_index = b''.join(f"H {row['mode']} {row['blob']} 0\t{name}\0".encode('utf-8')
                              for name, row in sorted(files.items()))
    require(reader.git(root, 'ls-files', '--stage', '-v', '-z') == expected_index, 'Git index drift')
    require(not reader.git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all',
                           '--ignored=matching'), 'Git worktree drift')
    return files


def compare(root):
    profile = json.loads(bound(Path('/review/profile.json'), PROFILE))
    bound(LOCK/'METHOD.md', profile['methodSha256'])
    bound(LOCK/'verify_employee_snapshot.py', profile['portableReaderSha256'])
    sys.path.insert(0, str(LOCK))
    import verify_employee_snapshot as reader
    require(reader.GRANTS == profile['authority'] == DENIED and profile['ownerApproval'] is None, 'Authority')
    trees = {k: json.loads(bound(LOCK/(k + '.json'), d)) for k, d in profile['treeRecords'].items()}
    subject = profile['subject']
    require(subject['commit'] == reader.MAIN == trees['main']['commit'] and
            subject['tree'] == trees['main']['tree'] == trees['118']['tree'] and
            subject['parent'] == reader.PREDECESSOR == trees['historical']['commit'] and
            trees['main']['parents'] == [subject['parent']] and
            trees['118']['commit'] == reader.PR_HEAD != reader.MAIN and
            trees['118']['parents'] == [trees['113']['commit']], 'Distinct recorded subjects')
    files = inventory(reader, root, subject, trees['main']['files'])
    old, app = trees['historical']['files'], trees['113']['files']
    packet = {p: r for p, r in trees['117']['files'].items() if p.startswith(reader.PACKET)}
    require(files == trees['118']['files'] and len(old) == 224 and len(app) == 225 and len(packet) == 37
            and app.keys() - old.keys() == {'.gitleaksignore'} and old.keys() <= app.keys()
            and sum(old[p] != app[p] for p in old) == 14, 'Unexpected source delta')
    require(all(files[p] == row for p, row in (app | packet).items()), 'Application or packet drift')

    # Import the unchanged projection only after authenticating the entire checkout.
    sys.path.insert(0, str(root/reader.CONTROL))
    import verify_integrated_source_v1 as proposal
    manifest, digest = proposal.read_manifest(root)
    proposal.check_adoption(proposal.v3.parse(reader.read_plain(root, proposal.ADOPTION)))
    policy = proposal.policy.load_policy()
    require(digest == profile['manifestSha256'] and proposal.policy.POLICY_SHA == profile['policySha256']
            and manifest['reviewedHead'] == trees['117']['commit'] and manifest['grants'] == DENIED
            and policy['authority'] == DENIED, 'Review-only policy required')
    gates = policy['frozenOriginalGateRows']
    require(len(gates) == len({r['path'] for r in gates}) == 58, 'Missing frozen controls')
    for row in gates:
        path = row['path']
        require(old[path] == files[path] and proposal.row(root, path) == row, 'Frozen control drift')
    additions = proposal.ADDED | {proposal.MANIFEST}
    require(len(additions) == 6 and app.keys() | packet.keys() | additions == files.keys(), 'Unbound additions')
    with proposal.projected_application(root) as (_, paths, comparison):
        require(paths == app.keys() and comparison['candidateCommit'] == trees['113']['commit'] != subject['commit']
                and comparison['exactV3']['historicalControls'] == 26 and
                all(value is False for value in comparison['grants'].values()), 'Comparison identity')
    require(inventory(reader, root, subject, files) == files, 'Source changed during comparison')
    return dict(subject=subject, repository=profile['repository'], repositoryId=profile['repositoryId'],
                recordedRef=profile['ref'], scope=profile['scope'], policySha256=profile['policySha256'],
                manifestSha256=digest, applicationComparisonOnly=comparison, sameTreeDifferentHead=reader.PR_HEAD,
                files=len(files), frozenControls=len(gates), policyPaths=len(packet), additions=len(additions),
                modifiedSinceParent=14, addedSinceParent=44, initialAndFinalInventoryMatch=True,
                initialAndFinalGitIndexAndWorktreeClean=True)


def report(root):
    base = dict(schema='employee-literal-main-source-v1', profileSha256=PROFILE, authority=DENIED,
                ownerApproval=None, actualRulesChecked=False, nativeExecution=False)
    try:
        evidence = compare(root)
    except Exception as failure:
        return 1, dict(base, status='INVALID', category=type(failure).__name__)
    return 2, dict(base, status='HOLD', sourceComparison=evidence)


if __name__ == '__main__':
    code, record = report(Path('/subject'))
    print(json.dumps(record, sort_keys=True, indent=2))
    sys.exit(code)

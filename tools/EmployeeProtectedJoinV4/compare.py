"""Compare one Employee product successor with the frozen review. Never launch or grant."""
from collections import Counter
from hashlib import sha512
import lzma
from xml.etree import ElementTree as ET

from tools.EmployeeProtectedReceiptV2.preflight import (
    Invalid, canonical, closed, decode, git_id, require, same, sha, source_inventory, tree_id, unpack,
)
from tools.EmployeeProtectedJoinV3.phase_receiver import classify
from tools.EmployeeProtectedJoinV3.trigger_equivalence_v1 import projection
from tools.EmployeeQualificationV1.runner import _reference


# Previously observed byte identities. These are comparison pins, never approvals.
INDEX = '9fe756bad16f4295f814ee1f3eb11d6c82f0e6e411eb6fede44a546e65158a3c'
EVENT = 'd1bbf2e6a1f4bc7c15664e78916fff300562bc7e8382500cfa578b551c3b1903'
EXCLUSIONS = 'a5c0d63bcfe2487e6422c262847802f5ae1c7df510fa6e8332b51bf8cc8e6f8d'
REQUESTS = {
    'push': 'c9c3b7bb01557af3888eb9e2d6e0637d9c76e13748814e03ac012468d1dbc583',
    'pull_request': '9c77a37868149b57c45ea0f74b24936275875fc68ef875bbc7d0afdc73a5dbc7',
}
EXPORTER = 'OpenTelemetry.Exporter.Prometheus.AspNetCore/'
OLD, NEW = EXPORTER + '1.14.0-beta.1', EXPORTER + '1.21.0-beta.1'
POWERSHELL = {'Legacy.Maliev.EmployeeService.Data/ScaffoldContext.ps1',
              'tooling/Test-EmployeeScaffoldContract.ps1'}


def digest(value):
    return sha(canonical(value))


def pinned(raw, expected):
    require(type(raw) is bytes and sha(raw) == expected, 'reviewed input')
    return raw


def original(data, method, documents):
    """Keep the three protected failures, two trigger sets and historical build profiles intact."""
    prior = {}
    for event, pin in REQUESTS.items():
        request = decode(pinned(documents[event + '.json'], pin))['request']
        plan = request['selectedPlan']
        closed(request['authority'])
        require(request['status'] == plan['status'] == 'HOLD' and not plan['executionGranted']
                and not plan['approvalAccepted'] and not request['originalGateSatisfied'], 'prior HOLD')
        same(plan['subject'], data['subject'], 'literal protected parent')
        # Use the original projection for controls, never the parent of the incoming PR.
        same(plan['reference'], _reference(data, method, event, 'main'), 'original triggers')
        prior[event] = request
    for key in ('source', 'dependencies', 'preservedFailures', 'priorExclusions'):
        same(prior['push'][key], prior['pull_request'][key], 'original request binding')
    request = prior['pull_request']
    jobs = request['preservedFailures']
    same(sorted(x['job'] for x in jobs.values()), sorted(data['retained']['originalFailureJobs']), 'parent failures')
    require(len(jobs) == 3 and all(x['nativeStarted'] is False and x['trxCount'] == 0
                                   for x in jobs.values()), 'failed preparation')
    return request


def commit(raw, identity):
    require(git_id(b'commit', raw) == identity['commit'], 'literal Git commit')
    if 'rawCommitSha256' in identity:
        pinned(raw, identity['rawCommitSha256'])
    parents = identity['parents'] if 'parents' in identity else [identity['parent']]
    lines = raw.partition(b'\n\n')[0].splitlines()
    require([line for line in lines if line.startswith((b'tree ', b'parent '))] ==
            [b'tree ' + identity['tree'].encode()] + [b'parent ' + k.encode() for k in parents],
            'commit ancestry')


def rows(files):
    return {name: dict(mode='100644', blob=git_id(b'blob', body), size=len(body))
            for name, body in files.items()}


def predecessor(documents, data, method):
    """Validate the literal protected parent before considering any child bytes."""
    old = decode(pinned(documents['prior-index.json'], data['packetIndexSha256']))
    identity = method['identity']
    control, parent = identity['historical'], data['subject']
    commit(documents['parent.commit'], parent)
    commit(pinned(documents['control.commit'],
                  '839c93232e2f9daba36d8bbbe98b685f8034c1e650e8857856f9da9ef467977c'), control)
    require(parent['parent'] == control['commit'] and parent['commit'] != identity['118']['commit']
            and parent['tree'] == identity['118']['tree'], 'control and protected identities')
    sources = []
    for name, role in [('main', parent), ('historical', control)]:
        path = 'source-' + name + '.zip'
        checkout = unpack(pinned(documents[path], old[path][1]), source=True)
        source = {k: v.replace(b'\r\n', b'\n') if k in POWERSHELL else v for k, v in checkout.items()}
        inventory = rows(source)
        require(tree_id(inventory) == role['tree'] and len(source) == identity[name]['rows'], 'prior Git tree')
        expected = parent['materializedInventorySha256'] if name == 'main' else data['predecessorInventorySha256']
        require(source_inventory(checkout, inventory) == expected, 'prior source profile')
        sources.append(source)
    return sources


def product_bytes(product, tools, documents, parent, index, files):
    """Check the Git bytes and the two PowerShell checkout forms separately."""
    subject, controller = index['subject'], index['controllerComparison']
    commit(documents['controller.commit'], controller)
    commit(documents['product.commit'], subject)
    commit(documents['merge.commit'], index['testedMerge'])
    require(subject['parent'] == index['protected']['commit'] and len(tools) == 71
            and digest(rows(tools)) == '4e208c488b00020030835dca42f9c40a5364e0ca5689522b86a40accb92b9259'
            and all(n.startswith('tools/Employee') for n in tools) and tools.keys().isdisjoint(parent)
            and tree_id(rows(parent | tools)) == controller['tree'], 'separate controller')
    record, observed = files['inventory.json'], files['checkout.json']
    same(record['subject'], subject, 'source subject')
    same(observed['subject'], subject, 'checkout subject')
    require(product.keys() == record['files'].keys() and len(product) == 277, 'product membership')
    actual = rows(product)
    same(actual, record['files'], 'product blobs')
    require(tree_id(actual) == subject['tree'], 'product tree')
    stage = b''.join(f"H 100644 {r['blob']} 0\t{k}\0".encode() for k, r in sorted(actual.items()))
    require(stage == documents['stage-zero'] and sha(stage) == observed['indexSha256']
            == record['expectedStageZeroSha256'], 'stage zero')
    literal = [(k, r['mode'], r['blob'], r['size'], sha(product[k])) for k, r in sorted(actual.items())]
    require(digest(literal) == observed['actualMaterializedInventorySha256']
            == record['gitMaterializedInventorySha256'], 'Git byte checkout')
    checkout = dict(product)
    for name in POWERSHELL:
        checkout[name] = product[name].replace(b'\n', b'\r\n')
    require(source_inventory(checkout, actual) == record['expectedCheckoutInventorySha256']
            == index['expectedHistoricalStyleCheckoutSha256'], 'expected checkout profile')


def source_profiles(parent, control, product, method, request, profile):
    changed = {n for n in parent if parent[n] != product[n]}
    added = product.keys() - parent.keys()
    delta = profile['parentDelta']
    require(len(changed) == len(added) == 9 and len(parent) - len(changed) == 259
            and changed == {r['path'] for r in delta['replacements']}
            and added == {r['path'] for r in delta['additions']}, 'application delta')
    layers = profile['projected']
    workflows = {n for n in product if n.startswith('.github/workflows/')}
    source = method['source']
    for group, names, count in [
        ('originalControls', {r['path'] for r in source['frozen']}, 58),
        ('workflows', workflows, 14), ('reviewPacket', set(source['retainedPacket']), 37),
        ('integration', set(source['integration']), 6),
        ('reviewedProof', set(layers['reviewedProof']['paths']), 10),
    ]:
        require(len(names) == count and sorted(names) == layers[group]['paths']
                and names <= parent.keys() - changed, 'frozen layer')
    for row in source['frozen']:
        name = row['path']
        require(control[name] == product[name] and sha(product[name]) == row['sha256'], 'control source')
    projections = [set(layers['v' + k + 'WithAdditions']['paths']) for k in ('3', '4')]
    require(projections[0] == control.keys() | added and projections[1] == projections[0] | {'.gitleaksignore'}
            and sha(product['.gitleaksignore']) == method['scanner']['fileSha256'], 'application profiles')
    pagination = profile['proposedPaginationRowsInOriginalOrder']
    order = [r['path'] for r in pagination]
    require(len(set(order)) == len(order) == 88 and changed <= set(order)
            and digest(order) == request['source']['paginationParser']['inputsSha256']
            and all(sha(product[r['path']]) == r['sha256'] for r in pagination), 'pagination bindings')
    dep = request['source']['dependency']
    conflicts = [n for n in dep['rows'] if product[n] != control[n]]
    require(conflicts == dep['conflicts'] == [n for n in dep['rows'] if parent[n] != control[n]]
            and len(conflicts) == 5
            and dep['firstRefusal'] == profile['originalFirstRefusal'] == 'Directory.Build.props',
            'original refusal')


def packages(request, source, graph, archive):
    """Compare each local source target, retaining the original Defaults exporter."""
    refs = request['dependencies']['packageReferences']
    protected = decode(pinned(source, refs['currentSourceSha256']))['protectedLocalGraph']
    before, historical = refs['currentLocalObservation'], refs['historicalReconstruction']
    addition = dict(bytes=len(archive), sha256=sha(archive), sha512=sha512(archive).hexdigest())
    same(graph['addedToLocalSourceGraph'], {NEW: addition}, 'exporter archive')
    after = before | {NEW: addition}
    common = after.keys() & historical.keys()
    require(len(before) == 155 and OLD in before and NEW not in before and len(common) == 72
            and all(after[k] == historical[k] for k in common)
            and digest(after) == graph['proposedLocalArchiveSha256'], 'local package identities')
    current = graph['comparison']['source']
    require(current['resolvedPackageHashes'].keys() == after.keys() and graph['hostedGraphObserved'] is False,
            'local package set')
    targets = {}
    for project, info in protected.items():
        for tfm, record in info['targets'].items():
            names = set(record['identities'])
            if project in ('Legacy.Maliev.EmployeeService.Api', 'Legacy.Maliev.EmployeeService.Tests'):
                names.remove(OLD)
                names.add(NEW)
            if project == 'Legacy.Maliev.ServiceDefaults':
                require(OLD in names and NEW not in names, 'Defaults exporter')
            targets[project + ' / ' + tfm] = sorted(names)
    same(targets, {k: r['actual'] for k, r in current['targets'].items()}, 'per-target dependency graph')


def historical_reports(documents, method, phases, cases):
    """Classify only original #112 reports. No execution or replacement of earlier outcomes."""
    counts = Counter()
    for number, record in method['priorArtifacts'].items():
        if record['pr'] != '112':
            continue
        members = unpack(pinned(documents[number + '.zip'], record['digest']))
        for key, old in record['phases'].items():
            name = old['phase']
            raw = pinned(members[f'{name}/{name}.trx'], old['trxSha256'])
            root = ET.fromstring(raw)
            tests = {d.get('id'): d.find('{*}TestMethod') for d in root.findall('./{*}TestDefinitions/{*}UnitTest')}
            results = root.findall('./{*}Results/{*}UnitTestResult')
            outcomes = {r.get('testId'): r.get('outcome') for r in results}
            same(outcomes, cases[key]['archivedOutcomes'], 'historical results')
            phase = phases[key]
            require(len(outcomes) == len(results) == phase['selected'] and outcomes.keys() == tests.keys(),
                    'original report size')
            kinds = Counter(classify(r, key.split('/')[1], tests[r.get('testId')])
                            for r in results if r.get('outcome') == 'Failed')
            same(dict(kinds), phase['categories'], 'failure categories')
            require(sum(kinds.values()) == phase['failed'] == old['baselineFailureNoticesJoined']
                    and phase['exit'] == int(bool(kinds)), 'historical classification')
            counts.update(outcomes.values())
    same(dict(counts), {'Passed': 834, 'Failed': 194}, 'preserved historical outcomes')


def triggers(data, method, phases, cases):
    """Keep all original phase selections and overlapping reader positions."""
    retained = cases['retainedPhases']
    require(phases.keys() == retained.keys() == method['phases'].keys() and len(phases) == 10,
            'required phase roles')
    current = []
    for key, phase in phases.items():
        old, evidence = method['phases'][key], retained[key]
        for label in ('filter', 'selected', 'categories', 'failed', 'exit', 'baselineFailureNoticesJoined'):
            same(phase[label], old[label], 'original phase')
        require(evidence['filter'] == phase['filter'] and evidence['line'] == phase['sourceLine']
                and evidence['parserSha256'] == phase['parserSha256']
                and evidence['rosterSha256'] == phase['rosterSha256'], 'source selectors')
        outcomes = evidence['archivedOutcomes']
        require(len(outcomes) == phase['selected'] and outcomes.keys() <= cases['testIds'].keys(),
                'case identity')
        if key.startswith('current/'):
            require(set(outcomes.values()) == {'Passed'}, 'current reference outcomes')
            current.extend(outcomes)
    require(len(current) == 1705 and len(set(current)) == data['currentDistinctNamedCases'] == 1586
            and len(cases['testIds']) == 2455, 'focused versus ordinary positions')


def event(record, data, index):
    head, merge = record['head'], record['merge']
    base, subject = data['subject']['commit'], index['subject']
    same(head, dict(sha=subject['commit'], tree=subject['tree'], parents=[base]), 'actual PR head')
    same(merge, dict(sha=index['testedMerge']['commit'], tree=subject['tree'],
                     parents=[base, head['sha']]), 'separate test merge')
    require(record['protected'] and record['main'] == base and record['pr']['number'] == index['draftPr'] == 132
            and data['repositoryId'] == index['repositoryId'] and data['repository'] == index['repository']
            and record['pr']['merge_commit_sha'] == merge['sha'], 'protected event')
    jobs = {}
    for run in record['runs']:
        require(run['event'] == 'pull_request' and run['head_sha'] == head['sha']
                and run['pulls'] == [[132, head['sha'], base]] and run['run_attempt'] == 1, 'observed run')
        for job in run['jobs']:
            require(job['name'] not in jobs and job['run_id'] == run['id']
                    and job['head_sha'] == head['sha'], 'observed job')
            jobs[job['name']] = (run['workflow_id'], job['conclusion'], job['id'])
    focused = data['contexts']['focused']
    require(len(jobs) == 5 and len(focused) == 4 and jobs['validate / validate'][1] == 'success'
            and all(jobs[r['name']][:2] == (r['workflowId'], 'failure') for r in focused.values()),
            'four failed PR jobs')
    return {lane: jobs[r['name']][2] for lane, r in focused.items()}


def exclusions(documents, request, prior, cases):
    """Check the cumulative inventory including the unsuccessful local attempt."""
    all_ids = decode(pinned(documents['all-exclusions.json'], EXCLUSIONS))
    remaining = set(all_ids)
    require(len(all_ids) == len(remaining) == 49266 and all_ids == sorted(remaining)
            and prior <= remaining and remaining.isdisjoint(sha(k.encode()) for k in cases['testIds']),
            'known exclusions')
    for name, count, pin in (
        ('since-frozen.json', 5605, '3dfe8e9ee6a7bd0fc6ed30f9a5d260fa0589e0bf77e395b0ebd9e9165b42e8cb'),
        ('literal.json', 2636, '75030d8d64b4a9459fda3e98fb9b966faf3c6e8f9157b2b0703bbee5f0750ab0'),
        ('attempt-01.json', 2457, '0d4c3c3cd5676b41fa77acda7189dcdb95a0638eb63a6588184e68288d189e53'),
        ('attempt-02.json', 2457, 'f3055598a37bed870d3c1bc88c592f5bb1d2485b1389a3aff1f2e5691173c79a'),
    ):
        group = set(decode(pinned(documents[name], pin)))
        require(len(group) == count and group <= remaining, 'reused or missing observations')
        remaining -= group
    require(prior <= remaining and len(remaining) == 36111
            and digest(sorted(remaining)) == request['priorExclusions']['combinedCanonicalSha256'],
            'frozen replay inventory')


RECORDS = ('inventory.json', 'checkout.json', 'projections.json', 'graphs.json.xz', 'cases.json.xz')
REQUIRED = set(RECORDS) | {
    'hold', 'method.json', 'push.json', 'pull_request.json', 'index.json', 'prior-index.json',
    'source-main.zip', 'source-historical.zip', 'source-graph.json', 'exporter.nupkg', 'observed.json',
    'control.commit', 'parent.commit', 'product.commit', 'controller.commit', 'merge.commit', 'stage-zero',
    '17630305750.zip', '17630410883.zip', '17630765313.zip',
    'since-frozen.json', 'literal.json', 'attempt-01.json', 'attempt-02.json', 'all-exclusions.json',
}


def compare(documents, *, product, tools):
    """Pure comparison of pre-collected bytes. No input can confer a grant or replace a result."""
    try:
        require(type(documents) is dict and documents.keys() == REQUIRED, 'review inputs')
        require(all(type(group) is dict and all(type(k) is str and type(v) is bytes for k, v in group.items())
                    for group in (documents, product, tools)), 'byte maps')
        data, method, phases, prior = projection(documents['hold'], documents['method.json'])
        request = original(data, method, documents)
        parent, control = predecessor(documents, data, method)
        index = decode(pinned(documents['index.json'], INDEX))
        same(index['protected'], data['subject'], 'protected identity')
        files = {}
        for name in RECORDS:
            raw = pinned(documents[name], index['files'][name]['sha256'])
            files[name] = decode(lzma.decompress(raw) if name.endswith('.xz') else raw)
        product_bytes(product, tools, documents, parent, index, files)
        source_profiles(parent, control, product, method, request, files['projections.json'])
        packages(request, documents['source-graph.json'], files['graphs.json.xz'], documents['exporter.nupkg'])
        cases = files['cases.json.xz']
        triggers(data, method, phases, cases)
        historical_reports(documents, method, phases, cases['retainedPhases'])
        failed = event(decode(pinned(documents['observed.json'], EVENT)), data, index)
        exclusions(documents, request, prior, cases)
    except Invalid:
        raise
    except Exception:
        raise Invalid('invalid comparison input') from None
    return dict(status='HOLD', comparison='untrusted-consistency-only', authority=data['authority'],
                qualification=None, executionGranted=False, equivalenceApproved=False,
                control=data['subject']['parent'], protected=data['subject']['commit'],
                product=index['subject']['commit'], controllerBase=index['controllerComparison']['commit'],
                testMerge=index['testedMerge']['commit'], preservedMainFailures=data['retained']['originalFailureJobs'],
                preservedPrFailures=failed, excludedIdentities=49266, exclusionDigest=EXCLUSIONS)

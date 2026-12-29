"""Untrusted phase comparison for Employee #98. No native, workflow or approval interface."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re
from uuid import UUID
from xml.etree import ElementTree as ET

HOLD = '363f0d1f51addb83fb238f1be4dc6bb4bcbc00f168d26853e7c3c4ff5de95eef'
RETIRED_IDS = '89d5025d2ff7da8e5e9898a20e71727b33a43c44e7f76e194b8e4e71f827c92c'
SUBJECT_DATE = datetime.fromisoformat('2026-12-24T00:41:56+00:00')
NS = '{http://microsoft.com/schemas/VisualStudio/TeamTest/2010}'
ZERO = 'error timeout aborted inconclusive passedButRunAborted notRunnable notExecuted disconnected warning completed inProgress pending'.split()
ASSEMBLY = 'Legacy.Maliev.EmployeeService.Tests.dll'
PAGINATION = 'current/pagination/candidate'
FOCUSED_ORIGIN = frozenset(('run','attempt','job','event','githubSha','head','contextSha256','buildSource',
                            'controlSource','parserProcessSha256','parserSha256','manifestSha256',
                            'buildSha256','trxSha256','receiptSha256'))


@dataclass(frozen=True)
class FocusedInputs:
    """Independent observations of the pagination verifier and the candidate build."""
    origin: dict
    manifest: bytes
    build_log: bytes


@dataclass(frozen=True)
class Observation:
    """From independent custody. Times must bound this phase, not the full qualification."""
    trx: bytes
    parser_receipt: dict
    native_exit: int
    parser_sha256: str
    roster_sha256: str
    case_filter: str
    start: datetime
    end: datetime
    focused: FocusedInputs | None = None
    # The observed first six argv elements, not tokens inferred from a TRX or workflow.
    timeout_prefix: tuple[str, ...] | None = None


def require(expected, message):
    if not expected:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def plan(hold):
    require(type(hold) is bytes and sha(hold) == HOLD, 'wrong preflight')
    projection = json.loads(hold)['executionProjection']
    phases = {p['identity']: p for track in projection['tracks'].values()
              for group in track['jobs'].values() for p in group['phases']}
    return phases, frozenset(projection['retained']['excludedPriorTrxSha256'])


def one(node, tag):
    items = node.findall(NS + tag)
    require(len(items) == 1, 'missing or repeated '+tag)
    return items[0]


def guid(node, field):
    text = node.attrib[field]
    u = UUID(text)
    require(u.int and str(u) == text, 'empty or noncanonical GUID')
    return text


def stamp(text):
    """Compare the UTC microsecond and the remaining .NET tick without losing precision."""
    match = re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.]([0-9]{1,7}))?'
                         r'(?:Z|[+-](?:(?:0[0-9]|1[0-3]):[0-5][0-9]|14:00))', text)
    require(match, 'invalid TRX timestamp')
    try:
        utc = datetime.fromisoformat(text).astimezone(timezone.utc)
    except OverflowError:
        raise ValueError('invalid TRX timestamp') from None
    return utc, int((match[1] or '').ljust(7,'0')[6])


def classify(row, lane, method):
    error = one(one(row, 'Output'), 'ErrorInfo')
    message = one(error, 'Message').text or ''
    fqn = method.attrib['className']+'.'+method.attrib['name']
    require(fqn in (one(error, 'StackTrace').text or ''), 'failure location')
    if lane in ('address','signature'):
        require(fqn.endswith('.CandidateMatchesSource') and
                message.startswith('Assert.Throws() Failure: No exception was thrown'), 'input rejection')
        return 'expected-'+lane+'-input-rejection'
    require(lane == 'metadata', 'unexpected failure')
    if fqn.endswith('.ConsumedField_MatchesPublicTypedReader'):
        field = re.search(r'\(field: "([A-Za-z0-9]+)",', row.attrib['testName'])
        require(field and re.match(r'System\.Text\.Json\.JsonException\s*:', message) and
                'The JSON value could not be converted to ' in message and
                'Path: $.'+field[1]+' |' in message, 'consumed field')
        return 'native-consumed-primitive-path'
    require(fqn.endswith('.OccurrenceOrder_MatchesNullIgnoringProjection') and
            message.startswith('Assert.Equal() Failure:') and 'Expected: "first"' in message and
            re.search(r'Actual:\s+null(?:\s|$)',message), 'ordered null')
    return 'ordered-null-overwrite'


def check_runtime(root, summary, role, expected):
    """Compare the adapter report. Only a separately observed process can identify loaded files."""
    output = one(summary,'Output')
    stdout = one(output,'StdOut')
    # Older pagination reports carry real per-case streams. They belong to the
    # result, never to the session, and cannot replace its adapter banner.
    outputs = root.findall('/'.join(NS+t for t in ('Results','UnitTestResult','Output'))) + [output]
    require(set(root.iter(NS+'Output'))==set(outputs), 'misplaced output')
    for channel in ('StdOut','StdErr'):
        declared = {stream for node in outputs for stream in node.findall(NS+channel)}
        require(set(root.iter(NS+channel))==declared, 'misplaced stream')
    require(len(stdout)==0 and stdout.text, 'runtime output')
    require(len(output.findall(NS+'StdErr'))<=1, 'repeated summary stderr')
    # Only session streams and plain notices carry text. Do not interpret
    # per-case output or incidental mentions of the adapter in a notice.
    for node in summary.iter():
        if node.tag in (NS+'StdOut', NS+'StdErr', NS+'Text'):
            require(len(node)==0, 'nested summary text')
        elif node.tag!=NS+'RunInfo' or len(node):
            require(not (node.text or '').strip(), 'mixed summary content')
        require(not (node.tail or '').strip(), 'mixed summary content')
    lines = stdout.text.splitlines()
    require(sum(text.count('VSTest Adapter') for text in output.itertext())==1, 'runtime report count')
    # The reviewed adapter and Linux x64 output are common to the two tracks.
    banner = re.fullmatch(
        r'\[xUnit\.net [0-9]{2}:[0-5][0-9]:[0-5][0-9]\.[0-9]{2}\] xUnit\.net VSTest Adapter '
        r'v3\.1\.4\+50e68bbb8b \(64-bit \.NET ((?:10|11)\.0\.(?:0|[1-9][0-9]*))\)', lines[0])
    require(banner and role in ('historical','current'), 'runtime adapter report')
    version = banner[1]
    require(version.startswith('10.0.' if role=='historical' else '11.0.')
            and (expected is None or version==expected), 'reported runtime')


def inspect(spec, data, *, expected_runtime=None, excluded=frozenset()):
    """Compare a single raw member. This function also accepts prior data for historical replay."""
    role,lane,phase = spec['identity'].split('/')
    require(type(data) is bytes and 0 < len(data) <= 4*1024**2, 'TRX size')
    text = data.decode('utf-8-sig')
    require('\x00' not in text and '<!DOCTYPE' not in text.upper() and '<!ENTITY' not in text.upper(), 'TRX encoding')
    root = ET.fromstring(text)
    require(root.tag == NS+'TestRun' and all(e.tag.startswith(NS) for e in root.iter()), 'native TRX namespace')
    # Keep the three original typed phase parsers' bound, independent of pagination.
    if lane!='pagination':
        require(sum(1 for _ in root.iter())<=30000, 'TRX element bound')
    # A matching row is insufficient if a second record sits outside its original container.
    for path in ('TestRun', 'Times', 'TestDefinitions', 'TestDefinitions/UnitTest/Execution',
                 'TestDefinitions/UnitTest/TestMethod', 'TestEntries', 'Results', 'ResultSummary',
                 'ResultSummary/Counters', 'ResultSummary/RunInfos', 'ResultSummary/RunInfos/RunInfo',
                 'ResultSummary/RunInfos/RunInfo/Text', 'Results/UnitTestResult/Output/ErrorInfo'):
        tags = [NS+part for part in path.split('/')]
        local = [root] if path=='TestRun' else root.findall('/'.join(tags))
        require(local==list(root.iter(tags[-1])), 'misplaced '+path)
    ids = {guid(root,'id')}
    times = one(root,'Times')
    start,creation,queued,end = (stamp(times.attrib[x]) for x in ('start','creation','queuing','finish'))
    require(start <= creation <= queued <= end, 'native session order')
    count = spec['selected']
    def rows(group, tag):
        entries = list(one(root, group))
        require(entries == list(root.iter(NS+tag)) and len(entries)==count, 'unexpected '+tag)
        return entries
    definitions = {guid(d,'id'):d for d in rows('TestDefinitions','UnitTest')}
    links = {guid(e,'testId'): guid(e,'executionId') for e in rows('TestEntries','TestEntry')}
    require(len(definitions)==len(links)==count, 'duplicate definitions or entries')
    roster, failed, categories = [], [], Counter()
    framework = 'net10.0' if role=='historical' else 'net11.0'
    results = rows('Results','UnitTestResult')
    host = results[0].get('computerName','') if results else ''
    require(host.strip() and all(row.get('computerName')==host for row in results), 'test host')
    assembly = None
    for result in results:
        key, execution = guid(result,'testId'), guid(result,'executionId')
        d = definitions.pop(key, None)
        require(d is not None and execution not in ids and execution==links.pop(key,None)
                ==guid(one(d,'Execution'),'id')==result.get('relativeResultsDirectory'), 'test execution join')
        ids.add(execution)
        method = one(d,'TestMethod')
        if assembly is None:
            assembly = PurePosixPath(method.get('codeBase',''))
            require(assembly.is_absolute() and '..' not in assembly.parts and
                    assembly.parts[-5:]==('Legacy.Maliev.EmployeeService.Tests','bin','Release',framework,ASSEMBLY),
                    'test assembly')
        require(method.get('codeBase')==str(assembly) and
                d.get('storage','').casefold()==str(assembly).casefold() and
                method.get('adapterTypeName')=='executor://xunit/VsTestRunner3/netcore/', 'test assembly')
        name,outcome = result.attrib['testName'],result.attrib['outcome']
        signature = [method.attrib['className'],method.attrib['name']]
        require(name==d.attrib['name'] and name.split('(',1)[0].rsplit('.',1)==signature
                and outcome in ('Passed','Failed'), 'test name or outcome')
        require(start <= stamp(result.attrib['startTime']) <= stamp(result.attrib['endTime']) <= end, 'case time')
        roster.append([name,outcome,key] if lane=='pagination' else [name,outcome,*signature])
        if outcome=='Failed':
            failed.append(name)
            categories[classify(result,lane,method)] += 1
    require(sha(canonical(sorted(roster)))==spec['orderedNameOutcomeAndMethodOrPaginationIdSha256'], 'phase roster')
    require(dict(categories)==spec['categories'] and len(failed)==spec['failed']==len(list(root.iter(NS+'ErrorInfo'))),
            'failure classes')
    summary = one(root,'ResultSummary')
    if lane!='pagination':
        groups = summary.findall(NS+'RunInfos')
        require(len(groups)<=1 and all(item.tag==NS+'RunInfo' for group in groups for item in group),
                'failure notice collection')
        require(all(len(row.findall(NS+'Output'))<=1 for row in results), 'repeated result output')
    totals = dict.fromkeys(ZERO, '0')
    totals.update(total=str(count),executed=str(count),passed=str(spec['passed']),failed=str(spec['failed']))
    require(one(summary,'Counters').attrib==totals and summary.get('outcome') in
            (('Failed',) if failed else ('Completed','Passed')), 'TRX counters or summary')
    notices = []
    for info in root.iter(NS+'RunInfo'):
        require(info.get('computerName')==host, 'test host')
        if not failed:
            require(info.get('outcome') in ('Completed','Information','Passed'), 'unexpected error')
            require(not any(re.search(r'\[xUnit\.net [^\]]+\] xUnit\.net VSTest Adapter ', text)
                            for text in info.itertext()), 'runtime banner in notice')
            continue
        text = one(info,'Text')
        require(len(info)==1 and len(text)==0, 'failure notice shape')
        match = re.fullmatch(r'\[xUnit\.net [0-9]{2}:[0-5][0-9]:[0-5][0-9]\.[0-9]{2}\] {5}(.+) \[FAIL\]',
                             text.text or '')
        require(info.get('outcome')=='Error' and match, 'failure notice')
        notices.append(match[1])
    require(sorted(notices)==sorted(failed) and len(notices)==spec['baselineFailureNoticesJoined'], 'notice join')
    receipt = {k:spec[k] for k in ('passed','failed','selected','categories','baselineFailureNoticesJoined')}
    receipt.update(phase=phase,trxSha256=sha(data),measured=True,executionGranted=False,
                   runtimeQualified=False,sdkGranted=False)
    if lane=='pagination':
        receipt['strictTrxStructure']=dict(selectedCount=count,summaryOutcome=summary.attrib['outcome'],
                                           executionBijection=True,all13NonpassingCountersZero=True)
    # Process observations have microsecond precision. Require full containment
    # including a final fractional microsecond, without changing observed times.
    try:
        bound = end[0] + timedelta(microseconds=1 if end[1] else 0)
    except OverflowError:
        raise ValueError('unrepresentable TRX finish') from None
    identities = frozenset(sha(i.encode('ascii')) for i in ids)
    # Preserve the original rejection reasons even when an older patch also differs.
    require(receipt['trxSha256'] not in excluded, 'retired raw TRX')
    require(excluded.isdisjoint(identities), 'reused session or execution')
    check_runtime(root,summary,role,expected_runtime)
    return receipt, identities, start[0], bound


def focused_build(raw):
    """Match the original verify() build controls on the observed, archive-bound log."""
    require(type(raw) is bytes and 0 < len(raw) <= 4*1024**2, 'focused build bytes')
    build = raw.decode('utf-8')
    require('Build succeeded.' in build and re.search(r'0 Warning\(s\)',build)
            and re.search(r'0 Error\(s\)',build)
            and not re.search(r'\b[1-9]\d* (?:Warning|Error)\(s\)',build), 'focused strict Release')


def focused_result(output, *, run, github_sha, behavior, trx_sha256, structure):
    """Compare the exact original proof. Never replace it with the phase projection."""
    require(type(run) is int and run > 0 and type(output) is dict, 'focused run or output')
    require(all(type(value) is str and re.fullmatch('[0-9a-f]{40}',value) and value != '0'*40
                for value in (github_sha,behavior)), 'focused source identity')
    require(type(trx_sha256) is str and re.fullmatch('[0-9a-f]{64}',trx_sha256)
            and type(structure) is dict and structure.get('summaryOutcome') in ('Passed','Completed')
            and canonical(structure)==canonical(dict(selectedCount=49,summaryOutcome=structure['summaryOutcome'],
                                                    executionBijection=True,all13NonpassingCountersZero=True)),
            'focused raw projection')
    expected = dict(actualFocusedPassed=49,failed=0,skipped=0,trxSha256=trx_sha256,
                    original49IdentitiesExact=True,strictTrxStructure=structure,
                    behaviorHead=behavior,githubSha=github_sha,runId=str(run),strictRelease0WE=True,
                    full437AcceptedByThisFocusedRun=False,consumerAccepted=False,mutantsExecuted=False)
    require(canonical(output)==canonical(expected), 'original focused parser output')


def check_timeouts(hold, route_seconds, prefixes):
    """Compare the ten direct timeout declarations without interpreting a shell."""
    specs, _ = plan(hold)
    require(type(route_seconds) is dict and route_seconds.keys()==specs.keys(),
            'all ten phase limits required')
    require(type(prefixes) is dict and prefixes.keys()==specs.keys(),
            'all ten timeout declarations required')
    for name, spec in specs.items():
        seconds = route_seconds[name]
        require(type(seconds) is int and seconds>0, 'positive route seconds required')
        limit = min(spec['nativeTimeoutSeconds'], seconds)
        prefix = prefixes[name]
        require(type(prefix) is tuple and len(prefix)==6 and all(type(arg) is str for arg in prefix)
                and prefix[:3]==('timeout','--signal=TERM','--kill-after=15s')
                and prefix[4:]==('dotnet','test'), 'native timeout declaration')
        duration = prefix[3]
        require(len(duration)<=len(str(limit))+1 and re.fullmatch(r'[1-9][0-9]*s', duration)
                and int(duration[:-1])<=limit, 'native timeout outside phase limit')


def timeout_budget(hold, route_seconds, prefixes, job_minutes, placements):
    """Report native test capacity only. No workflow parsing, execution or approval."""
    check_timeouts(hold, route_seconds, prefixes)
    specs, _ = plan(hold)
    jobs = {}
    for name in specs:  # Preserve the phase order in the pinned plan.
        jobs.setdefault(name.rsplit('/',1)[0], []).append(name)
    require(type(job_minutes) is dict and job_minutes.keys()==jobs.keys()
            and all(type(m) is int and m>0 for m in job_minutes.values()), 'seven job limits required')
    require(type(placements) is dict and placements.keys()==specs.keys(), 'ten phase placements required')

    def budget(minutes, names):
        seconds = 60*minutes
        native = sum(int(prefixes[name][3][:-1]) for name in names)
        # The validated argv has --kill-after=15s per command. Show this separately
        # from the execution limits. Neither number measures actual elapsed time.
        return dict(phases=tuple(names), seconds=seconds, nativeSeconds=native,
                    remainingSeconds=seconds-native, afterGraceSeconds=seconds-native-15*len(names))

    result = {}
    for job,names in jobs.items():
        steps = {}
        previous = 2  # Step 1 is GitHub's setup, never a test command.
        for name in names:
            pair = placements[name]
            require(type(pair) is tuple and len(pair)==2 and all(type(n) is int and n>0 for n in pair),
                    'native step number and minutes')
            step, minutes = pair
            require(step>=previous, 'native step order')
            previous = step
            limit, members = steps.setdefault(step, (minutes,[]))
            require(limit==minutes, 'inconsistent shared step limit')
            members.append(name)
        result[job] = budget(job_minutes[job],names)
        result[job]['steps'] = {n:budget(limit,members) for n,(limit,members) in steps.items()}
    return dict(status='HOLD', executionGranted=False, jobs=result)


def match_observation(item, receipt, start, end):
    require(type(item.start) is type(item.end) is datetime and item.start.utcoffset() is not None
            and item.end.utcoffset() is not None and item.start <= start <= end <= item.end,
            'outside observed phase')
    # Only inspect() for pagination produces strictTrxStructure. Its internal counts
    # are independently checked against the fixed roster and raw 49-case bijection.
    if 'strictTrxStructure' in receipt:
        extra = item.focused
        require(type(extra) is FocusedInputs and type(extra.origin) is dict and extra.origin.keys()==FOCUSED_ORIGIN
                and type(extra.manifest) is bytes and sha(extra.manifest)==item.roster_sha256,
                'focused manifest and origin')
        focused_build(extra.build_log)
        # The caller has pinned the exact manifest via the #125 plan.
        manifest = json.loads(extra.manifest)
        require(type(manifest) is dict and 'behaviorHead' in manifest, 'focused behavior')
        focused_result(item.parser_receipt,run=extra.origin['run'],github_sha=extra.origin['githubSha'],
                       behavior=manifest['behaviorHead'],trx_sha256=receipt['trxSha256'],
                       structure=receipt['strictTrxStructure'])
    else:
        require(item.focused is None and type(item.parser_receipt) is dict
                and canonical(receipt)==canonical(item.parser_receipt),'original parser receipt')


def compare(hold, retired, batch, *, later_exclusions, route_seconds=None):
    """Reject replays before a separate review of provenance, workflow, guards, packages and authority."""
    specs, old_raw = plan(hold)
    tracks = json.loads(hold)['executionProjection']['tracks']
    require(type(batch) is dict and batch.keys()==specs.keys(), 'all ten phases required')
    require(type(retired) is bytes and sha(retired)==RETIRED_IDS, 'retired identity inventory')
    require(type(later_exclusions) is frozenset and all(re.fullmatch('[0-9a-f]{64}',i) for i in later_exclusions),
            'later raw and identifier exclusions')
    seen = set(retired.decode('ascii').splitlines()) | old_raw | later_exclusions
    compared = {}
    for name, spec in specs.items():
        item = batch[name]
        require(type(item) is Observation and type(item.native_exit) is int and item.native_exit==spec['exit']
                and item.parser_sha256==spec['parserSha256'] and item.roster_sha256==spec['rosterSha256']
                and item.case_filter==spec['filter'], 'phase inputs')
        # A fresh comparison must use the pinned projection. An archived SDK label
        # cannot establish the patch selected by the runtime in that job.
        expected = tracks[name.split('/')[0]]['toolchain']['runtime']
        receipt, ids, start, end = inspect(spec,item.trx,expected_runtime=expected,excluded=seen)
        raw = receipt['trxSha256']
        match_observation(item,receipt,start,end)
        require(SUBJECT_DATE <= item.start, 'phase predates protected source')
        seen.update(ids | {raw})
        compared[name]=raw
    # Archived report comparison retains its original rejection reasons. A complete
    # comparison additionally requires the actual timeout prefix for every phase.
    check_timeouts(hold, route_seconds, {name:item.timeout_prefix for name,item in batch.items()})
    return dict(scope='untrusted-phase-comparison-only', digests=compared, qualification=None,
                provenanceVerified=False, executionGranted=False, deploymentGranted=False, admissionGranted=False)

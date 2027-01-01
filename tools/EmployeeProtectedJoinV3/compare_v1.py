"""Compare independently captured data for the protected Employee plan. No discovery, trust or activation."""
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath
import re

from tools.EmployeeProtectedReceiptV2.preflight import Invalid, canonical, decode, require, same, sha, unpack
from . import phase_receiver as phase
from . import unittest_output as output
from .join_v1 import check_artifact, check_job, check_phase_window, check_upload, clock, number, source_jobs, utc_instant
from .trigger_equivalence_v1 import additional_calls, compare_controls, projection, reference_calls


@dataclass(frozen=True)
class Process:
    identity: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class RouteLimits:
    """Independently reviewed policy identity and per-phase caps in seconds."""
    policy_sha256: str
    seconds: dict[str, int]


@dataclass(frozen=True)
class Control:
    """Actual named invocation and, for count-only scripts, the earlier measured original."""
    named: output.Invocation
    original: output.Invocation | None = None
    executable: str | None = None


@dataclass(frozen=True)
class Evidence:
    """Already selected raw observations for one measured job, with no live access."""
    source: bytes
    run: dict
    pull_request: dict | None
    job: dict
    upload: dict
    artifact: dict
    archive: bytes
    context: dict
    phases: dict
    parser_processes: dict
    control_processes: dict
    # Earlier, transport-only archive comparisons lack individual control recordings.
    control_invocations: dict | None = None


def digest(value, length=64):
    require(type(value) is str and re.fullmatch('[0-9a-f]{'+str(length)+'}',value)
            and value!='0'*length, 'invalid digest')
    return value


def layout(data):
    return {role+'/'+lane:tuple(p['identity'] for p in job['phases'])
            for role,track in data['tracks'].items() for lane,job in track['jobs'].items()}


def control_placement(key, job):
    """A reviewed split may place the metadata pagination call in the dedicated current lane."""
    if key=='dependency':
        allowed = job.startswith('current/')
    elif key.startswith('historical/'):
        allowed = job==key.rsplit('/',1)[0]
    else:
        origin, _, suite = key.split('/')
        allowed = job in ('current/'+origin,'current/'+suite)
    require(allowed,'wrong control job')


def check_placements(data, calls, placements):
    require(type(placements) is dict and placements.keys()==calls.keys(),'exact control invocation set')
    lanes = layout(data)
    for key, job in placements.items():
        require(job in lanes,'unknown control job')
        control_placement(key,job)
    for lane, details in data['tracks']['current']['jobs'].items():
        require(any(job=='current/'+lane and key.endswith('/'+lane)
                    and len(calls[key].names)==details['laneControls'] for key,job in placements.items()),
                'uncovered projected lane')


def compare_transport(flow, run, pull_request):
    """The transport is observed separately from the original trigger being compared."""
    event, branch, pr = flow['event'],flow['branch'],flow['pullRequest']
    events = flow['definition']['on']
    require(type(events) is dict and event in events and type(branch) is str and branch.strip(),
            'undeclared event or empty branch')
    if event=='pull_request':
        require(type(pr) is dict and set(pr)=={'number','base'} and type(pull_request) is dict,
                'missing PR or base')
        number(pr['number'])
        linked = pull_request
        same([linked[k] for k in ('number','base','head','head_sha','head_repo_id')],
             [pr['number'],pr['base'],branch,flow['head'],run['head_repo']['id']],'PR source')
        require(clock(linked['created_at']) <= clock(run['created_at']) and
                (linked['closed_at'] is None or clock(run['created_at']) <= clock(linked['closed_at'])),
                'PR time')
        base_sha = digest(linked.get('base_sha'),40)
        if run['pull_requests']!=[]:
            same(run['pull_requests'],[dict(number=pr['number'],ref=pr['base'],head=flow['head'],branch=branch,
                                           base=base_sha)],'recorded PR link')
        target = pr['base']
    else:
        require(event in ('push','workflow_dispatch') and pr is None and pull_request is None
                and run['pull_requests']==[],'different transport')
        target = branch
    if event!='workflow_dispatch':
        options = events[event]
        require(type(options) is dict and type(options.get('branches')) is list
                and target in options['branches'] and 'branches-ignore' not in options,
                'undeclared target branch')


def compare_registration(data, registered, evidence):
    """Check a post-run custody map against GitHub metadata, including the exact reviewed source projection."""
    run, job = evidence.run, evidence.job
    flow = registered['workflow']
    require(set(flow)=={'id','path','head','branch','event','pullRequest','definition','sha256'},
            'workflow binding fields')
    repo = {'id':data['repositoryId'],'full_name':data['repository']}
    same(run['repository'],repo,'run repository')
    same(run['head_repo'],repo,'head repository')
    require(type(evidence.source) is bytes and sha(evidence.source)==flow['sha256'],'workflow bytes')
    require(type(flow['path']) is str and re.fullmatch(r'\.github/workflows/[A-Za-z0-9_.-]+\.ya?ml',flow['path']),
            'workflow path')
    same([run[k] for k in ('id','run_attempt','workflow_id','name','path','event','head_branch','head_sha')],
         [number(registered['run']),number(registered['attempt']),number(flow['id']),flow['definition']['name'],
          flow['path'],flow['event'],flow['branch'],digest(flow['head'],40)],'registered run')
    compare_transport(flow,run,evidence.pull_request)
    require(run['status']=='completed' and run['conclusion']=='success','unsuccessful run')
    same([job['id'],job['name']],[number(registered['job']),registered['name']],'registered job')
    declared = source_jobs(flow['definition'])
    require(job['name'] in declared,'missing job declaration')
    matrix, spec = declared[job['name']]
    steps = check_job(run,job,spec)
    return matrix, spec, steps


def compare_archive(registered, evidence, spec, steps):
    """An independent ZIP roster binds every member. Files are read in memory using #125 limits."""
    step = number(registered['uploadStep'])
    upload = [(n,s['uses']) for n,s in enumerate(spec['steps'],2)
              if s.get('uses','').startswith('actions/upload-artifact@')]
    require(len(upload)==1 and upload[0][0]==step,'upload declaration')
    archive = evidence.archive
    require(type(archive) is bytes and sha(archive)==registered['archiveSha256'],'archive digest')
    identity = dict(artifact=number(registered['artifact']),name=registered['artifactName'],size=len(archive),
                    action=upload[0][1],sha256=sha(archive))
    timing = check_upload(evidence.job,steps[step],identity,evidence.upload)
    check_artifact(evidence.run,evidence.artifact,identity,timing)
    members = unpack(archive)
    same({path:sha(raw) for path,raw in members.items()},registered['members'],'archive members')
    return members


def check_scope(data, scope, expected_sha256):
    """Exact external digest comparison. This function cannot establish who supplied the digest."""
    require(type(scope) is bytes and sha(scope)==digest(expected_sha256),'custody map digest')
    document = decode(scope)
    require(set(document)=={'schema','trigger','context','jobs'} and
            document['schema']=='employee-observation-map-v3','map shape')
    require(set(document['trigger'])=={'event','branch'},'reference trigger')
    ctx = document['context']
    require(set(ctx)=={'subject','controller','policySha256','projectionSha256','executionSha256','laterExclusionsSha256'},
            'execution identity fields')
    same(ctx['subject'],data['subject'],'protected subject')
    require(ctx['projectionSha256']==sha(canonical(data)),'execution projection')
    digest(ctx['controller'],40)
    digest(ctx['policySha256'])
    digest(ctx['executionSha256'])
    digest(ctx['laterExclusionsSha256'])
    return document


def check_context(data, record, key, registration, observed):
    role = key.split('/')[0]
    tools = data['tracks'][role]['toolchain']
    binding = {k:registration[k] for k in ('run','attempt','job')}
    binding.update(record['context'], lane=key, toolchain=tools, trigger=record['trigger'],
                   workflowSha256=registration['workflow']['sha256'],
                   workflowProjectionSha256=sha(canonical(registration['workflow']['definition'])))
    same(observed,binding,'execution or toolchain mismatch')


def activity(spec, steps, step, start, end, limit):
    """A process must resolve to its declared command step, never a checkout or upload."""
    require(1<number(step)<limit and step-2<len(spec['steps']),'process step order')
    command = spec['steps'][step-2]
    require(type(command.get('run')) is str and command['run'].strip() and 'uses' not in command,
            'expected command step')
    check_phase_window(steps,step,start,end)


def check_order(intervals):
    """Calls from one original job that share a transport job retain their original order."""
    groups = {}
    for key, (start,end) in intervals.items():
        if key=='dependency':
            continue
        first,second,third = key.split('/')
        lane,line = (second,third) if first=='historical' else (first,second)
        groups.setdefault(lane,[]).append((int(line),utc_instant(start),utc_instant(end)))
    for group in groups.values():
        prior = None
        for _,start,end in sorted(group):
            require(prior is None or prior<=start,'control order')
            prior = end


def focused_origin(reg, item, row, observed, proof, build):
    """Bind the original control view and candidate build to the same observed invocation."""
    extra = observed.focused
    require(type(extra) is phase.FocusedInputs and type(extra.origin) is dict and
            type(extra.manifest) is bytes and sha(extra.manifest)==observed.roster_sha256 and
            type(extra.build_log) is bytes and extra.build_log==build, 'focused inputs')
    # The externally pinned event SHA may be the GitHub merge for a PR. The PR head,
    # protected build subject and predecessor used by verify() have distinct roles.
    event_sha = digest(row.get('githubSha'),40)
    run = item.run
    if run['event'] in ('push','workflow_dispatch'):
        require(event_sha==run['head_sha'], 'focused event SHA')
    subject = item.context['subject']
    expected = dict(run=reg['run'],attempt=reg['attempt'],job=reg['job'],event=run['event'],
                    githubSha=event_sha,head=run['head_sha'],contextSha256=sha(canonical(item.context)),
                    buildSource=subject['commit'],controlSource=subject['parent'],
                    parserProcessSha256=digest(row.get('parserProcessSha256')),parserSha256=observed.parser_sha256,
                    manifestSha256=sha(extra.manifest),buildSha256=sha(build),
                    trxSha256=sha(observed.trx),receiptSha256=sha(proof))
    require(expected.keys()==phase.FOCUSED_ORIGIN, 'focused origin fields')
    same(extra.origin,expected,'focused parser origin')


def invocation_digest(call, context, step, role, invocation):
    """Project an already observed command. The independent map must bind the same values."""
    proc = invocation.process
    return sha(canonical(dict(
        contextSha256=sha(canonical(context)), callSha256=call.fingerprint(), step=number(step), role=role,
        invocationSha256=digest(proc.identity), start=utc_instant(proc.start).isoformat(timespec='microseconds'),
        end=utc_instant(proc.end).isoformat(timespec='microseconds'), command=list(invocation.command),
        modules={k:sha(v) for k,v in invocation.modules.items()}, exit=invocation.exit_code,
        stdoutSha256=invocation.stdout_sha256, stderrSha256=invocation.stderr_sha256)))


def join_control(call, context, trace, payload, measured, registered, process, limit):
    """Bind the two observations separately. Never derive a missing origin from printed names."""
    fields = {'step','invocationSha256','observationSha256'}
    require(type(trace) is dict and set(trace)==fields|{'member','original'}, 'control binding fields')
    require(type(measured) is Control and type(registered) is tuple, 'control observations required')
    result = output.compare_invocations(call,payload,measured.named,original=measured.original,
                                        executable=measured.executable)
    require(len(registered)==len(result.activities), 'control process count')
    records = [(trace,result.named_role,measured.named)]
    prior = trace['original']
    if measured.original is not None:
        require(type(prior) is dict and set(prior)==fields and number(prior['step'])<=number(trace['step']),
                'original control binding')
        records.insert(0,(prior,'count-only',measured.original))
    else:
        require(prior is None, 'extraneous count observation')
    for (binding,role,invocation), observed in zip(records,registered,strict=True):
        output.bind_activity(invocation.process,observed)
        step = binding['step']
        require(invocation_digest(call,context,step,role,invocation)==binding['observationSha256'],
                'control observation digest')
        process(observed,binding['invocationSha256'],step,limit)
    return result.activities[0].start, result.activities[-1].end


def check_parser_order(native_windows, parser_windows, digest_time):
    """Support immediate parsing and ordered replay after the tests in a job."""
    require(parser_windows and len(parser_windows)==len(native_windows),'parser inventory')
    previous = None
    for start,end in parser_windows:
        require(previous is None or previous<=start,'parser order')
        require(all(end<=begin or finish<=start for begin,finish in native_windows),
                'parser overlaps native phase')
        previous = end
    # check_upload already identifies the first action observation as the ZIP digest.
    # Use that exact upper bound even when the two steps share a whole second.
    require((previous,0)<=phase.stamp(digest_time),'parser after upload digest')


def join_members(required, reg, item, spec, steps, members, controls, native, processes, *, calls=None):
    declarations = reg['phases']
    require(set(required)==declarations.keys()==item.phases.keys()==item.parser_processes.keys(),
            'exact phase placement')
    require(item.control_processes.keys()==reg['controls'].keys(),'control process inventory')
    assigned = set()

    def member(name):
        require(type(name) is str and name in members and name not in assigned,'missing or reused member')
        assigned.add(name)
        return members[name]

    def process(observed, expected, step, limit):
        require(type(observed) is Process and digest(observed.identity)==expected and expected not in processes,
                'different or reused process')
        activity(spec,steps,step,observed.start,observed.end,limit)
        processes.add(expected)

    first_test = min(number(row['step']) for row in declarations.values())
    intervals = {}
    if reg['controls']:
        require(type(calls) is dict and type(item.control_invocations) is dict and
                item.control_invocations.keys()==reg['controls'].keys(), 'control invocation inventory')
    for slot, trace in reg['controls'].items():
        payload = decode(member(trace['member']))
        intervals[slot] = join_control(calls[slot], item.context, trace, payload, item.control_invocations[slot],
                                       item.control_processes[slot], process, first_test)
        controls[slot] = payload
    check_order(intervals)

    reports = {path for path in members if path.lower().endswith('.trx')}
    require(reports=={row['trx'] for row in declarations.values()} and len(reports)==len(required),
            'unexpected native files')
    previous = None
    native_windows, parser_windows = [], []
    for identity in required:
        row = declarations[identity]
        fields = {'step','trx','receipt','parserStep','parserProcessSha256'}
        if identity==phase.PAGINATION:
            fields.update(('build','githubSha'))
        require(set(row)==fields,'phase binding fields')
        observation = item.phases[identity]
        require(type(observation) is phase.Observation and identity not in native,'native observation')
        start,end = utc_instant(observation.start),utc_instant(observation.end)
        activity(spec,steps,row['step'],start,end,reg['uploadStep'])
        if previous is None:
            # Adjacent GitHub steps can share a rounded second. Their ordinals alone
            # do not establish the order of two measured processes in that second.
            require(all(utc_instant(end_time)<=start for _,end_time in intervals.values()),
                    'control overlaps native phase')
        else:
            require(previous<=start,'phase order')
        previous = end
        path = PurePosixPath(row['trx'])
        require(str(path.parent)!='.' and [name for name in members if name.startswith(str(path.parent)+'/')]
                ==[str(path)],'dedicated TRX directory')
        require(member(row['trx'])==observation.trx,'observed TRX bytes')
        parser = item.parser_processes[identity]
        process(parser,row['parserProcessSha256'],row['parserStep'],reg['uploadStep'])
        parser_start = utc_instant(parser.start)
        require(end<=parser_start,'parser preceded native result')
        native_windows.append((start,end))
        parser_windows.append((parser_start,utc_instant(parser.end)))
        proof = member(row['receipt'])
        same(decode(proof),observation.parser_receipt,'observed original parser output')
        if identity==phase.PAGINATION:
            focused_origin(reg,item,row,observation,proof,member(row['build']))
        else:
            require(observation.focused is None,'unexpected focused inputs')
        native[identity] = observation
    check_parser_order(native_windows, parser_windows, item.upload['observations'][0]['time'])


def compare_batch(data, review, record, observations):
    calls = reference_calls(data,review,**record['trigger']) | additional_calls(data,review)
    groups = layout(data)
    jobs = record['jobs']
    require(type(observations) is dict and observations.keys()==groups.keys()==jobs.keys(),'exact seven-job set')
    placement = {}
    for key, reg in jobs.items():
        require(set(reg)=={'run','attempt','job','name','workflow','uploadStep','artifact','artifactName',
                           'archiveSha256','members','controls','phases'},'registration fields')
        for slot in reg['controls']:
            require(slot not in placement,'duplicate control assignment')
            placement[slot] = key
    check_placements(data,calls,placement)
    controls, native, processes = {},{},set()
    used_jobs, used_artifacts, runs = set(),set(),{}
    for key, required in groups.items():
        reg, item = jobs[key], observations[key]
        require(type(item) is Evidence,'job observations')
        check_context(data,record,key,reg,item.context)
        matrix, spec, steps = compare_registration(data,reg,item)
        require(matrix is None or matrix==key.split('/')[1],'different matrix lane')
        require(reg['job'] not in used_jobs and reg['artifact'] not in used_artifacts,'reused job or archive')
        used_jobs.add(reg['job'])
        used_artifacts.add(reg['artifact'])
        identity = canonical([reg['workflow'],item.run,item.pull_request])
        require(runs.setdefault(reg['run'],identity)==identity,'mixed run or attempts')
        require(datetime.fromisoformat(item.job['started_at'])>=phase.SUBJECT_DATE,'job predates protected source')
        members = compare_archive(reg,item,spec,steps)
        join_members(required,reg,item,spec,steps,members,controls,native,processes,calls=calls)
    compare_controls(calls,controls)
    return native


def checked_route(route_limits, policy_sha256):
    require(type(route_limits) is RouteLimits and digest(route_limits.policy_sha256)==digest(policy_sha256)
            and type(route_limits.seconds) is dict, 'route limit policy')
    return route_limits.seconds.copy()


def compare(hold, method, retired, *, later_exclusions, scope, scope_sha256, observations, route_limits=None):
    """A match solely means consistency. It never permits running a test or promoting a subject."""
    try:
        data,review,_,_ = projection(hold,method)
        record = check_scope(data,scope,scope_sha256)
        require(type(later_exclusions) is frozenset and
                sha(canonical(sorted(later_exclusions)))==record['context']['laterExclusionsSha256'],
                'later exclusion inventory')
        native = compare_batch(data,review,record,observations)
        caps = checked_route(route_limits, record['context']['policySha256'])
        phase.compare(hold,retired,native,later_exclusions=later_exclusions,route_seconds=caps)
    except Invalid:
        raise
    except Exception:
        # Suppress raw JSON, XML, archive, date and identifier input in reader errors.
        raise ValueError('invalid comparison input') from None
    return {'status':'HOLD','comparison':'untrusted-consistency-only','equivalenceApproved':False,
            'qualification':None,'executionGranted':False}

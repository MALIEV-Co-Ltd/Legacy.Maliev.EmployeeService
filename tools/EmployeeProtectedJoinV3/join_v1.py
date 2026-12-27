"""Employee workflow, job and upload comparisons. Data in, differences out, never authority."""
from datetime import datetime, timedelta, timezone
import json
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def same(a, b, message):
    # In particular, true is not attempt 1 and false is not exit 0.
    require(json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False), message)


def number(n):
    require(type(n) is int and n > 0, 'positive integer required')
    return n


def clock(stamp, *, fine=False):
    """UTC as 100 ns units. Do not truncate the seventh fractional digit of a log entry."""
    require(type(stamp) is str, 'missing timestamp')
    match = re.fullmatch(r'([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{7}))?Z', stamp)
    require(match and bool(match[2]) == fine, 'timestamp precision or zone')
    return int(datetime.fromisoformat(match[1]+'+00:00').timestamp()) * 10_000_000 + int(match[2] or 0)


def window(row):
    start = clock(row['started_at'])
    end = clock(row['completed_at'])
    require(start <= end, 'reversed interval')
    return start, end


def indexed(packet, field):
    rows = packet[field]
    require(type(rows) is list and type(packet['total_count']) is int and packet['total_count'] == len(rows),
            'incomplete list')
    by_id = {number(row['id']): row for row in rows}
    require(len(by_id) == len(rows), 'duplicate id')
    return by_id


def source_jobs(workflow):
    """Expand only the lane matrices used by these reviewed workflows. Never evaluate expressions."""
    result = {}
    for key, spec in workflow['jobs'].items():
        matrix = spec.get('strategy', {}).get('matrix')
        if matrix is None:
            lanes = [None]
        else:
            require(set(matrix) == {'lane'} and type(matrix['lane']) is list and matrix['lane'], 'unexpected matrix')
            lanes = matrix['lane']
        for lane in lanes:
            name = spec.get('name', key) + (' ('+lane+')' if lane is not None else '')
            require(name not in result, 'duplicate job declaration')
            result[name] = (lane, spec)
    return result


def check_job(run, job, spec, *, failed=(), skipped=()):
    """Require each declared step, runner-generated step and the exact original failure pattern."""
    require(number(job['run_id']) == number(run['id']) and number(job['run_attempt']) == number(run['run_attempt'])
            and job['head_sha'] == run['head_sha'] and job['workflow_name'] == run['name'], 'job source')
    require(job['html_url'] == 'https://github.com/'+run['repository']['full_name']+'/actions/runs/'
            +str(run['id'])+'/job/'+str(number(job['id'])), 'job link')
    same(job['labels'], [spec['runs-on']], 'runner labels')
    require(job['status'] == 'completed' and job['conclusion'] == ('failure' if failed else 'success'),
            'job outcome')
    require(set(failed).isdisjoint(skipped), 'ambiguous conclusion')
    left, right = window(job)
    require(clock(run['created_at']) <= clock(run['run_started_at']) <= left <= right <= clock(run['updated_at']),
            'job outside run')
    steps = job['steps']
    declared = spec['steps']
    post = ['Post '+s['name'] for idx, s in enumerate(declared, 2) if idx not in skipped
            and s.get('uses', '').startswith(('actions/checkout@','actions/setup-dotnet@'))]
    names = ['Set up job', *(step['name'] for step in declared), *reversed(post), 'Complete job']
    same([s['name'] for s in steps], names, 'job step roster')
    require(len(names) == len(set(names)), 'ambiguous step')
    require(set(failed) | set(skipped) <= set(range(2,len(declared)+2)), 'unknown step outcome')
    prev = left
    last = 0
    for pos, step in enumerate(steps,1):
        n = number(step['number'])
        # GitHub leaves ordinal gaps immediately before post actions.
        require(n > last and (n == last+1 or pos == len(declared)+2), 'step ordinal')
        expected = 'failure' if n in failed else 'skipped' if n in skipped else 'success'
        require(step['status'] == 'completed' and step['conclusion'] == expected, 'step conclusion')
        begin, end = window(step)
        require(prev <= begin <= end <= right, 'step timeline')
        prev, last = end, n
    return {s['number']:s for s in steps}


def check_upload(job, step, attested, observed, original=None):
    """Join the action log to its exact upload step and separately observed archive identity."""
    require(step['conclusion']=='success' and step['status']=='completed' and step in job['steps'], 'upload step')
    same(set_keys(observed), ['job','observations','run','unparsed'], 'unexpected projection')
    same([observed['job'],observed['run'],observed['unparsed']], [job['id'],job['run_id'],0], 'upload origin')
    digest, size, name, artifact = (attested[k] for k in ('sha256','size','name','artifact'))
    require(re.fullmatch(r'[0-9a-f]{64}', digest) and re.fullmatch(r'[A-Za-z0-9_.-]{1,240}',name)
            and number(size) < 4*1024**2, 'invalid upload identity')
    key = str(number(artifact))
    events = observed['observations']
    require(type(events) is list and len(events)==4, 'incomplete or ambiguous upload')
    # #121 used a different action revision. Its finalization line added .zip to the
    # name, while the success and API records retained the unsuffixed name.
    styles = {'actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02': '.zip',
              'actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9': ''}
    require(attested.get('action') in styles, 'unrecognized upload action')
    finalized = name + styles[attested['action']]
    checks = [('digest',[digest]), ('finalized',[finalized,key]), ('success',[name,str(size),key]),
              ('download',[str(job['run_id']),key])]
    lower, upper = window(step)
    prev = None
    times = {}
    for row, (kind, values) in zip(events,checks,strict=True):
        require(set(row)=={'time','kind','payload'}, 'unexpected upload evidence')
        same([row['kind'],row['payload']], [kind,values], 'upload identity')
        point = clock(row['time'],fine=True)
        # Job API seconds denote the entire recorded second. No cross-second tolerance.
        require(lower <= point < upper+10_000_000 and (prev is None or prev < point), 'upload time')
        times[kind] = prev = point
    if original is not None:
        require(times['finalized']==clock(original,fine=True), 'recorded finalization')
    return times


def set_keys(row):
    require(type(row) is dict, 'unexpected record')
    return sorted(row)


def check_artifact(run, metadata, binding, times):
    source = metadata['workflow_run']
    same(source, dict(id=run['id'], head_sha=run['head_sha'], head_branch=run['head_branch'],
                      repository_id=run['repository']['id'], head_repository_id=run['head_repo']['id']),
         'artifact source')
    same([metadata[k] for k in ('id','name','digest','size_in_bytes','expired')],
         [binding['artifact'],binding['name'],'sha256:'+binding['sha256'],binding['size'],False], 'artifact identity')
    created, updated, expires = [clock(metadata[field]) for field in ('created_at','updated_at','expires_at')]
    require(times['digest'] // 10_000_000 <= created // 10_000_000 and
            created <= updated <= times['finalized'] and expires > updated, 'artifact timing')


def utc_instant(value):
    """Compare elapsed time, including when a local clock moves backwards."""
    require(type(value) is datetime and value.utcoffset() is not None, 'native interval')
    try:
        return value.astimezone(timezone.utc)
    except OverflowError:
        raise ValueError('native interval') from None


def check_phase_window(job_steps, step_number, start, end):
    """Bind a native interval to one actual successful step, never just its job bounds."""
    start, end = utc_instant(start), utc_instant(end)
    require(start < end, 'native interval')
    matches = []
    for n, row in job_steps.items():
        if row['conclusion'] != 'success':
            continue
        begin = datetime.fromisoformat(row['started_at'])
        finish = datetime.fromisoformat(row['completed_at'])+timedelta(seconds=1)
        if begin <= start <= end < finish:
            matches.append(n)
    same(matches, [number(step_number)], 'wrong or ambiguous execution step')


def add_retired(seen, digest, ids, retained):
    require(digest in retained and digest not in seen and len(ids)>1 and seen.isdisjoint(ids)
            and digest not in ids and retained.isdisjoint(ids), 'duplicate or unknown archived identity')
    seen.update(ids)
    seen.add(digest)

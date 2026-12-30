"""Observe a complete, read-only, single-release SDK root. Never install or run an SDK."""
import gzip
import os
import posixpath
import stat

from tools.EmployeeExecutionV1.budget import canonical, digest, require
from tools.EmployeeExecutionV1.material import _within
from tools.EmployeeExecutionV1.material_files import DIRECTORY, read_regular, root_id, stable
from tools.EmployeeProtectedReceiptV2 import preflight as p


def member_ledger(readers, role, window):
    bound = readers.sdk(role,window)
    sdk = bound['sdk']
    meta = readers.reference['artifacts'][sdk]
    require(meta['release']['sha512'] == bound['sha512']
            and meta['release']['url'] == 'https://builds.dotnet.microsoft.com/dotnet/Sdk/'+sdk+'/'+meta['file']
            and meta['catalog'] == 'https://builds.dotnet.microsoft.com/dotnet/release-metadata/'+
                sdk.rsplit('.',1)[0]+'/releases.json', 'official SDK catalog identity')
    raw = p.read_file(readers._locations.member_ledger,p.MIB)
    require(digest(raw) == bound['ledgerSha256'], 'SDK member table drift')
    rows = p.decode(gzip.decompress(raw))['archives'][sdk]
    trust = {name:rows['files']['sdk/'+sdk+'/trustedroots/'+name][0]
             for name in ('codesignctl.pem','timestampctl.pem')}
    require(len(set(trust.values())) == 2 and rows['counts'] == bound['members'], 'SDK trust bundle inventory')
    _within(window)
    return rows, dict(bound, catalog=meta['liveAndRetainedCatalogSHA256'], trustBundles=trust)


def _mode(info, original):
    # An immutable job may have more restrictive group and world modes, with original owner bits.
    observed = stat.S_IMODE(info.st_mode)
    return observed & 0o700 == original & 0o700 and observed & ~original == 0


def inventory(root, ledger, window):
    profile = {}
    origin = root_id(root)
    seen = set()
    names = {'.'} | set(ledger['directories']) | set(ledger['files']) | set(ledger['links'])
    require(root.is_absolute() and root == root.resolve(strict=True), 'installed root')
    def read(fd, directory):
        _within(window)
        info = os.fstat(fd)
        require(os.statvfs(fd).f_flag & os.ST_RDONLY and directory in ledger['directories']
                and _mode(info,ledger['directories'][directory]), 'SDK directory or write access')
        seen.add(directory)
        profile[directory] = (stable(info),None)
        for leaf in sorted(os.listdir(fd)):
            name = directory+'/'+leaf if directory != '.' else leaf
            require(name in names and name not in seen, 'foreign SDK or runtime member')
            item = os.stat(leaf,dir_fd=fd,follow_symlinks=False)
            if stat.S_ISDIR(item.st_mode):
                child = os.open(leaf,DIRECTORY,dir_fd=fd)
                try:
                    require(stable(item) == stable(os.fstat(child)), 'SDK directory replacement')
                    read(child,name)
                finally:
                    os.close(child)
            else:
                seen.add(name)
                if stat.S_ISLNK(item.st_mode):
                    require(name in ledger['links'], 'unexpected SDK link')
                    link = os.readlink(leaf,dir_fd=fd)
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(name),link))
                    require(target in ledger['files'] and not link.startswith('/')
                            and ledger['links'][name] == [link,target,ledger['files'][target][0]],
                            'unapproved SDK link or target')
                    profile[name] = (stable(item),target)
                else:
                    require(name in ledger['files'] and stat.S_ISREG(item.st_mode), 'SDK type')
                    sha,size,mode = ledger['files'][name]
                    require(item.st_size == size and _mode(item,mode), 'SDK mode or size')
                    observed,after = read_regular(fd,leaf,source=False)
                    require(observed == sha and stable(after) == stable(item), 'SDK member bytes')
                    profile[name] = (stable(item),sha)
            require(stable(item) == stable(os.stat(leaf,dir_fd=fd,follow_symlinks=False)), 'SDK path changed')
        require(stable(info) == stable(os.fstat(fd)), 'SDK directory changed')
    fd = p.directory(root)
    try:
        read(fd,'.')
    finally:
        os.close(fd)
    require(seen == names and origin == root_id(root), 'incomplete, changed or mixed SDK root')
    _within(window)
    return digest(canonical(profile))


def essentials(sdk, runtime, program):
    library = 'shared/Microsoft.NETCore.App/'+runtime+'/'
    prefix = 'sdk/'+sdk+'/'
    result = {library + name for name in ('libcoreclr.so','libhostpolicy.so','System.Private.CoreLib.dll')}
    result.add('host/fxr/'+runtime+'/libhostfxr.so')
    if program == 'cli':
        result.update(('dotnet',prefix+'dotnet.dll'))
    elif program == 'compiler':
        result.update(prefix+'Roslyn/bincore/'+s for s in ('csc','csc.dll','Microsoft.CodeAnalysis.CSharp.dll'))
    else:
        raise ValueError('unsupported SDK image')
    return result


def member(ledger,path):
    if path in ledger['links']:
        path = ledger['links'][path][1]
    require(path in ledger['files'], 'loaded extra SDK, host or runtime member')
    return path, ledger['files'][path][0]

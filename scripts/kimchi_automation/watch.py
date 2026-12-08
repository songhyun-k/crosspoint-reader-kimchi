"""Trusted Mac mini controller. Run the installed copy, never a fetched revision."""
import argparse
import dataclasses
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from integrate import integrate, InfrastructureError, _publish, _sync_sdk
from publish import parse_release, publish
from verify import matrix, verify
from pi_repair import RepairTimeout, repair

UP = 'https://github.com/crosspoint-reader/crosspoint-reader.git'
FORK = 'https://github.com/songhyun-k/crosspoint-reader-kimchi.git'
PROJECT = 'crosspoint-reader/crosspoint-reader'
HOME = Path(os.environ.get('KIMCHI_HOME', Path.home()/'.hermes/profiles/kimchi/maintainer')).resolve()
REPO = HOME/'repo'
STATE = HOME/'state'/'ledger.json'
OLD_WORKFLOW = {'12bff7887c1de3b1152e08a76d2da72dec60d72e','9b053f5db533083872fd32e0cf1fdc00b4a8a69f'}


def run(*argv, cwd=None):
    p = subprocess.run(argv, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    if p.returncode:
        raise InfrastructureError(f'{argv[0]} {argv[1]}: {p.stderr[-1500:]}')
    return p.stdout.strip()


def git(*args):
    return run('git', '-c', 'core.hooksPath=/dev/null', *args, cwd=REPO)


def obj(ref):
    out = git('rev-parse', '--verify', ref+'^{commit}')
    if not re.fullmatch('[0-9a-f]{40}', out):
        raise ValueError('invalid commit id')
    return out


def ancestor(a, b):
    rc = subprocess.run(['git', 'merge-base', '--is-ancestor', a, b], cwd=REPO).returncode
    if rc not in (0, 1): raise InfrastructureError('cannot compare Git ancestry')
    return rc == 0


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.new'); tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n'); tmp.replace(path)


def notice(key, body):
    token = hashlib.sha256(key.encode()).hexdigest()[:24]
    if not (HOME/'sent'/token).exists() and not (HOME/'outbox'/token).exists():
        (HOME/'outbox').mkdir(exist_ok=True)
        tmp = HOME/'outbox'/(token+'.new'); tmp.write_text(body.strip()+'\n'); tmp.replace(HOME/'outbox'/token)


def refs(prefix):
    return {s[len(prefix):]:obj(s) for s in git('for-each-ref','--format=%(refname)',prefix).splitlines()}


def tag_oids():
    prefix='refs/upstream-tags/'
    return {ref[len(prefix):]:oid for oid,ref in (line.split(' ',1) for line in
            git('for-each-ref','--format=%(objectname) %(refname)',prefix).splitlines())}


def refresh():
    if git('remote','get-url','--push','origin') != FORK or git('remote','get-url','upstream') != UP or git('remote','get-url','--push','upstream') != 'disabled://upstream-read-only':
        raise InfrastructureError('unexpected remote configuration')
    for url, lane, tag in [(UP,'upstream','upstream-tags'),(FORK,'origin','kimchi-tags')]:
        args = ['-c','credential.helper='] if url == UP else []
        git(*args,'fetch','--quiet','--prune','--no-tags','--no-recurse-submodules',url,
            f'+refs/heads/*:refs/remotes/{lane}/*',f'+refs/tags/*:refs/{tag}/*')
    # GET only; never mutate the official repository, even when the current login could.
    rows = run('gh','api','--hostname','github.com','--method','GET','--paginate',f'repos/{PROJECT}/releases?per_page=100','--jq','.[] | select(.draft == false) | [.id,.tag_name,.prerelease,.published_at] | @json')
    releases = [json.loads(r) for r in rows.splitlines()]
    latest = run('gh','api','--hostname','github.com','--method','GET',f'repos/{PROJECT}/releases/latest','--jq','.tag_name')
    return refs('refs/remotes/upstream/'), refs('refs/remotes/origin/'), refs('refs/upstream-tags/'), refs('refs/kimchi-tags/'), sorted(releases,key=lambda r:(r[3],r[0])),latest


def ver(v):
    m = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)-kimchi\.(\d+)',v)
    if not m: raise ValueError(f'unsupported Kimchi version: {v}')
    return tuple(map(int,m.groups()))


def configured(sha):
    text = git('show',sha+':platformio.ini')
    m = re.search(r'^\[crosspoint\]\s*\nversion = ([^\s]+)$',text,re.M)
    if not m: raise ValueError('missing crosspoint.version')
    return m[1]


@dataclasses.dataclass(frozen=True)
class Job:
    lane: str
    source: str
    kind: str
    version: str
    tag: str = ''
    upstream_tag: str = ''
    release_id: str = ''


def release_jobs(releases, tags, raw, ledger):
    for rid,name,pre,_ in releases:
        if name not in tags:
            notice('missing:'+str(rid), f'공식 공개 태그가 없습니다: {name}. 해당 릴리스만 보류합니다.'); continue
        source = tags[name]; prior = ledger['tags'].get(name)
        if prior != source or ledger['tag_oids'][name] != raw[name]:
            notice('moved:'+str(rid),f'공식 태그 {name}의 객체 또는 커밋이 바뀌었습니다. 해당 릴리스만 보류합니다.'); continue
        if str(rid) in ledger['historical'] or f'{rid}:{name}' in ledger['historical']: continue
        try: version,tag = parse_release(name,pre)
        except ValueError:
            if not re.match(r'^v?\d',name): continue  # font and tooling releases are not firmware
            yield Job('sync/upstream-release-'+str(rid),source,'unknown','',upstream_tag=name,release_id=str(rid)); continue
        line='sync/upstream-'+version.split('-')[0]
        if pre and f'{line}:rc:{rid}:{source}' in ledger['results']: continue  # Already published by the old shared-lane worker.
        yield Job(line+'rc' if pre else line,source,'rc' if pre else 'stable',version,tag,name,str(rid))


def compatible(sha, source, branches):
    # Fork-only commits are fine; official history newer than the selected source is not.
    tips = {v for k,v in branches.items() if k in {'develop','master','main'} or k.startswith('release/')}
    return all(ancestor(b,source) for tip in tips for b in git('merge-base','--all',sha,tip).splitlines())


def verified_base(job, branches, remote, fork_tags):
    if job.lane == 'develop': return remote['develop']
    if job.lane in remote:
        sha=remote[job.lane]
        if not compatible(sha,job.source,branches): raise ValueError(f'{job.lane}: official release diverged; keep existing branch intact')
        return sha
    candidates=[]
    if job.kind=='stable' and job.lane+'rc' in remote: candidates.append(remote[job.lane+'rc'])
    if job.version and ver(configured(remote['master']))[:3] <= ver(job.version)[:3]: candidates.append(remote['master'])
    eligible = [(ver(t.lstrip('v')),s) for t,s in fork_tags.items() if re.fullmatch(r'v?\d+\.\d+\.\d+-kimchi\.\d+',t) and (not job.version or ver(t.lstrip('v'))[:3] <= ver(job.version)[:3])]
    candidates.extend(s for _,s in sorted(eligible,reverse=True))
    if not job.version: candidates.append(remote['master'])
    for sha in dict.fromkeys(candidates):
        if compatible(sha,job.source,branches): return sha
    raise ValueError(f'{job.lane}: no compatible Kimchi ancestor')


def prepare(repo, version, release):
    if version:
        f=repo/'platformio.ini'; original=f.read_text(); new,n=re.subn(r'(?m)^(\[crosspoint\]\s*\nversion = )[^\s]+$',lambda m:m[1]+version,original,count=1)
        if n!=1: raise ValueError('cannot set Kimchi version')
        if new!=original: f.write_text(new)
    if release:
        file=repo/'.github/workflows/release.yml'; trusted=(Path(__file__).resolve().parents[2]/'.github/workflows/release.yml').read_bytes()
        if file.read_bytes()!=trusted:
            if git('hash-object',str(file)) not in OLD_WORKFLOW: raise ValueError('unreviewed release workflow; no publication')
            file.write_bytes(trusted)
        if not (repo/'docs/kimchi-maintainer.md').is_file(): raise ValueError('candidate lacks owner policy')


def branch_version(source,base):
    v=configured(source); release=parse_release(v,False)[0]
    current=configured(base)
    return current if current.split('-')[0]==release.split('-')[0] else release


def artifact_hashes(directory):
    from publish import NAMES
    if {p.name for p in directory.iterdir()} != NAMES: raise InfrastructureError('incomplete release bundle')
    result={}
    for path in sorted(directory.iterdir()):
        if path.is_symlink() or not path.is_file(): raise InfrastructureError('invalid release artifact')
        with path.open('rb') as f: result[path.name]=hashlib.file_digest(f,'sha256').hexdigest()
    return result


def check_checkout():
    if (REPO.resolve()!=HOME/'repo' or Path(git('rev-parse','--show-toplevel'))!=REPO
            or Path(git('rev-parse','--absolute-git-dir'))!=REPO/'.git'):
        raise ValueError('unexpected private checkout')
    if any((REPO/'.git'/p).exists() for p in ('rebase-apply','rebase-merge','sequencer','CHERRY_PICK_HEAD',
                                               'REVERT_HEAD','BISECT_START','MERGE_AUTOSTASH')):
        raise ValueError('unexpected operation in private checkout')


def recover(*, completed=False):
    active=HOME/'state'/'active.json'
    if not active.exists(): return
    check_checkout()
    key=json.loads(active.read_text())['key']
    name=hashlib.sha256((key+str(time.time_ns())).encode()).hexdigest()[:16]
    ref='refs/kimchi-recovery/'+name
    if not completed: git('update-ref',ref,'HEAD')
    merge=REPO/'.git/MERGE_HEAD'
    if merge.exists() or git('status','--porcelain','--ignore-submodules=none'):
        if completed: raise InfrastructureError('verified checkout no longer clean')
        # Preserve staged-only edits before unstaging, then stash worktree and untracked files.
        logs=HOME/'logs'; logs.mkdir(exist_ok=True)
        with (logs/('candidate-'+name+'.patch')).open('xb') as out:
            subprocess.run(['git','diff','--cached','--binary','HEAD'],cwd=REPO,stdout=out,check=True)
        if merge.exists(): (logs/('merge-'+name)).write_bytes(merge.read_bytes())
        git('reset','--mixed','--no-recurse-submodules','HEAD')
        # A parent stash does not retain detached submodule commits or their local edits.
        git('-c','submodule.recurse=false','submodule','foreach','--recursive',
            f'git update-ref {ref} HEAD && git stash push --include-untracked -m "kimchi recovery {name}"')
        git('-c','submodule.recurse=false','stash','push','--include-untracked','-m','kimchi recovery '+name)
        try: git('-c','protocol.allow=never','submodule','update','--recursive','--no-fetch','--checkout')
        except InfrastructureError: _sync_sdk(REPO)  # A crash can leave the approved next SDK pin unfetched.
    if merge.exists() or git('status','--porcelain','--ignore-submodules=none'):
        raise InfrastructureError('recovery incomplete; retaining active record')
    active.unlink()


def gate_report(kind, passed, report):
    boards=', '.join(board for board,_,_ in matrix('sync' if kind=='unknown' else kind))
    status='통과' if passed else '통과 미확인'
    return (f'호스트 검사 ({status}): CTest, Python, Node, 셸 테스트\n'
            f'보드 빌드·이미지 검사 ({status}): {boards} — 슬롯 크기, 칩·보드·버전, 체크섬\n'
            f'실기 검사: 미실시\nPi 설명: {report or "반환된 설명 없음"}')


def candidate(job, base, master, latest, branches, rehearsal):
    rel=job.kind in ('rc','stable')
    version=job.version or configured(base)
    reports=[]
    def merge(parent, source, overlay, gate):
        sha,report=integrate(REPO,job.lane,parent,source,overlay,gate,
            lambda repo,paths,failure:repair(HOME,repo,paths,failure,job.lane,source),push=False)
        if report: reports.append(report)
        return sha

    parent=base
    if latest and not ancestor(master,base):
        if not compatible(master,job.source,branches): raise ValueError('master contains incompatible official history')
        parent=merge(base,master,lambda repo:None,lambda repo,sha:None)

    def gate(repo, sha):
        if not ancestor(base,sha) or not ancestor(job.source,sha) or (latest and not ancestor(master,sha)):
            raise ValueError('candidate is missing required history')
        directory=HOME/'artifacts'/sha/job.kind
        receipt=directory.with_suffix('.json')
        if rehearsal:
            # A receipt from a previously installed verifier must never authorize arming.
            with tempfile.TemporaryDirectory(dir=HOME) as scratch:
                assets=Path(scratch)/'assets'
                verify(repo,sha,job.kind,version,assets)
                digests=artifact_hashes(assets)
                directory.parent.mkdir(parents=True,exist_ok=True)
                if directory.exists():
                    if artifact_hashes(directory)!=digests: raise InfrastructureError('refuse to replace an existing bundle')
                else:
                    assets.rename(directory)
                write_json(receipt,digests)
        elif rel and receipt.is_file():
            if artifact_hashes(directory)!=json.loads(receipt.read_text()):
                raise InfrastructureError('saved release artifacts changed; refusing replacement')
        else:
            verify(repo,sha,'sync' if job.kind=='unknown' else job.kind,version,directory)
            if rel: write_json(receipt,artifact_hashes(directory))
    sha=merge(parent,job.source,lambda repo:prepare(repo,version,rel),gate)
    return sha,'\n'.join(reports)


def process(mode):
    arm=HOME/'state/arm-on-pass'; live=HOME/'state/live'
    if mode=='work': mode='live' if live.is_file() else ('rehearse' if arm.is_file() else 'plan')
    armed=mode=='rehearse' and arm.is_file() and not live.exists()
    retry=HOME/'state/rehearsal-retry.json'
    if mode=='rehearse' and retry.exists() and time.time()<json.loads(retry.read_text()): return
    try:
        process_jobs(mode,armed)
    except Exception as exc:
        if mode=='rehearse':
            write_json(retry,time.time()+600)
            notice('rehearsal:setup',f'예행연습 준비 실패, 자동 활성화 안 함: {exc}')
        elif mode=='live': notice('global:work',f'Kimchi 감시 오류: {exc}')
        raise


def verifier_id():
    src=Path(__file__).resolve().parent
    h=hashlib.sha256()
    for path in sorted([*src.glob('*.py'), *src.glob('*.ts'), src.parents[1]/'.github/workflows/release.yml']):
        h.update(path.name.encode()+b'\0'+path.read_bytes())
    return h.hexdigest()


def process_jobs(mode,armed):
    arm=HOME/'state/arm-on-pass'; live=HOME/'state/live'
    if mode in ('live','rehearse'): recover()
    ledger=json.loads(STATE.read_text()) if STATE.exists() else None
    if ledger is None and mode!='init': raise ValueError('run init first')
    if ledger is not None and 'tag_oids' not in ledger:
        # Preserve the previous installation's local observations even if refresh is interrupted.
        ledger['tag_oids']=tag_oids()
        write_json(STATE,ledger)
    branches,remote,tags,fork_tags,releases,latest=refresh()
    raw=tag_oids()
    if ledger is None:
        # The first poll records what already exists; a missing fork RC is not an upstream event.
        ledger={'historical':[f'{rid}:{tag}' for rid,tag,_,_ in releases],
                'initial_lines':{n:s for n,s in branches.items() if n in {'master','main'} or n.startswith('release/')},
                'tags':{},'tag_oids':{},'results':{},'observed':{},'errors':{}}
    jobs=[]
    for name,source in tags.items():
        ledger['tag_oids'].setdefault(name,raw[name]); ledger['tags'].setdefault(name,source)
    write_json(STATE,ledger)
    for name,sha in branches.items():
        if name not in {'develop','master','main'} and not re.fullmatch(r'release/[vV]?\d+([.]\d+){0,2}([.-]?rc\d*)?',name): continue
        if name=='develop': lane='develop'; kind='develop'
        elif name in {'master','main'}: lane='sync/upstream-stable'; kind='sync'
        else: lane='sync/upstream-line-'+name.split('/',1)[1]; kind='sync'
        old=ledger['observed'].get(name)
        if old and not ancestor(old,sha):
            notice('rewrite:'+name+sha,f'보류: 공식 {name}의 이력이 재작성됐습니다. 원격에는 쓰지 않았습니다.'); continue
        # No maintenance branch for the old stable head already fully represented in Kimchi master.
        if kind=='sync' and name in {'master','main'} and ancestor(sha,remote['master']): continue
        if mode=='live': ledger['observed'][name]=sha
        if lane in remote and ancestor(sha,remote[lane]): continue
        if lane not in remote and ledger.get('initial_lines',{}).get(name)==sha: continue
        source=sha
        if lane=='develop':
            # A single pinned tip retains every official ancestor without retrying the same conflict on each one.
            pending=ledger.get('develop_repair')
            if (pending and pending['base']==remote.get(lane) and ancestor(pending['source'],sha)
                    and not ancestor(pending['source'],remote[lane])):
                source=pending['source']
        jobs.append(Job(lane,source,kind,''))
    jobs+=list(release_jobs(releases,tags,raw,ledger))
    if mode=='live':
        write_json(STATE,ledger)
    for job in jobs:
        key=f'{job.lane}:{job.kind}:{job.release_id}:{job.source}'
        if key in ledger['results']: continue
        if mode=='rehearse' and job.kind not in ('rc','stable'): continue
        if mode not in ('live','rehearse'):
            print(f'{job.kind} {job.lane} ← {job.source[:12]} {job.tag or job.upstream_tag}'); continue
        # Back off persistent failures; a new source revision gets a new key.
        error_key=('rehearsal:' if mode=='rehearse' else '')+key
        if time.time()<ledger['errors'].get(error_key,0): continue
        passed=False; report=''
        try:
            recover()
            if job.kind in ('sync','develop'):
                job=dataclasses.replace(job,version=branch_version(job.source,remote.get(job.lane,remote['master'])))
            rel=job.kind in {'rc','stable'}
            islatest=job.kind=='stable' and job.upstream_tag==latest and ver(job.version)>=ver(configured(remote['master']))
            if job.kind=='unknown':
                notice('format:'+key,f'미지원 태그 {job.upstream_tag}: {job.lane} 준비만 가능하며 OTA는 게시하지 않습니다.')
            pins=ledger.setdefault('candidates',{})
            saved=pins.get(job.release_id) if rel else None
            if saved:
                saved_lane=saved['job']['lane']
                if job.kind=='rc' and saved_lane!=job.lane and not saved_lane.startswith(job.lane+'-rc-'):
                    raise ValueError('old RC pin targets a non-RC branch; no push or publication')
                job=dataclasses.replace(job,lane=saved_lane)
            elif rel and job.lane in remote and not compatible(remote[job.lane],job.source,branches):
                job=dataclasses.replace(job,lane=f'{job.lane}-{job.kind}-{job.source[:12]}')
            if rel and mode=='live' and not saved and any(
                    r['job']['lane']==job.lane and (job.lane not in remote or not ancestor(r['sha'],remote[job.lane]))
                    for r in pins.values()):
                continue  # Finish the earlier verified branch push before building a later RC from the old base.
            if armed and saved and saved.get('armed_by')==verifier_id():
                sha=saved['sha']
                if (saved['job']!=dataclasses.asdict(job) or saved['oid']!=raw[job.upstream_tag]
                        or obj('refs/kimchi-candidates/'+job.release_id)!=sha
                        or artifact_hashes(HOME/'artifacts'/sha/job.kind)!=saved['assets']):
                    raise InfrastructureError('interrupted arming pin differs from verified bundle')
                if arm.is_file(): arm.replace(live)
                return
            pin=saved if rel and mode=='live' else None
            if pin is None:
                base=verified_base(job,branches,remote,fork_tags)
                check_checkout()
                if git('status','--porcelain','--ignore-submodules=none') or (REPO/'.git/MERGE_HEAD').exists():
                    raise InfrastructureError('private checkout not clean before job')
                write_json(HOME/'state/active.json',{'key':key,'base':base})
                sha,report=candidate(job,base,remote['master'],islatest,branches,mode=='rehearse')
                passed=True
                if rel and (mode=='live' or armed):
                    assets=HOME/'artifacts'/sha/job.kind
                    pin={'job':dataclasses.asdict(job),'base':base,'sha':sha,'report':report,
                         'oid':raw[job.upstream_tag],'assets':json.loads(assets.with_suffix('.json').read_text())}
                    if armed: pin['armed_by']=verifier_id()
                    if job.release_id in pins and pins[job.release_id]!=pin: raise ValueError('existing event pin differs')
                    git('update-ref','refs/kimchi-candidates/'+job.release_id,sha)
                    pins[job.release_id]=pin; write_json(STATE,ledger)
                if mode=='rehearse':
                    recover(completed=True)
                    summary=gate_report(job.kind,True,report)
                    print(f'REHEARSAL verified {job.tag}: {sha}; no push or publication\n{summary}')
                    if armed and arm.is_file():
                        notice('armed:'+key,f'{job.tag} {sha} 예행연습 통과. 다음 실행부터 포크 반영을 허용합니다.\n{summary}')
                        arm.replace(live)
                        return  # No live work in the invocation that armed it.
                    notice('rehearsed:'+key,f'예행연습 통과: {job.tag} {sha}\n{summary}')
                    continue
            if rel:
                if pin['job']!=dataclasses.asdict(job) or pin['oid']!=raw[job.upstream_tag]:
                    raise ValueError('release identity changed since verification')
                base,sha,report=pin['base'],pin['sha'],pin['report']
                assets=HOME/'artifacts'/sha/job.kind
                if artifact_hashes(assets)!=pin['assets']: raise InfrastructureError('pinned assets changed')
                passed=True
                if islatest and not (ancestor(remote['master'],sha) or ancestor(sha,remote['master'])):
                    raise ValueError('master diverged from pinned stable candidate')
            if not live.is_file(): raise InfrastructureError('maintenance disabled before push')
            if job.lane not in remote or not ancestor(sha,remote[job.lane]):
                _publish(REPO,job.lane,base,sha)
                remote[job.lane]=sha
            url='https://github.com/songhyun-k/crosspoint-reader-kimchi/commit/'+sha
            if rel:
                if not live.is_file(): raise InfrastructureError('publication disabled')
                url=publish(REPO,sha,job.tag,job.upstream_tag,job.kind=='rc',islatest,assets,release_id=int(job.release_id))
                if islatest and ancestor(remote['master'],sha): remote['master']=sha
                fork_tags[job.tag]=sha
            event=(f'공식 {job.upstream_tag} 공개 → Kimchi {"사전 릴리스" if job.kind=="rc" else "정식 릴리스"} {job.tag} 게시'
                   if rel else f'Kimchi {job.lane} 코드 동기화')
            notice('done:'+key,f'{event}: 공식 {job.source[:12]} → {sha[:12]}\n{url}\n{gate_report(job.kind,passed,report)}')
            recover(completed=True)
            ledger['results'][key]=sha; ledger['errors'].pop(key,None)
            if job.kind=='develop': ledger.pop('develop_repair',None)
        except Exception as exc:
            notice_key='error:'+error_key
            if isinstance(exc,RepairTimeout):
                delay=600 if exc.progress else 1800
                notice_key+= ':repair-progress' if exc.progress else ':repair-stalled'
                print(f'Kimchi {job.lane} {job.source[:12]}: {exc}',flush=True)
            else:
                delay=600 if isinstance(exc,InfrastructureError) else 6*3600
            if job.kind=='develop':
                if isinstance(exc,RepairTimeout) and exc.progress:
                    ledger['develop_repair']={'base':base,'source':job.source}
                else:
                    ledger.pop('develop_repair',None)
            ledger['errors'][error_key]=time.time()+delay
            notice(notice_key,f'Kimchi {mode} {job.lane} 미완료 ({job.source[:12]}): {exc}\n{gate_report(job.kind,passed,report)}')
            if armed:
                write_json(STATE,ledger)
                write_json(HOME/'state/rehearsal-retry.json',ledger['errors'][error_key])
                return
        write_json(STATE,ledger)


def main():
    a=argparse.ArgumentParser(); a.add_argument('mode',choices=['init','plan','rehearse','work','tick']); mode=a.parse_args().mode
    os.umask(0o077); os.environ.update(GIT_TERMINAL_PROMPT='0',GH_PROMPT_DISABLED='1',GH_HOST='github.com')
    if not (HOME/'repo/.git').exists(): raise SystemExit('private Kimchi checkout not found')
    if mode=='tick':
        # The native Hermes cron script has a short timeout; firmware builds run as a locked child.
        with (HOME/'logs/worker.log').open('a') as log:
            subprocess.Popen([sys.executable,__file__,'work'],stdout=log,stderr=log,stdin=subprocess.DEVNULL,start_new_session=True,close_fds=True)
        from notify import deliver
        deliver(HOME); return
    with (HOME/'state/worker.lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            if mode in ('init','rehearse'): raise SystemExit('maintainer is busy')
            return
        process(mode)


if __name__=='__main__': main()

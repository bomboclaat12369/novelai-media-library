#!/usr/bin/env python3
"""Build local test inputs and run current product suites without publishing."""
import json, os, re, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def run(*args):
    print('+ '+' '.join(args),flush=True)
    subprocess.run(args,cwd=ROOT,check=True)

# Use the published Workbench payload as the baseline. A single push can
# include changes accumulated over multiple commits or earlier failed builds.
def changed_files():
    feed=json.loads((ROOT/'release-duplicate-review.json').read_text(encoding='utf-8'))
    base=feed['parts'][0]['url'].split('/')[-3]
    if not re.fullmatch('[a-f0-9]{40}',base):
        raise ValueError('Invalid payload revision')
    def git(*args):
        return subprocess.check_output(['git',*args],cwd=ROOT)
    git('merge-base','--is-ancestor',base,'HEAD')
    paths=set(git('diff','--name-only','--no-renames','-z',base,'HEAD','--',
                  'duplicate-review','runtime-src','requirements.txt').decode().split('\0'))-{''}
    engine='duplicate-review/engine.py'
    if engine in paths:
        def without_version(ref):
            return re.sub(rb"^VERSION = '[0-9]+\.[0-9]+\.[0-9]+'$",b'VERSION',git('show',ref+':'+engine).replace(b'\r\n',b'\n'),flags=re.M)
        if without_version(base)==without_version('HEAD'):
            paths.remove(engine)
    return paths


def select_checks(components,paths):
    if components and components <= {'standalone','userscript'} and not paths:
        return 'library'
    if components!={'workbench'} or any(not p.startswith('duplicate-review/') for p in paths):
        return 'full'
    files={p.split('/',1)[1] for p in paths}
    # New or changed Python tests and changes to shared storage, matching,
    # imports or multiple features get the full Workbench regression suite.
    if files and all(re.fullmatch(r'organizer(?:-[a-z-]+\.js|\.html)',p) for p in files):
        if files=={'organizer-downloads.js'}:
            return 'downloads'
        return 'organizer'
    if files and files <= {'auto_progress.py','auto_sources.py','auto_gallery.py','download_failures.py',
                            'download_instagram.py','imagepond_pacing.py','organizer-downloads.js'}:
        return 'downloads'
    return 'workbench'


def release_checks():
    workflow=os.environ.get('GITHUB_WORKFLOW_REF','').partition('@')[0]
    if os.environ.get('GITHUB_EVENT_NAME')!='push' or not workflow.endswith('/.github/workflows/publish-source-release.yml'):
        return 'full'
    try:
        request=json.loads((ROOT/'.github/release-request.json').read_text(encoding='utf-8'))
        return select_checks(set(request['components']),changed_files())
    except (OSError,KeyError,IndexError,ValueError,TypeError,subprocess.CalledProcessError) as exc:
        print('No reliable change baseline. Running full checks.',type(exc).__name__,flush=True)
        return 'full'


def workbench(scope):
    folder=ROOT/'duplicate-review'
    for script in sorted(folder.glob('*.js')):
        run('node','--check',str(script))
    patterns={
        'organizer':('organizer*','auto_sets','individual_imports','library_workflow','source_navigation',
                     'split_sets','likely_*','finish_shoot','download_posts','download_auto','video_matches'),
        'downloads':('download_*','imagepond_pacing','archive_post_review','source_preview','organizer_resume'),
    }.get(scope,('*',))
    if scope in ('organizer','downloads'):
        modules=set()
        for pattern in (*patterns,'updater'):
            found={p.stem for p in (folder/'tests').glob('test_'+pattern+'.py')}
            if not found:
                raise RuntimeError('Missing test coverage for '+pattern)
            modules.update(found)
        print('Workbench test modules:',*sorted(modules),flush=True)
        subprocess.run([sys.executable,'-m','unittest',*sorted(modules)],cwd=ROOT,check=True,
                       env={**os.environ,'PYTHONPATH':os.pathsep.join([str(folder/'tests'),str(folder),str(ROOT),os.environ.get('PYTHONPATH','')])})
    else:
        run(sys.executable,'-m','unittest','discover','-s','duplicate-review/tests','-p','test_*.py')
    run('node','--test','tests/test-organizer-dom.cjs','tests/test-missing-files-dom.cjs')


def main():
    scope=release_checks()
    print('Release checks:',scope,flush=True)
    if scope not in ('full','library'):
        workbench(scope)
        return
    # Product checks need the newly assembled page, but publication builds from
    # a clean committed worktree. Never leave a test-generated manifest staged.
    manifest=ROOT/'manifest.json';before=manifest.read_bytes()
    try:
        run(sys.executable,'tools/sync-ui-sources.py','--check')
        run(sys.executable,'tools/build-release.py','--components','standalone','userscript','runtime')
        run(sys.executable,'-m','unittest','discover','-s','tests','-p','test_runtime_*.py')
        if scope=='full':workbench(scope)
        run('node','--test','tests/test-ui-stability.cjs','tests/test-review-dom.cjs','tests/test-workflow-dom.cjs','tests/test-card-auto-frame-dom.cjs','tests/test-card-crop-sheet-dom.cjs')
        run(sys.executable,'tests/evolution_editor_fixture.py')
        run('node','tests/test-final-card-renderer.cjs')
    finally:
        manifest.write_bytes(before)
if __name__=='__main__':main()

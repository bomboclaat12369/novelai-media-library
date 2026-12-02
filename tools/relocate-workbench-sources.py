"""Offline, reversible same-volume move of Walker's existing source tree."""
from contextlib import ExitStack, closing, contextmanager
import argparse
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'duplicate-review'))
from source_relocation import SourceMove
from source_relocation_db import rebind, collection_aliases


def write_json(path, data):
    temporary = path.with_name(path.name+'.tmp')
    with temporary.open('w', encoding='utf-8') as handle:
        json.dump(data, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def plain(path):
    if path.is_symlink() or getattr(path.lstat(),'st_file_attributes',0) & 0x400:
        raise ValueError(f'Unexpected link at {path}')


def check_paths(source, destination):
    if source.resolve(strict=True) != source or destination.resolve() != destination:
        raise ValueError('Use canonical absolute paths.')
    for directory in (source, destination.parent):
        for parent in (directory,*directory.parents):
            if parent.exists():
                plain(parent)
    if (not source.is_dir() or os.path.lexists(destination) or
            destination.is_relative_to(source) or source.is_relative_to(destination)):
        raise ValueError('Source or destination conflicts with an existing location.')
    ancestor = next(p for p in destination.parents if p.exists())
    if source.stat().st_dev != ancestor.stat().st_dev:
        raise ValueError('This move requires one volume.')


def inventory(root):
    def fail(error):
        raise error
    rows = {}
    for base,dirs,files in os.walk(root,onerror=fail):
        for name in [*dirs,*files]:
            path = Path(base,name)
            plain(path)
            info = path.stat()
            if not info.st_ino:
                raise ValueError('Cannot verify filesystem identities on this volume.')
            key = str(path.relative_to(root))
            rows[key] = ((info.st_dev,info.st_ino) if stat.S_ISDIR(info.st_mode) else
                         (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns))
    return rows


def copy_database(source, target):
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst,pages=4096)
        if dst.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise ValueError(f'Could not verify {target.name}')


@contextmanager
def lock_file(path):
    with path.open('a+b') as handle:
        handle.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def db_paths(state):
    return sorted([*state.glob('*.sqlite3'),*(state/'download-intake').glob('*/downloads.sqlite3')])


def lock_workbench(stack, state):
    stack.enter_context(lock_file(state/'app.lock'))
    for path in sorted((state/'download-intake').glob('**/active.lock')):
        stack.enter_context(lock_file(path))
    if (state/'checkpoint-restore-pending.json').exists():
        raise ValueError('Finish the pending checkpoint restore first.')


def restore(state, pending, journal, move):
    backup = state/'source-move-backups'/str(uuid.UUID(journal['backup']))
    root = move.new if move.new.exists() else move.old
    if ((root.stat().st_dev,root.stat().st_ino) != tuple(journal['root_id']) or
            (move.new.exists() and os.path.lexists(move.old))):
        raise ValueError('Source directory identity changed. Backups were retained.')
    for relative in journal['databases']:
        target = state/relative
        if target not in db_paths(state) or not (backup/relative).is_file():
            raise ValueError('Invalid rollback database.')
    for relative in journal['databases']:
        copy_database(backup/relative,state/relative)
    if root == move.new:
        check_paths(move.new,move.old)
        move.new.rename(move.old)
    marker = state/'source-relocation.json'
    if marker.exists():
        current = json.loads(marker.read_text(encoding='utf-8'))
        if (current.get('from'),current.get('to')) != (str(move.old),str(move.new)):
            raise ValueError('Unexpected relocation marker.')
        marker.unlink()
    pending.unlink()


def cutover(state, move, rollback=False, verify_runtime=None):
    pending = state/'source-move-pending.json'
    marker = state/'source-relocation.json'
    with ExitStack() as stack:
        lock_workbench(stack,state)
        if rollback:
            journal = json.loads(pending.read_text(encoding='utf-8'))
            if (journal['from'],journal['to']) != (str(move.old),str(move.new)):
                raise ValueError('The pending move has a different destination.')
            restore(state,pending,journal,move)
            return
        if pending.exists() or marker.exists():
            raise ValueError('A move is already pending or complete.')
        check_paths(move.old,move.new)
        before = inventory(move.old)
        databases = db_paths(state)
        if not {'bulk-preparation.sqlite3','review.sqlite3','organizer.sqlite3'} <= {p.name for p in databases}:
            raise ValueError('Workbench state is incomplete.')
        backup_id = str(uuid.uuid4())
        backup = state/'source-move-backups'/backup_id
        backup.mkdir(parents=True)
        for path in databases:
            relative = path.relative_to(state)
            saved = backup/relative
            saved.parent.mkdir(parents=True,exist_ok=True)
            copy_database(path,saved)
        write_json(backup/'source-files.json',before)
        info = move.old.stat()
        journal = {'schema':1,'backup':backup_id,'from':str(move.old),'to':str(move.new),
                   'root_id':[info.st_dev,info.st_ino],'databases':[str(p.relative_to(state)) for p in databases]}
        move.new.parent.mkdir(parents=True,exist_ok=True)
        check_paths(move.old,move.new)
        write_json(pending,journal)
        try:
            move.old.rename(move.new)
            if inventory(move.new) != before:
                raise ValueError('File inventory changed during the move.')
            if verify_runtime:
                verify_runtime(move.new)
            changed = {}
            aliases = collection_aliases(state,move)
            for path in databases:
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    changed[str(path.relative_to(state))] = rebind(db,move,aliases)
                    if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                        raise ValueError(f'Failed database verification for {path.name}')
            write_json(marker,{'schema':1,'from':str(move.old),'to':str(move.new)})
            write_json(backup/'receipt.json',dict(journal,changed=changed,entries=len(before)))
            pending.unlink()
        except Exception:
            restore(state,pending,journal,move)
            raise
        return backup


def verify_installation(root):
    import subprocess
    required = ['cookies.txt','cookies-instagram.txt','Instagram-Posts-Reels-By-Post.json','gallery-dl-instagram.exe']
    if not all((root/name).is_file() for name in required):
        raise ValueError('An extractor, configuration or sign-in file is missing.')
    python = root/'.gallery-dl-patched/Scripts/python.exe'
    subprocess.run([str(python),'-B','-c',
        "from pathlib import Path;import sys,gallery_dl;from gallery_dl import extractor;"
        "assert Path(gallery_dl.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve());"
        "assert extractor.find('https://forums.socialmediagirls.com/posts/2299519/')",
        str(root/'.gallery-dl-patched')],check=True,timeout=45)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('move','rollback'))
    args=parser.parse_args()
    if os.name!='nt':
        parser.error('This operator command is for the Windows installation.')
    account=Path.home()
    state=account/'AppData/Local/LocalDuplicateReview'
    move=SourceMove(account/'Desktop/SMG',account/'Media Suite Sources/SMG')
    print(cutover(state,move,args.action=='rollback',verify_installation))

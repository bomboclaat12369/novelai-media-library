"""Resolve a verified local source move and preserve pre-move decision identities."""
import hashlib
import json
import os
from functools import cached_property
from pathlib import Path


def _marker(state):
    if os.path.lexists(state/'source-move-pending.json'):
        raise ValueError("A source move is pending. Complete its recovery before opening Workbench.")
    path = state/'source-relocation.json'
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if path.is_symlink() or getattr(info,'st_file_attributes',0) & 0x400:
        raise ValueError("Linked relocation marker.")
    return path.read_bytes()


def _root(name):
    if not isinstance(name,str):
        raise ValueError("Invalid relocation path.")
    path = Path(name)
    if (not path.is_absolute() or not path.name or '..' in path.parts or
            (os.name=='nt' and (len(path.drive)!=2 or ':' in str(path)[2:]))):
        raise ValueError("Use a local absolute folder for relocation.")
    return path


def _plain_folder(path):
    for parent in (path,*path.parents):
        if (not parent.is_dir() or parent.is_symlink() or
                getattr(parent.lstat(),'st_file_attributes',0) & 0x400):
            raise ValueError("The relocated data folder is missing or linked.")


def locations(requested):
    """Keep launch, lock and update paths stable. Never initialize an absent second drive."""
    requested = Path(requested)
    raw = _marker(requested)
    if raw is None:
        return requested,requested
    data = json.loads(raw)
    if data.get('schema') == 1:
        return requested,requested
    if data.get('schema') != 2:
        raise ValueError("Unknown Workbench storage format.")
    if 'data_root' in data:
        control,root = requested,_root(data['data_root'])
    elif 'control' in data:
        control,root = _root(data['control']),requested
    else:
        SourceMove.read(requested)
        return requested,requested
    _plain_folder(control)
    _plain_folder(root)
    pointer = json.loads(_marker(control) or b'{}')
    profile = _marker(root)
    if (control==root or pointer.get('schema')!=2 or _root(pointer.get('data_root'))!=root
            or not profile or hashlib.sha256(profile).hexdigest()!=pointer.get('profile_sha256')
            or _root(json.loads(profile).get('control'))!=control):
        raise ValueError("Workbench data location does not match this installation.")
    move = SourceMove.read(root)
    history = move.roots.get('state') if move else None
    if not history or history[0]!=control or history[-1]!=root:
        raise ValueError("Workbench storage history does not match the data folder.")
    for name in ('review.sqlite3','bulk-preparation.sqlite3','organizer.sqlite3'):
        file=root/name
        if not file.is_file() or file.is_symlink() or getattr(file.lstat(),'st_file_attributes',0) & 0x400:
            raise ValueError("The relocated Workbench database set is incomplete.")
    return control,root


class SourceMove:
    def __init__(self, old, new):
        self.old = Path(old)
        self.new = Path(new)
        if not self.old.is_absolute() or not self.new.is_absolute() or self.old == self.new:
            raise ValueError("A source move needs two distinct absolute paths.")
        self.roots = {'sources':(self.old,self.new)}
        self.stamp_index = None

    @classmethod
    def read(cls, state):
        raw = _marker(Path(state))
        if raw is None:
            return None
        data = json.loads(raw)
        if data.get("schema")==1:
            return cls(data["from"],data["to"])
        roots = data.get('roots')
        if (data.get('schema')!=2 or not isinstance(roots,dict) or 'sources' not in roots
                or set(roots)-{'sources','library','state'} or 'data_root' in data):
            raise ValueError("Unknown Workbench source relocation format.")
        paths = {}
        seen = []
        for role,chain in roots.items():
            if not isinstance(chain,list) or not 2<=len(chain)<=16:
                raise ValueError("Invalid Workbench storage history.")
            paths[role] = tuple(_root(name) for name in chain)
            for path in paths[role]:
                if any(path.is_relative_to(prev) or prev.is_relative_to(path) for prev in seen):
                    raise ValueError("Overlapping Workbench storage locations.")
                seen.append(path)
        move=cls(paths['sources'][0],paths['sources'][-1])
        move.roots=paths
        if 'stamps_sha256' in data:
            move.stamp_index=(Path(state)/'relocation-stamps.json',data['stamps_sha256'])
        return move

    @cached_property
    def stamps(self):
        if not self.stamp_index:
            return {}
        path,digest=self.stamp_index
        if path.is_symlink() or getattr(path.lstat(),'st_file_attributes',0) & 0x400:
            raise ValueError("Invalid relocation stamp file.")
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=digest:
            raise ValueError("Relocation file identities changed.")
        return json.loads(raw)

    def translated_stamp(self,path,stamp):
        # Only exact, byte-verified pairs recorded at cutover can transfer.
        # Never regenerate stamps from whatever happens to be on disk today.
        if path and stamp and self.stamp_index:
            pair=self.stamps.get(path)
            if pair and pair[0]==stamp:
                return pair[1]
        return stamp

    @staticmethod
    def translate(value, source, destination):
        if not isinstance(value, str):
            return value
        prefix = str(source).replace("\\", "/")
        normalized = value.replace("\\", "/")
        if normalized[:len(prefix)].casefold() != prefix.casefold():
            return value
        suffix = normalized[len(prefix):]
        if suffix and not suffix.startswith("/"):
            return value
        if '..' in suffix.split('/'):
            raise ValueError('Invalid saved relative path.')
        separator = "\\" if "\\" in value else "/"
        return (str(destination).replace("\\", "/") + suffix).replace("/", separator)

    def _mapped(self, path, index):
        for chain in self.roots.values():
            for prefix in chain:
                if prefix!=chain[index]:
                    result=self.translate(path,prefix,chain[index])
                    if result!=path:
                        return result
        return path

    def current(self, path):
        return self._mapped(path,-1)

    def original(self, path):
        return self._mapped(path,0)


def installation(move):
    default = Path.home() / "Desktop" / "SMG"
    return Path(move.current(str(default))) if move else default

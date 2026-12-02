"""Resolve a verified local source move and preserve pre-move decision identities."""
import json
from pathlib import Path


class SourceMove:
    def __init__(self, old, new):
        self.old = Path(old)
        self.new = Path(new)
        if not self.old.is_absolute() or not self.new.is_absolute() or self.old == self.new:
            raise ValueError("A source move needs two distinct absolute paths.")

    @classmethod
    def read(cls, state):
        if (Path(state)/'source-move-pending.json').exists():
            raise ValueError("A source move is pending. Complete its recovery before opening Workbench.")
        path = Path(state) / "source-relocation.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema") != 1:
            raise ValueError("Unknown Workbench source relocation format.")
        return cls(data["from"], data["to"])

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
        separator = "\\" if "\\" in value else "/"
        return (str(destination).replace("\\", "/") + suffix).replace("/", separator)

    def current(self, path):
        return self.translate(path, self.old, self.new)

    def original(self, path):
        return self.translate(path, self.new, self.old)


def installation(move):
    default = Path.home() / "Desktop" / "SMG"
    return Path(move.current(str(default))) if move else default

import json
import os
from pathlib import Path


class PersistentDict(dict):
    """Drop-in dict replacement that auto-saves to disk (disabled during pytest)."""

    def __init__(self, filepath: str):
        super().__init__()
        self._filepath = Path(filepath)
        self._load()

    def _is_test(self) -> bool:
        return bool(os.getenv("PYTEST_CURRENT_TEST"))

    def _load(self):
        if self._is_test() or not self._filepath.exists():
            return
        try:
            data = json.loads(self._filepath.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                super().update(data)
        except Exception:
            pass

    def _save(self):
        if self._is_test():
            return
        self._filepath.parent.mkdir(parents=True, exist_ok=True)
        self._filepath.write_text(json.dumps(dict(self), indent=2), encoding="utf-8")

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self._save()

    def __delitem__(self, key):
        super().__delitem__(key)
        self._save()

    def pop(self, *args):
        res = super().pop(*args)
        self._save()
        return res

    def clear(self):
        super().clear()
        self._save()

    def update(self, *args, **kwargs):
        super().update(*args, **kwargs)
        self._save()

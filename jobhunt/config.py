import tomllib
from pathlib import Path

_DEFAULTS = {
    "llm": {"provider": "claude"},
    "server": {"port": 8580},
    "scanner": {"auto_scan": False, "interval_hours": 24},
}

DEFAULT_DATA_DIR = Path.home() / ".jobhunt"


class Config:
    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR):
        self._data_dir = data_dir
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._values: dict = {}
        self.load()

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    @property
    def db_path(self) -> Path:
        return self._data_dir / "data.db"

    @property
    def config_path(self) -> Path:
        return self._data_dir / "config.toml"

    def load(self):
        self._values = _deep_copy(_DEFAULTS)
        if self.config_path.exists():
            with open(self.config_path, "rb") as f:
                user = tomllib.load(f)
            _deep_merge(self._values, user)

    def get(self, dotted_key: str):
        parts = dotted_key.split(".")
        node = self._values
        for p in parts:
            if not isinstance(node, dict) or p not in node:
                return None
            node = node[p]
        return node

    def set(self, dotted_key: str, value):
        parts = dotted_key.split(".")
        node = self._values
        for p in parts[:-1]:
            if p not in node:
                node[p] = {}
            node = node[p]
        node[parts[-1]] = value

    def save(self):
        lines = _to_toml(self._values)
        self.config_path.write_text(lines)


def _deep_copy(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        out[k] = _deep_copy(v) if isinstance(v, dict) else v
    return out


def _deep_merge(base: dict, override: dict):
    for k, v in override.items():
        if k in base and isinstance(base[k], dict) and isinstance(v, dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


def _to_toml(d: dict, prefix: str = "") -> str:
    lines = []
    scalars = {k: v for k, v in d.items() if not isinstance(v, dict)}
    tables = {k: v for k, v in d.items() if isinstance(v, dict)}
    for k, v in scalars.items():
        if isinstance(v, bool):
            lines.append(f"{k} = {'true' if v else 'false'}")
        elif isinstance(v, int):
            lines.append(f"{k} = {v}")
        else:
            lines.append(f'{k} = "{v}"')
    for k, v in tables.items():
        section = f"{prefix}.{k}" if prefix else k
        lines.append(f"\n[{section}]")
        lines.append(_to_toml(v, section))
    return "\n".join(lines)

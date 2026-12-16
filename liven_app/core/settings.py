"""Настройки: папка результатов и включено/выключено."""
import json
from dataclasses import dataclass, asdict
from pathlib import Path

from .paths import data_dir, default_output_dir


@dataclass
class Settings:
    output_dir: str = ""
    enabled: bool = True
    open_folder_after: bool = False

    @property
    def out(self) -> Path:
        p = Path(self.output_dir) if self.output_dir else default_output_dir()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @staticmethod
    def _file() -> Path:
        return data_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        try:
            raw = json.loads(cls._file().read_text("utf-8"))
            known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
            return cls(**known)
        except Exception:
            return cls()

    def save(self) -> None:
        self._file().write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), "utf-8")

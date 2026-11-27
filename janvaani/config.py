"""Settings. Override with environment variables."""
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_e = os.environ.get


@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: Path(_e("JANVAANI_DATA", ROOT / "data")))
    models_dir: Path = field(default_factory=lambda: Path(_e("JANVAANI_MODELS", ROOT / "models")))
    seed_csv: Path = field(default_factory=lambda: ROOT / "data" / "complaints_seed.csv")

    whisper_size: str = _e("WHISPER_MODEL", "small")        # tiny / base / small / medium
    whisper_device: str = _e("WHISPER_DEVICE", "auto")      # auto / cpu / cuda
    whisper_compute: str = _e("WHISPER_COMPUTE", "int8")

    ollama_url: str = _e("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = _e("OLLAMA_MODEL", "llama3.2")
    ollama_timeout: int = int(_e("OLLAMA_TIMEOUT", "90"))

    @property
    def db_path(self):
        return self.data_dir / "janvaani.db"

    @property
    def bert_dir(self):
        return self.models_dir / "bert-complaints"

    def ensure_dirs(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        return self

"""Speech-to-text with Whisper (faster-whisper). Loaded lazily; the app still runs without it."""
import threading


class WhisperSTT:
    def __init__(self, cfg):
        self.cfg = cfg
        self._model = None
        self._lock = threading.Lock()
        self.error = None
        try:
            import faster_whisper  # noqa: F401
            self.installed = True
        except ImportError:
            self.installed = False
            self.error = "faster-whisper is not installed"

    @property
    def available(self):
        return self.installed

    def _load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(self.cfg.whisper_size, device=self.cfg.whisper_device,
                                           compute_type=self.cfg.whisper_compute)
        return self._model

    def transcribe(self, path, language=None):
        """Return {'text', 'language', 'english'}. `english` is a translation when the speech is not English."""
        model = self._load()
        segs, info = model.transcribe(path, language=language or None, task="transcribe", vad_filter=True, beam_size=5)
        text = " ".join(s.text.strip() for s in segs).strip()
        lang = info.language
        english = text
        if lang != "en" and text:
            segs2, _ = model.transcribe(path, language=lang, task="translate", vad_filter=True, beam_size=5)
            english = " ".join(s.text.strip() for s in segs2).strip() or text
        return {"text": text, "language": lang, "english": english}

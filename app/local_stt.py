"""Local Indonesian recognition for the 16 kHz PCM voice notes from the app."""

import io
import os
import threading
import wave
from functools import lru_cache
from pathlib import Path
from .core import fail

_lock = threading.Lock()


@lru_cache(maxsize=1)
def _load(path):
    from pywhispercpp.model import Model

    return Model(
        path,
        language="id",
        n_threads=2,
        print_progress=False,
        print_realtime=False,
        no_context=True,
        translate=False,
    )


def transcription(raw):
    path = os.environ["WHISPER_MODEL_PATH"]
    if not Path(path).is_file():
        fail("model_tidak_ditemukan", 503)
    try:
        with wave.open(io.BytesIO(raw), "rb") as wav:
            n = wav.getnframes()
            if (
                wav.getnchannels(),
                wav.getsampwidth(),
                wav.getframerate(),
                wav.getcomptype(),
            ) != (1, 2, 16000, "NONE"):
                fail("gunakan_wav_pcm_mono_16khz_16bit", 415)
            if n < 4000 or n > 30 * 16000:
                fail("durasi_harus_025_sampai_30_detik", 422)
            pcm = wav.readframes(n)
            if len(pcm) != 2 * n:
                fail("wav_tidak_lengkap", 422)
    except (EOFError, wave.Error, ValueError):
        fail("wav_tidak_valid", 415)
    try:
        import numpy as np

        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        if np.max(np.abs(audio)) < 0.002:
            fail("audio_senyap", 422)
        with _lock:
            model = _load(path)
            text = " ".join(seg.text.strip() for seg in model.transcribe(audio)).strip()
    except (ImportError, OSError, RuntimeError):
        fail("whisper_tidak_tersedia", 503)
    if not text:
        fail("suara_tidak_terbaca", 422)
    return dict(text=text, duration_ms=round(n / 16))

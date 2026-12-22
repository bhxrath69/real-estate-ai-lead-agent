"""Voice turn: speech-to-text (faster-whisper) -> agent -> text-to-speech (Piper CLI).

Each step is timed so the latency table has real numbers.
"""
import subprocess
import time

from agent import run_turn
from config import BASE_DIR

PIPER_VOICE = BASE_DIR / "voices" / "en_US-lessac-medium.onnx"  # download a Piper voice into ./voices
_whisper = None


def transcribe(wav_path):
    global _whisper
    from faster_whisper import WhisperModel

    if _whisper is None:  # load once; loading per request costs seconds
        _whisper = WhisperModel("small", device="cpu", compute_type="int8")
    t0 = time.perf_counter()
    segments, info = _whisper.transcribe(wav_path, beam_size=1)
    text = " ".join(seg.text.strip() for seg in segments)
    return {"text": text, "language": info.language, "ms": round((time.perf_counter() - t0) * 1000)}


def speak(text, out_wav):
    t0 = time.perf_counter()
    # Piper reads the text from stdin and writes a WAV file.
    subprocess.run(
        ["piper", "--model", str(PIPER_VOICE), "--output_file", out_wav],
        input=text.encode("utf-8"),
        check=True,
    )
    return {"ms": round((time.perf_counter() - t0) * 1000)}


def voice_turn(session, wav_in, wav_out):
    stt = transcribe(wav_in)

    t0 = time.perf_counter()
    reply = run_turn(session, stt["text"])
    agent_ms = round((time.perf_counter() - t0) * 1000)

    tts = speak(reply, wav_out)
    return {
        "heard": stt["text"],
        "reply": reply,
        "timings_ms": {"stt": stt["ms"], "agent": agent_ms, "tts": tts["ms"]},
    }

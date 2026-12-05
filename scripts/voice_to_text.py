# -*- coding: utf-8 -*-
"""voice_to_text.py - 음성을 글로 받아 적는다. 전부 이 컴퓨터 안에서.

인터넷에 음성을 보내지 않는다. faster-whisper 모델이 로컬에서 돈다.
(영상에서도 "음성과 사진 처리는 인터넷 연결이 없는 프로그램이 컴퓨터 안에서만 한다"고 했다)

    python scripts/voice_to_text.py 녹음.m4a
    python scripts/voice_to_text.py 녹음.ogg --model small
    python scripts/voice_to_text.py 녹음.wav --plain      # 타임코드 없이

처음 실행하면 모델을 한 번 내려받는다(small 약 500MB, 이후 캐시).
텔레그램으로 보낸 음성은 telegram_bridge.py 가 이걸 자동으로 호출한다.
"""
import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent


def load_env():
    envp = ROOT / ".env"
    if not envp.exists():
        return
    for line in envp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def to_wav(src):
    """어떤 오디오든 16kHz 모노 wav 로 바꾼다 (ffmpeg 필요)."""
    src = str(src)
    if src.lower().endswith(".wav"):
        return src, None
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "16000",
           "-c:a", "pcm_s16le", tmp.name]
    try:
        subprocess.run(cmd, check=True)
    except FileNotFoundError:
        raise SystemExit("ffmpeg 을 찾을 수 없습니다. winget install Gyan.FFmpeg")
    except subprocess.CalledProcessError as e:
        raise SystemExit("오디오 변환 실패: %s" % e)
    return tmp.name, tmp.name


def transcribe(path, model_size=None, plain=False):
    load_env()
    model_size = model_size or os.environ.get("WHISPER_MODEL", "small")
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise SystemExit("pip install faster-whisper")

    wav, tmp = to_wav(path)
    try:
        model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=8)
        segments, _info = model.transcribe(
            wav, language="ko", beam_size=5, vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500),
            condition_on_previous_text=False,
        )
        lines = []
        for s in segments:
            t = s.text.strip()
            if not t:
                continue
            if plain:
                lines.append(t)
            else:
                m, sec = divmod(int(s.start), 60)
                lines.append("[%02d:%02d] %s" % (m, sec, t))
        return "\n".join(lines)
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--model", help="tiny | base | small | medium (기본 small)")
    ap.add_argument("--plain", action="store_true", help="타임코드 없이 문장만")
    args = ap.parse_args()

    text = transcribe(args.path, args.model, args.plain)
    print(text if text else "(받아 적을 말이 없었습니다)")


if __name__ == "__main__":
    main()

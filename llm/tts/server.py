import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import lameenc
import numpy as np
from supertonic import TTS

MODEL = "supertonic-3-ko"
VOICE = "F1"
VOICE_LABEL = "한국어 F1 (Supertonic 3)"
TTS_ENGINE = TTS(auto_download=False, intra_op_num_threads=4, inter_op_num_threads=1)
STYLE = TTS_ENGINE.get_voice_style(VOICE)
ENGINE_LOCK = threading.Lock()



DIGITS = "영일이삼사오육칠팔구"


def korean_integer(digits):
    value = int(digits)
    if not value:
        return "영"
    if (digits.startswith("0") and len(digits) > 1) or value >= 100_000_000:
        return " ".join(DIGITS[int(digit)] for digit in digits)
    if value >= 10_000:
        upper, remainder = divmod(value, 10_000)
        return korean_integer(str(upper)) + "만" + (
            " " + korean_integer(str(remainder)) if remainder else ""
        )

    words = []
    for divisor, unit in ((1000, "천"), (100, "백"), (10, "십"), (1, "")):
        digit, value = divmod(value, divisor)
        if digit:
            words.append(("" if digit == 1 and unit else DIGITS[digit]) + unit)
    return "".join(words)


def speak_number(match):
    whole, point, fraction = match[0].partition(".")
    integer = korean_integer(whole)
    if point:
        return integer + " 점 " + " ".join(DIGITS[int(digit)] for digit in fraction)
    return integer


def spoken_text(text):
    text = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}\s+|[-*]\s+)", "", text)
    text = text.replace("**", "").replace("`", "")
    for suffix, korean in (("mmHg", "밀리미터 수은주"), ("mg/dL", "밀리그램 퍼 데시리터"), ("°C", "도"), ("%", "퍼센트")):
        text = re.sub(r"(?<=\d)\s*" + re.escape(suffix), " " + korean, text)
    text = re.sub(r"혈압(?:은|이)?\s*(\d{2,3})(?:\s*/\s*|\s*에\s*)(\d{2,3})", r"수축기 혈압 \1, 이완기 혈압 \2", text)
    text = re.sub(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?(?![A-Za-z0-9_]|\.\d)", speak_number, text)
    return text.strip()


class SpeechHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        return

    def send_bytes(self, status, mime, data):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, status, data):
        self.send_bytes(status, "application/json", json.dumps(data, ensure_ascii=False).encode())

    def do_GET(self):
        if self.path == "/health":
            self.send_json(200, {"status": True, "model": MODEL})
        elif self.path == "/v1/audio/models":
            self.send_json(200, {"models": [{"id": MODEL}]})
        elif self.path == "/v1/audio/voices":
            self.send_json(200, {"voices": [{"id": VOICE, "name": VOICE_LABEL}]})
        else:
            self.send_json(404, {"error": {"message": "Unknown endpoint"}})

    def do_POST(self):
        if self.path != "/v1/audio/speech":
            self.send_json(404, {"error": {"message": "Unknown endpoint"}})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                raise ValueError
            payload = json.loads(self.rfile.read(size))
            text = spoken_text(payload["input"])
            if not text or len(text) > 4096:
                raise ValueError
        except (TypeError, ValueError, KeyError, AttributeError, UnicodeError):
            self.send_json(400, {"error": {"message": "Expected 1 to 4096 characters of text"}})
            return

        try:
            with ENGINE_LOCK:
                audio, _ = TTS_ENGINE.synthesize(
                    text, voice_style=STYLE, lang="ko", total_steps=10, speed=0.92
                )
            audio = np.asarray(audio).reshape(-1)
            pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
            encoder = lameenc.Encoder()
            encoder.set_bit_rate(96)
            encoder.set_in_sample_rate(TTS_ENGINE.sample_rate)
            encoder.set_channels(1)
            encoder.set_quality(2)
            data = encoder.encode(pcm) + encoder.flush()
        except Exception as error:
            print(f"Synthesis failed: {type(error).__name__}", flush=True)
            self.send_json(500, {"error": {"message": "Local synthesis failed"}})
            return
        self.send_bytes(200, "audio/mpeg", data)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 17881), SpeechHandler) as server:
        print("Korean TTS listening on 127.0.0.1:17881", flush=True)
        server.serve_forever()

"""Write the test tones this example uses: python3 make_media.py"""

import math
import struct
import wave
from pathlib import Path

RATE = 44100


def tone(path: Path, seconds: float, freqs: list[float]) -> None:
    frames = bytearray()
    for i in range(int(RATE * seconds)):
        for f in freqs:
            sample = 0.3 * math.sin(2 * math.pi * f * i / RATE)
            frames += struct.pack("<h", int(sample * 32767))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(len(freqs))
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))


if __name__ == "__main__":
    media = Path(__file__).parent / "media"
    media.mkdir(exist_ok=True)
    tone(media / "tone-mono.wav", 2.0, [440.0])
    tone(media / "tone-stereo.wav", 3.0, [440.0, 660.0])  # L 440 Hz, R 660 Hz

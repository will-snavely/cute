"""Write the test media this example uses (needs ffmpeg): python3 make_media.py"""

import subprocess
from pathlib import Path

MEDIA = Path(__file__).parent / "media"


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


if __name__ == "__main__":
    MEDIA.mkdir(exist_ok=True)
    # 6 s 960x540 test pattern with a stereo tone: 440 Hz left, 660 Hz right.
    ffmpeg(
        "-f", "lavfi", "-i", "testsrc2=size=960x540:rate=30:duration=6",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
        "-f", "lavfi", "-i", "sine=frequency=660:duration=6",
        "-filter_complex", "[1:a][2:a]join=inputs=2:channel_layout=stereo[a]",
        "-map", "0:v", "-map", "[a]",
        "-c:v", "libx264", "-crf", "35", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
        str(MEDIA / "clip.mp4"),
    )
    # 800x600 still: a test pattern frame.
    ffmpeg("-f", "lavfi", "-i", "smptebars=size=800x600", "-frames:v", "1", str(MEDIA / "bars.png"))

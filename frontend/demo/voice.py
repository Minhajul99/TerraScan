"""The voice of the demo video (T-10.3): speaks script.json and puts it under the recording.

    python frontend/demo/voice.py speak FOLDER              # one clip for each text
    node demo/record.mjs VIDEO.webm FOLDER                  # in frontend/, writes cues.json
    python frontend/demo/voice.py mix FOLDER VIDEO.webm OUT.mp4

`speak` sends the texts of script.json to the Read Aloud service of Microsoft Edge, and nothing
else. It needs requirements-demo.txt, in an environment of its own.
"""

import argparse
import asyncio
import json
import subprocess
import wave
from itertools import pairwise
from pathlib import Path

import edge_tts
import imageio_ffmpeg

SCRIPT = Path(__file__).with_name("script.json")
VOICE = "en-US-AndrewMultilingualNeural"
# Cuts the silence before and after the words, so that the pauses are ours.
TRIM = "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05"


def ffmpeg(*args: str) -> None:
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", *args]
    subprocess.run(command, check=True)  # noqa: S603 - our own arguments, no shell


def spoken(part: dict[str, str]) -> str:
    return part.get("spoken") or part["caption"]


async def whole_text(text: str, voice: str) -> tuple[bytes, list[tuple[float, str]]]:
    """All texts in one request: the sound, and the start of each sentence in seconds.

    The service sometimes closes the connection without a sound. A later try then works.
    """
    for pause in (30, 0):
        sound, sentences = b"", []
        try:
            async for event in edge_tts.Communicate(text, voice).stream():
                if event["type"] == "audio":
                    sound += event["data"]
                elif event["type"] == "SentenceBoundary":
                    sentences.append((event["offset"] / 1e7, event["text"]))
            return sound, sentences
        except edge_tts.exceptions.EdgeTTSException as error:
            if not pause:
                raise
            print(f"{type(error).__name__}, next try in {pause} s", flush=True)
            await asyncio.sleep(pause)
    raise AssertionError


def letters(text: str) -> str:
    return "".join(c for c in text if c.isalnum())


def starts(texts: list[str], sentences: list[tuple[float, str]]) -> list[float]:
    """When each text starts. A text has one or more sentences."""
    found = []
    rest = iter(sentences)
    for text in texts:
        said, first = "", None
        while letters(said) != letters(text):
            start, sentence = next(rest)
            first = start if first is None else first
            said += sentence
            if not letters(text).startswith(letters(said)):
                raise SystemExit(f"expected {text!r}, the service said {said!r}")
        found.append(first or 0.0)
    return found


def speak(folder: Path, voice: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    parts = json.loads(SCRIPT.read_text(encoding="utf-8"))
    texts = [spoken(part) for part in parts]
    sound, sentences = asyncio.run(whole_text("\n".join(texts), voice))
    whole = folder / "whole.mp3"
    whole.write_bytes(sound)
    begin = starts(texts, sentences)
    seconds = {}
    for part, start, end in zip(parts, begin, [*begin[1:], None], strict=True):
        wav = folder / f"{part['id']}.wav"
        cut = f"atrim=start={start}" + (f":end={end}" if end else "")
        trim = f"{cut},asetpts=PTS-STARTPTS,{TRIM},areverse,{TRIM},areverse"
        ffmpeg("-i", str(whole), "-af", trim, "-ar", "48000", "-ac", "1", str(wav))
        with wave.open(str(wav)) as clip:
            seconds[part["id"]] = clip.getnframes() / clip.getframerate()
        print(f"{seconds[part['id']]:5.1f} s  {part['id']}")
    (folder / "seconds.json").write_text(json.dumps(seconds, indent=2), encoding="utf-8")
    print(f"{sum(seconds.values()):5.1f} s in all")


def mix(folder: Path, video: Path, output: Path) -> None:
    cues = json.loads((folder / "cues.json").read_text(encoding="utf-8"))
    seconds = json.loads((folder / "seconds.json").read_text(encoding="utf-8"))
    order = sorted(cues, key=cues.__getitem__)
    for now, after in pairwise(order):
        if cues[now] + seconds[now] > cues[after]:
            raise SystemExit(f"{now} is still being spoken when {after} starts")
    inputs = [arg for name in order for arg in ("-i", str(folder / f"{name}.wav"))]
    delays = [
        f"[{i}]adelay={round(cues[name] * 1000)}[a{i}]" for i, name in enumerate(order, start=1)
    ]
    every = "".join(f"[a{i}]" for i in range(1, len(order) + 1))
    # -16 LUFS is a usual loudness for speech on the web.
    join = f"{every}amix=inputs={len(order)}:normalize=0,loudnorm=I=-16:TP=-1.5,apad[voice]"
    ffmpeg(
        *("-i", str(video), *inputs, "-filter_complex", ";".join([*delays, join])),
        *("-map", "0:v", "-map", "[voice]", "-shortest"),
        *("-c:v", "libx264", "-crf", "20", "-preset", "medium", "-pix_fmt", "yuv420p"),
        *("-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(output)),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("speak")
    first.add_argument("folder", type=Path)
    first.add_argument("--voice", default=VOICE)
    second = commands.add_parser("mix")
    for name in ("folder", "video", "output"):
        second.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.command == "speak":
        speak(args.folder, args.voice)
    else:
        mix(args.folder, args.video, args.output)


if __name__ == "__main__":
    main()

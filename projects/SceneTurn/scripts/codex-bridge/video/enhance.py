import fcntl
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image
from spandrel import ModelLoader
import torch


def report(percent):
    print(percent, flush=True)


def probe(*args):
    return json.loads(subprocess.check_output(["ffprobe", "-v", "error", *args, "-of", "json"], timeout=120))


def run(*args):
    subprocess.run(args, check=True, timeout=1200, stdin=subprocess.DEVNULL)


def main(runtime):
    assert torch.backends.mps.is_available(), "MPS 不可用"
    source = "source.mp4"
    metadata = probe("-show_format", "-show_streams", "-protocol_whitelist", "file,pipe", "-i", source)
    streams = metadata["streams"]
    video = next(stream for stream in streams if stream["codec_type"] == "video")
    rate = Fraction(video["avg_frame_rate"])
    assert 1 <= rate <= 60
    assert float(metadata["format"]["duration"]) <= 60.1
    cuts = probe("-f", "lavfi", "-i", f"movie={source},fps={rate},select=gt(scene\\,0.24)",
                 "-show_frames", "-show_entries", "frame=pts")
    protected = {int(frame["pts"]) for frame in cuts["frames"]}

    original = Path("original")
    original.mkdir()
    run("ffmpeg", "-v", "error", "-protocol_whitelist", "file,pipe", "-i", source, "-map", "0:v:0", "-vf", f"fps={rate}",
        "-compression_level", "1", str(original / "%06d.png"))
    frames = sorted(original.glob("*.png"))
    assert frames
    report(8)

    model = ModelLoader().load_from_file(str(runtime / "RealESRGAN_x2plus.pth")).eval().to("mps").half()
    assert model.scale == 2
    enhanced = Path("enhanced")
    enhanced.mkdir()
    with torch.inference_mode():
        for index, path in enumerate(frames, 1):
            with Image.open(path) as image:
                rgb = np.array(image.convert("RGB"))
            pixels = torch.from_numpy(rgb).permute(2, 0, 1).unsqueeze(0).to("mps", dtype=torch.float16) / 255
            output = model(pixels).squeeze(0).permute(1, 2, 0)
            image = (output * 255).round().clamp(0, 255).to(dtype=torch.uint8).cpu().numpy()
            Image.fromarray(image).save(enhanced / path.name, compress_level=1)
            path.unlink()
            if index % 12 == 0 or index == len(frames):
                report(8 + index * 56 // len(frames))
    with Image.open(enhanced / frames[0].name) as image:
        width, height = image.size
    scale = min(1920 / max(width, height), 1080 / min(width, height))
    width, height = max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2)
    sequence = Path("sequence")
    sequence.mkdir()
    rife = runtime / "rife-metal-macos-arm64"

    def interpolate(index):
        left = enhanced / frames[index - 1].name
        middle = sequence / f"{2 * index:06}.png"
        os.link(left, sequence / f"{2 * index - 1:06}.png")
        if index == len(frames) or index in protected:
            os.link(left, middle)
        else:
            right = enhanced / frames[index].name
            run(str(rife / "bin/rife-metal"), "-0", str(left), "-1", str(right),
                "-m", str(rife / "share/rife-metal/rife-v4.25.rmw"), "-o", str(middle))

    with ThreadPoolExecutor(max_workers=2) as workers:
        for index, _ in enumerate(workers.map(interpolate, range(1, len(frames) + 1)), 1):
            if index % 12 == 0 or index == len(frames):
                report(64 + index * 27 // len(frames))

    audio = "copy" if all(stream["codec_name"] == "aac" for stream in streams if stream["codec_type"] == "audio") else "aac"
    run("ffmpeg", "-v", "error", "-framerate", str(rate * 2), "-i", str(sequence / "%06d.png"),
        "-protocol_whitelist", "file,pipe", "-i", source, "-map", "0:v:0", "-map", "1:a?", "-map_metadata", "-1", "-vf",
        f"scale={width}:{height}:flags=lanczos:out_color_matrix=bt709,setsar=1",
        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
        "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=13:matrix_coefficients=1:video_full_range_flag=0",
        "-c:a", audio, "-movflags", "+faststart", "result.mp4")
    run("ffmpeg", "-v", "error", "-xerror", "-i", "result.mp4", "-f", "null", "-")
    report(96)


runtime = Path(sys.argv[1]).resolve()
with (runtime / "processing.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    main(runtime)

import argparse
import os
import subprocess
import sys
import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "blender"))
from build_scene import build_scene


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser()
    parser.add_argument("--chunk", type=int, default=0)
    parser.add_argument("--total-chunks", type=int, default=1)
    parser.add_argument("--quality", choices=["preview", "hd"], default="hd")
    parser.add_argument("--timeline", type=str, default=os.path.join(ROOT, "output", "timeline.json"))
    return parser.parse_args(argv)


def main():
    args = parse_args()
    scene, total_frames, fps = build_scene(args.timeline, quality=args.quality)

    frames_per_chunk = (total_frames + args.total_chunks - 1) // args.total_chunks
    start_f = args.chunk * frames_per_chunk + 1
    end_f = min(total_frames, (args.chunk + 1) * frames_per_chunk)

    out_dir = os.path.join(ROOT, "output")
    frame_dir = os.path.join(out_dir, f"frames_chunk_{args.chunk}")
    os.makedirs(frame_dir, exist_ok=True)

    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 94

    print(f"[blender] Chunk {args.chunk + 1}/{args.total_chunks} ({args.quality}): frames {start_f}..{end_f} / {total_frames}")

    for idx, f in enumerate(range(start_f, end_f + 1), start=1):
        scene.frame_set(f)
        scene.render.filepath = os.path.join(frame_dir, f"frame_{idx:05d}.jpg")
        bpy.ops.render.render(write_still=True)
        if idx % 10 == 0 or f == end_f:
            print(f"[blender] Chunk {args.chunk}: rendered {idx}/{end_f - start_f + 1} frames", flush=True)

    chunk_mp4 = os.path.join(out_dir, f"chunk_{args.chunk}.mp4")
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-framerate", str(fps),
            "-i", os.path.join(frame_dir, "frame_%05d.jpg"),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-preset", "veryfast",
            "-crf", "18",
            "-g", str(fps),
            "-movflags", "+faststart",
            chunk_mp4,
        ],
        check=True,
    )
    print(f"[blender] Chunk {args.chunk} encoded: {chunk_mp4}", flush=True)


if __name__ == "__main__":
    main()

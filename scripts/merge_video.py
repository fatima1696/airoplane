import argparse
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--chunks-dir", required=True)
    parser.add_argument("--total-chunks", type=int, default=8)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--timeline", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    concat_txt = os.path.join(os.path.dirname(os.path.abspath(args.out)), "concat.txt")
    raw_video = os.path.join(os.path.dirname(os.path.abspath(args.out)), "stitched_raw.mp4")

    with open(concat_txt, "w", encoding="utf-8") as f:
        for i in range(args.total_chunks):
            chunk_path = os.path.abspath(os.path.join(args.chunks_dir, f"video-chunk-{i}", f"chunk_{i}.mp4"))
            if not os.path.exists(chunk_path):
                raise FileNotFoundError(f"Missing rendered chunk: {chunk_path}")
            f.write(f"file '{chunk_path}'\n")

    # Step 1: Losslessly stitch all video chunks
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c:v", "copy", raw_video],
        check=True,
    )

    # Step 2: Overlay crisp HUD telemetry badges (if manifest exists) + mux synced audio
    hud_manifest = os.path.join(ROOT, "assets", "generated", "hud", "manifest.json")
    if os.path.exists(hud_manifest):
        with open(hud_manifest, "r", encoding="utf-8") as f:
            cues = json.load(f)
    else:
        cues = []

    if not cues:
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", raw_video,
                "-i", args.audio,
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                "-shortest",
                args.out,
            ],
            check=True,
        )
    else:
        inputs = ["-i", raw_video, "-i", args.audio]
        filters = []
        last_v = "[0:v]"
        for idx, cue in enumerate(cues):
            inputs.extend(["-i", cue["file"]])
            inp_idx = idx + 2
            scaled_lbl = f"[h{idx}]"
            out_lbl = f"[v{idx}]"
            # Scale badge width to match video width (works for both 540p preview & 1080p HD)
            filters.append(f"[{inp_idx}:v]{last_v}scale2ref=w=iw:h=ow/mdar{scaled_lbl}[base{idx}]")
            filters.append(
                f"[base{idx}]{scaled_lbl}overlay=x=(W-w)/2:y=H*0.09:"
                f"enable='between(t,{cue['t']:.3f},{cue['end']:.3f})'{out_lbl}"
            )
            last_v = out_lbl

        cmd = [
            "ffmpeg", "-y",
            *inputs,
            "-filter_complex", ";".join(filters),
            "-map", last_v,
            "-map", "1:a",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            args.out,
        ]
        subprocess.run(cmd, check=True)

    print(f"[merge] Final video ready: {args.out}")


if __name__ == "__main__":
    main()

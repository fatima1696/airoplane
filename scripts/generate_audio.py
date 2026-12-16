import asyncio
import json
import os
import shutil
import subprocess
import wave
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "config", "script.json")
OUT_DIR = os.path.join(ROOT, "output")
TMP_DIR = os.path.join(OUT_DIR, "audio_tmp")
os.makedirs(TMP_DIR, exist_ok=True)

SAMPLE_RATE = 44100


def fmt_srt_time(seconds: float) -> str:
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms >= 1000:
        seconds += 1
        ms -= 1000
    total_s = int(seconds)
    h = total_s // 3600
    m = (total_s % 3600) // 60
    s = total_s % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def get_wav_duration(wav_path: str) -> float:
    with wave.open(wav_path, "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(rate)


async def synth_edge_tts(text: str, voice: str, rate: str, out_mp3: str) -> bool:
    try:
        import edge_tts
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(text, voice=voice, rate=rate)
                await comm.save(out_mp3)
                if os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 800:
                    return True
            except Exception as exc:
                print(f"[edge-tts] attempt {attempt + 1} failed: {exc}")
                await asyncio.sleep(1.5 * (attempt + 1))
    except ImportError:
        pass
    return False


def synth_fallback_tts(text: str, out_wav: str) -> bool:
    try:
        from gtts import gTTS
        mp3_tmp = out_wav + ".mp3"
        gTTS(text=text, lang="en").save(mp3_tmp)
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3_tmp, "-ar", str(SAMPLE_RATE), "-ac", "1", out_wav],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception as exc:
        print(f"[gTTS fallback] skipped: {exc}")

    if shutil.which("espeak-ng"):
        subprocess.run(["espeak-ng", "-s", "158", "-w", out_wav, text], check=True)
        return True
    return False


def trim_silence_and_convert(src_path: str, dst_wav: str):
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", src_path,
            "-af", "silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB",
            "-ar", str(SAMPLE_RATE), "-ac", "1", dst_wav,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def generate_sfx_bed(duration: float, timeline_shots: list, out_wav: str):
    n_samples = int(round(duration * SAMPLE_RATE))
    t = np.linspace(0, duration, n_samples, endpoint=False)
    rng = np.random.default_rng(42)

    # Smooth jet airflow rumble bed
    white = rng.normal(0, 1, n_samples)
    kernel = np.ones(55) / 55.0
    rumble = np.convolve(white, kernel, mode="same")
    rumble = rumble / (np.max(np.abs(rumble)) + 1e-6) * 0.09

    # Subtle low turbine hum
    turbine = 0.028 * np.sin(2 * np.pi * 64 * t) + 0.015 * np.sin(2 * np.pi * 128 * t)
    bed = rumble + turbine

    for shot in timeline_shots:
        s_idx = int(shot["start"] * SAMPLE_RATE)
        e_idx = min(n_samples, int(shot["end"] * SAMPLE_RATE))
        seg_len = e_idx - s_idx
        if seg_len <= 0:
            continue
        st = np.linspace(0, seg_len / SAMPLE_RATE, seg_len, endpoint=False)

        for cue in shot.get("sfx", []):
            if cue == "pressure_drop_sub":
                freq = np.linspace(115, 38, seg_len)
                env = np.exp(-st * 1.1)
                bed[s_idx:e_idx] += 0.16 * env * np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE)
            elif cue == "shock_snap":
                snap_len = min(seg_len, int(0.35 * SAMPLE_RATE))
                snap_t = np.linspace(0, 0.35, snap_len)
                snap = rng.normal(0, 1, snap_len) * np.exp(-snap_t * 14.0) * 0.36
                bed[s_idx : s_idx + snap_len] += snap
            elif cue == "vapor_bloom":
                env = np.sin(np.pi * np.clip(st / 2.5, 0, 1))
                hiss = np.convolve(rng.normal(0, 1, seg_len), np.ones(14) / 14.0, mode="same")
                bed[s_idx:e_idx] += 0.10 * env * hiss

    bed = np.clip(bed, -0.95, 0.95)
    pcm = (bed * 32767).astype(np.int16)
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


async def main():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    meta = cfg["meta"]
    fps = int(meta.get("fps", 24))
    voice = meta.get("voice", "en-US-AndrewNeural")
    rate = meta.get("voiceRate", "+0%")
    pad = float(meta.get("padSeconds", 0.45))
    end_pad = float(meta.get("endPadSeconds", 0.8))

    cursor = 0.25  # small clean lead-in before narration begins
    timeline_shots = []
    voice_clips = []
    srt_lines = []

    for idx, shot in enumerate(cfg["shots"], start=1):
        text = shot["narration"]
        mp3_path = os.path.join(TMP_DIR, f"{shot['id']}.mp3")
        raw_wav = os.path.join(TMP_DIR, f"{shot['id']}_raw.wav")
        wav_path = os.path.join(TMP_DIR, f"{shot['id']}.wav")

        ok = await synth_edge_tts(text, voice, rate, mp3_path)
        if ok:
            trim_silence_and_convert(mp3_path, wav_path)
        else:
            print(f"[warn] edge-tts unavailable for {shot['id']}, using fallback TTS")
            if not synth_fallback_tts(text, raw_wav):
                raise RuntimeError("No TTS engine succeeded (edge-tts, gTTS, espeak-ng).")
            trim_silence_and_convert(raw_wav, wav_path)

        clip_dur = get_wav_duration(wav_path)
        shot_start = round(cursor, 3)
        shot_end = round(cursor + clip_dur + pad, 3)

        # Build exact HUD cue times from shot fractions
        resolved_hud = []
        for h in shot.get("hud", []):
            resolved_hud.append({
                "t": round(shot_start + h["frac_start"] * (shot_end - shot_start), 3),
                "end": round(shot_start + h["frac_end"] * (shot_end - shot_start), 3),
                "label": h["label"],
                "accent": h["accent"],
            })

        timeline_shots.append({
            "id": shot["id"],
            "scene": shot["scene"],
            "start": shot_start,
            "end": shot_end,
            "start_frame": int(round(shot_start * fps)) + 1,
            "end_frame": int(round(shot_end * fps)),
            "narration": text,
            "hud": resolved_hud,
            "sfx": shot.get("sfx", []),
        })

        srt_lines.append(
            f"{idx}\n{fmt_srt_time(shot_start)} --> {fmt_srt_time(shot_start + clip_dur)}\n{text}\n"
        )
        voice_clips.append((shot_start, wav_path))
        print(f"[audio] {shot['id']}: {shot_start:.2f}s -> {shot_end:.2f}s (voice={clip_dur:.2f}s)")
        cursor = shot_end

    total_duration = round(cursor + end_pad, 3)
    total_frames = int(round(total_duration * fps))
    timeline_shots[-1]["end"] = total_duration
    timeline_shots[-1]["end_frame"] = total_frames

    timeline = {
        "meta": {
            "title": meta["title"],
            "fps": fps,
            "duration": total_duration,
            "total_frames": total_frames,
        },
        "shots": timeline_shots,
    }

    timeline_path = os.path.join(OUT_DIR, "timeline.json")
    with open(timeline_path, "w", encoding="utf-8") as f:
        json.dump(timeline, f, indent=2)

    srt_path = os.path.join(OUT_DIR, "captions.srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_lines))

    # Build SFX bed matched to exact total_duration
    sfx_wav = os.path.join(TMP_DIR, "sfx_bed.wav")
    generate_sfx_bed(total_duration, timeline_shots, sfx_wav)

    # Mix non-overlapping narration clips + SFX bed with FFmpeg
    inputs = ["-i", sfx_wav]
    filter_parts = ["[0:a]volume=0.80[bed]"]
    mix_labels = ["[bed]"]

    for i, (start_sec, wav_path) in enumerate(voice_clips, start=1):
        inputs.extend(["-i", wav_path])
        delay_ms = int(round(start_sec * 1000))
        lbl = f"[v{i}]"
        filter_parts.append(f"[{i}:a]adelay={delay_ms}|{delay_ms},volume=1.45{lbl}")
        mix_labels.append(lbl)

    mix_cmd = (
        ";".join(filter_parts)
        + f";{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
        + f"atrim=0:{total_duration},loudnorm=I=-14:TP=-1.5:LRA=11[outa]"
    )

    final_audio = os.path.join(OUT_DIR, "master_audio.wav")
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", mix_cmd, "-map", "[outa]", final_audio]
    subprocess.run(cmd, check=True)
    print(f"[audio] Master audio: {final_audio} ({total_duration:.2f}s / {total_frames} frames @ {fps}fps)")


if __name__ == "__main__":
    asyncio.run(main())

# Transonic Vapor Cone — Blender 4.2 Cycles 9:16 Explainer (Parallel GitHub Actions)

A copyright-safe, photoreal-style **Blender 4.2 LTS Cycles** explainer video pipeline designed to render fast across **8 parallel GitHub Actions runners**, with **audio-first dynamic timing** so narration never overlaps or cuts off.

## Key Upgrades Over WebGL/Three.js
- **True Volumetric Shaders & Physical Sky:** Cycles `Principled Volume` transonic vapor cone + Nishita physical sky + animated Fresnel ocean waves morphing into sunlit desert dunes.
- **Audio-First Dynamic Timing:** `scripts/generate_audio.py` measures every voiceover clip's exact duration first and writes `output/timeline.json` so all 8 Blender runners stay 100% synced—zero overlapping voices, zero mid-sentence cutoffs.
- **9:16 Vertical Framing & Textured Instruments:** Properly framed swept-delta canard interceptor jet + vertically stacked 1024px textured Barometric Pressure Dial (`0.4`–`1.2 BAR`), Volumetric Glass Expansion Chamber, and Graduated Celsius Thermometer (`+20°C` to `-10°C` with Dew Point marker).
- **Preview & HD Modes:** Choose `preview` (540×960, ~3 min) to verify visuals quickly, or `hd` (1080×1920, ~12–18 min) for final upload.

## How to Render on GitHub
1. Push all files from this folder (including `.github/workflows/render-blender.yml`) to a GitHub repository.
2. Open the **Actions** tab → **Render 9x16 Vapor Cone (Blender Cycles Parallel)** → **Run workflow**.
3. Pick **`preview`** (fast test) or **`hd`** (full 1080×1920) and click **Run workflow**.
4. When the **merge** job turns green, download **`vapor-cone-blender-9x16`** from the **Artifacts** section at the bottom of the Summary page (`vapor-cone-blender-9x16.mp4` + `captions.srt`).

# 360° Bike Viewer: workflow and reference

Everything needed to turn a set of turntable-style photos of a motorcycle into a drag-to-rotate 360° viewer, and to host it on Railway.

**The pipeline in one line:** shoot → `normalize_frames.py` (cut out, size, centre, shadow) → `output_final/` WebP frames → `index.html` viewer → deploy.

---

## 1. What's in this project

| File | What it is |
| --- | --- |
| `normalize_frames.py` | Cuts out the background, scales and centres every frame, adds a shadow, saves numbered WebP/PNG frames. |
| `bike-360-viewer.html` | The viewer page (drag to rotate, loader, "360° view" hint). Rename to `index.html` when deploying. |
| `Dockerfile`, `Caddyfile`, `.gitignore` | Railway deployment files (Caddy static server). Not needed if you use Railway's "Website" service (see section 8). |

Recommended folder for **one bike** on your computer:

```
F:\honda\
  .venv\                      Python virtual environment
  normalize_frames.py
  IMG_8983.png ...            your original photos
  output\                     (step 1 result, optional)
  output_final\               final frames used by the website
```

Recommended repository for **deployment**:

```
bike-viewer/
  Dockerfile
  Caddyfile
  .gitignore
  www/
    index.html                the viewer
    output_final/
      bike_001.webp ... bike_032.webp
```

---

## 2. Shooting guide (what we learned)

The photos decide most of the quality. Fixing problems afterwards is possible but only partly.

**Camera and distance** (this matters most)
- Put the camera **low, at about axle or seat height (roughly 0.5 to 0.7 m)** and keep it **level** (do not tilt it down).
- Stand **far back, 8 to 10 m**, and use a **long lens, about 150 to 200 mm full-frame equivalent**.
- Why: a close, high camera makes the wheel nearer the camera look lower and bigger, so in three-quarter views one wheel looks "lifted" (front wheel in some frames, rear in others). This happened on the first bike. These distances are a starting point, not tested numbers: shoot 5 test frames and check them before the full set.
- **Never change zoom, distance, height or tilt between frames.** Lock the lens and tripod.

**The bike**
- Put it on the centre stand or a paddock stand, **handlebar locked straight**.
- Plain, light backdrop and floor; soft, even light (open shade or large softboxes). Avoid direct sun.
- Stay behind the camera and wear dark clothing, so you do not show in the tank, mirrors or chrome.
- A polarizing filter helps with glare on glossy paint.

**Camera settings**
- Manual exposure, ISO, white balance and focus (set once, then lock). About f/8 to f/11. Use a remote or timer. RAW if possible, edited with identical settings.
- Export the photos as square (1:1) images, with the bike roughly centred.

**Frame count and spacing**
- **72 frames (every 5°)** looks smooth. **36 (every 10°)** is the minimum for a decent result. The first bike used 32 after removing overlapping frames.
- **The frames must cover exactly one turn.** On the first bike, 36 frames went about 405° round, so the last frames repeated the first angles and the loop jumped. Check that the last frame is *one step before* the first frame's angle, not equal to it.
- Mark the camera positions on the floor (tape). Positions on a circle of radius *R* around the bike's centre are spaced by this chord length:

  **chord = 2 × R × sin(180° ÷ number of frames)**

| Radius R | 36 frames (10°) | 72 frames (5°) | 32 frames (11.25°) |
| --- | --- | --- | --- |
| 5 m | 87 cm | 44 cm | 98 cm |
| 8 m | 139 cm | 70 cm | 157 cm |
| 10 m | 174 cm | 87 cm | 196 cm |

(Alternative: rotate the bike on a turntable with the camera fixed. This is the most consistent if you have a plate big enough.)

---

## 3. One-time setup on your computer (Windows PowerShell)

```powershell
cd F:\honda
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install pillow numpy "rembg[cpu]"
```

- The first run downloads the background-removal model (about 179 MB) to `C:\Users\<you>\.rembg\`. After that it works offline.
- Next time, you only need to activate the environment: `.\.venv\Scripts\Activate.ps1`
- If PowerShell blocks the activation script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

---

## 4. Processing a bike: the commands

Put `normalize_frames.py` in the same folder as the original photos (or give full paths). Run all commands from that folder with the environment active.

### What we ran for the first bike

```powershell
# Step 1: cut out the background, same bike height, centred (the first version of the script had no shadow)
python normalize_frames.py . output --glob "IMG_*.png"

# Step 2: add the contact shadow to the already cut-out frames, producing the final set
python normalize_frames.py output output_final --glob "bike_*.webp" --keep-bg --shadow contact
```

If you repeat Step 1 with the current script, add `--shadow none` so it matches (the default is now `contact`).

### Recommended for the next bikes

**Step 1: cut out and normalise, no shadow. Check the result before going further.**

```powershell
python normalize_frames.py . output --glob "IMG_*.png" --shadow none --report
```

**Step 2: add the shadow and create the final frames.**

```powershell
python normalize_frames.py output output_final --glob "bike_*.webp" --keep-bg --shadow contact
```

**Shortcut: both in one go.** This does the same job, but I have not run it on your own photos:

```powershell
python normalize_frames.py . output_final --glob "IMG_*.png" --shadow contact --report
```

(Doing it in two steps re-saves the WebP once, which costs a little quality. If you care, use `--format png` in Step 1 with `--glob "bike_*.png"` in Step 2.)

### When the wheels look lifted (perspective problem)

Add `--level`. It rotates each frame slightly so both tyres touch the same ground line:

```powershell
python normalize_frames.py . output_final --glob "IMG_*.png" --shadow contact --level --report
# gentler correction if it looks fake:
python normalize_frames.py . output_final --glob "IMG_*.png" --shadow contact --level --level-strength 0.6
```

This reduces the problem but cannot remove it. The best fix is shooting from further away with a longer lens (section 2).

### All options

| Option | Default | What it does |
| --- | --- | --- |
| `src` `dst` | required | Folder with the frames to read, and folder to write the results to. |
| `--glob` | `*.png` | Which files to read, e.g. `"IMG_*.png"` or `"bike_*.webp"`. Always use quotes. |
| `--size` | `1600` | Output size in px (square). Use `1200` for lighter pages. |
| `--margin` | `0.06` | Empty space around the bike (fraction). Use about `0.1` if shadows get clipped at the edges. |
| `--format` | `webp` | `webp` or `png`. |
| `--prefix` | `bike_` | Output names: `bike_001.webp`, `bike_002.webp`, … (numbered in order, no gaps). |
| `--model` | `isnet-general-use` | Cut-out model. Try `u2net` if edges look rough. |
| `--keep-bg` | off | Do not remove backgrounds. Use when the frames are already transparent. |
| `--shadow` | `contact` | `contact`: follows both tyres (best). `soft`: flat strip under the lowest tyre (can make a higher wheel look like it hangs in the air). `real`: tries to keep the real shadow from the photo (did not work on our photos). `none`. |
| `--shadow-strength` | `1.0` | Shadow darkness multiplier. Try `0.7` or `1.4`. |
| `--shadow-lift` | `0.0` | Moves the **soft** shadow up (positive) or down (negative), as a fraction of bike height. Try `0.02` to `0.05`. |
| `--height-mode` | `equal` | `equal`: every bike gets the same height (fixes zoom differences). `smooth`: keeps the natural size change between views. |
| `--smooth-window` | `7` | Neighbouring frames used by `smooth` mode. |
| `--level` | off | Straightens frames so both tyres touch the same line. |
| `--level-strength` | `1.0` | How much of the tilt to remove with `--level` (`0.6` = gentler). |
| `--report` | off | Prints a table of measurements per frame and lists suspicious frames. |

### Output

- `output_final\bike_001.webp … bike_0NN.webp`: the final frames.
- `output_final\_contact_sheet.png`: one picture of all frames with a red centre line and ground line. **Delete it before deploying.**
- At the end, the script prints the viewer settings (`pattern`, `count`, `start`, `pad`).

---

## 5. Checking the result

1. Open `_contact_sheet.png`: the bike should stay centred, on the same ground line, at the same size in every tile.
2. Read the `--report` table. The last column compares each frame's shape with its neighbours. Frames marked `<-- check` have an unusual outline. They are hints: the first and last frames can be flagged just because the loop wraps around, and frames near the front or rear view change shape quickly.
3. Open a few frames at full size, one of each type (side, front, rear, three-quarter). Check for missing mirrors, leftover floor, or chopped spokes.
4. Open the viewer and drag through the whole turn slowly. Watch for jumps, especially where the loop restarts.

**Removing bad or overlapping frames:** move those original photos out of the folder (do not just delete them), then rerun. The script renumbers the rest, so there are no gaps. Then update `count` in the viewer.

---

## 6. Troubleshooting

| Problem | Likely cause and fix |
| --- | --- |
| One wheel looks lifted, switching between front and rear | Perspective from a close, high camera. Use `--level`; for the next shoot, move back and use a longer lens. |
| Shadow looks too low, or a wheel hangs above it | Use `--shadow contact` (the default). With `soft`, adjust `--shadow-lift`. |
| The spin jumps when it loops | The last frames overlap the first angles. Remove 1 to 4 frames from the end and rerun. |
| Bike changes size or shifts between frames | Make sure `--height-mode equal` (default). Frames with leftover floor or a missing part in the cut-out will misalign: check `--report`, try `--model u2net`, or retouch that frame. |
| Rough cut-out edges, mirrors missing | Try `--model u2net`. If still bad, retouch that single frame, then run Step 2 on the fixed folder. |
| Shadow touches the image edge | Use `--margin 0.1`. |
| `rembg is not installed` | Activate the environment and run `pip install "rembg[cpu]"`. |
| Viewer says "No frames found" | `count`, `folder` or `pattern` does not match the real files, or `files` is not empty (see section 7). Press F12 and check the Network tab. |
| 404 for frames that do not exist | `count` is larger than the number of frames. |

---

## 7. The viewer (`index.html`)

Copy `bike-360-viewer.html` to `www/index.html`. All settings are in the `CONFIG` block near the top of the script.

| Setting | Meaning |
| --- | --- |
| `folder` | Folder with the frames, relative to the page (e.g. `"output_final/"`). |
| `pattern` | File name pattern. `{n}` becomes the frame number. `"bike_{n}.webp"` finds `bike_001.webp`. |
| `count` | **Number of frames. Must match exactly.** |
| `start` / `pad` | First number in the file names (1) and zero padding (3 → `001`). |
| `files` | Leave as `[]`. Only fill it with exact file names if your files are not numbered neatly. |
| `startFrame` | Which frame is shown first (10 means `bike_010.webp`). |
| `autoRotate` | `true` turns the bike slowly until the first touch. |
| `secondsPerTurn` | Auto-rotate speed. |
| `dragWidthsPerTurn` | How far you drag for one full turn. Raise it for slower, finer control. |
| `invertDrag` | `true` if the bike turns the wrong way. |
| `padding`, `zoom` | Size of the bike in the view. Raise `zoom` (e.g. 1.2) for bigger; lower it if the bike or shadow gets clipped. |

**More than one colour on one bike:** add another entry to `colors` with its own `folder` and `count` (an example is commented out in the file). Swatches appear automatically when there are two or more entries. Each colour needs its own full set of frames.

**What users see:** a progress bar at the top and a percentage in a circle while loading, then "360° view" until the first touch. Drag or use the left and right arrow keys.

**Test locally** before deploying (the images must load over http, not just by opening the file):

```powershell
cd www
python -m http.server 8000
# open http://localhost:8000
```

**If you ever need a list of exact file names** (PowerShell, in the frames folder):

```powershell
(Get-ChildItem *.webp | Sort-Object Name | ForEach-Object { '"' + $_.Name + '"' }) -join ", " | Set-Clipboard
```

---

## 8. Deploying to Railway

### Option A: Caddy container (what the deployment files are for)

`Dockerfile`:

```dockerfile
FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY www /srv
```

`Caddyfile`:

```
{
    admin off
    auto_https off
}

:{$PORT:8080} {
    root * /srv
    encode zstd gzip
    file_server

    @frames path *.webp
    header @frames Cache-Control "public, max-age=604800"
}
```

`.gitignore`:

```
# keep only the final frames in the repo
*.png
_contact_sheet.png
```

Steps:
1. Build the folder structure from section 1 (delete `_contact_sheet.png` from `output_final`).
2. Push it to a GitHub repository.
3. In Railway: New Project → Deploy from GitHub repo → select it. Railway builds from the Dockerfile.
4. Service → Settings → Networking → **Generate Domain**. Open it on a phone and a computer. A custom domain can be added in the same place.

The Caddy config was validated and tested locally (page 200, frames served as `image/webp` with the cache header, a missing frame gives 404). The Docker build and Railway deployment themselves were not run.

### Option B: Railway Website (static, no container)

Railway's "Website" service serves static files from its edge with no container. I looked up how it works but did not test it on your project:
- Create a **new** service, choose **Website**, and connect the repository. (The "Serve as a Website" button on an existing service cannot be undone, so a new service is safer. Delete the old one only after the new one works.)
- In the service's Settings, set the **Output directory** to `www`.
- Remove `Dockerfile` and `Caddyfile` from what you deploy. This option does not need Caddy.
- Optional cache headers: add a file `www/_headers`:

```
/output_final/*
  Cache-Control: public, max-age=604800
```

### After deploying

- Frames are cached for a week. If you replace frames, give the new files **different names** (or change the `max-age`), or visitors may keep seeing the old ones.
- Check the total size of `output_final`. If it is many MB, re-export with `--size 1200`.
- Test on a phone on mobile data.

---

## 9. Checklist for each new bike

1. Shoot (section 2): camera low and level, far back, long lens, locked settings, exactly one turn, 36 to 72 frames.
2. Copy the photos into a new folder; put `normalize_frames.py` next to them; activate `.venv`.
3. Step 1: `python normalize_frames.py . output --glob "IMG_*.png" --shadow none --report`
4. Check `_contact_sheet.png` and the report; fix or remove bad frames; rerun if needed. Add `--level` if wheels look lifted.
5. Step 2: `python normalize_frames.py output output_final --glob "bike_*.webp" --keep-bg --shadow contact`
6. Delete `_contact_sheet.png`; count the frames.
7. Copy the viewer to `www/index.html`; set `folder`, `count`, and `startFrame` (and extra colours if needed).
8. Test locally with `python -m http.server 8000` from `www`.
9. Push to GitHub and deploy to Railway; test on a phone.

**One site, several bikes:** give each bike its own folder with its own page and frames, for example `www/bike-a/index.html` with `www/bike-a/output_final/…`, and `www/bike-b/index.html` with its own frames. Paths in the viewer are relative, so each page works on its own.

---

## 10. Known limits

- The cut-out uses the `rembg` AI model. Edges are usually good, but check thin parts (spokes, mirror stems) on a few frames.
- Frames are scaled so every bike has the same height. Real perspective differences (the nearer wheel looks bigger) remain unless you shoot further back with a longer lens.
- `--shadow contact` and `--level` were tested on synthetic test images and on the first bike. Always check them by eye on a new bike.
- `--shadow real` did not work well on our photos. Prefer `contact`.

---

## 11. Aligning cut-out frames (`align_frames.py`)

If you use the raw cut-outs (from `cutout_only.py`) instead of `normalize_frames.py`, the bike sits at a different size, ground line and centre in every frame, and it bobs while you drag. After any change to the frames, run:

```powershell
python align_frames.py www\cutouts
```

This writes `www/cutouts/align.json`. The viewer reads it and draws every frame at the same height, on the same ground line, around the same centre line. Set `align: false` in `CONFIG` to switch it off. The viewer also shrinks each frame once after loading (`maxFrameWidth`, default 1200) to save memory.

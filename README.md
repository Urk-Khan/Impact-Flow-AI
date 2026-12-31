# ImpactFlow AI — Championship MVP

Organisation content agent for the Dubai Chamber Create AI Agents Championship. Built by the Innoventix Hub team.

The hosted app is a password-protected workspace: a sample library that simulates Google Drive, one-time clip analysis, a tool-calling agent, a weekly calendar, reels, static posts, human approval, and in-app scheduling. The original single-video reel studio remains at `/studio`.

**Sample library - simulates Google Drive.** Google Drive and social publishing are not connected. Scheduled items are marked in the app only.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd remotion && npm ci && cd ..
cp .env.example .env
```

Set `APP_PASSWORD` before sharing the app. For a keyless walkthrough, keep `AI_PROVIDER=mock`. For live analysis and agent runs, set `AI_PROVIDER=gemini` and `GEMINI_API_KEY`.

```bash
uvicorn backend.api.app:app --host 0.0.0.0 --port 8000
```

Open `http://127.0.0.1:8000`. If `APP_PASSWORD` is set, sign in at `/login`.

On first start the server creates `DATA_DIR` (default `./data`), builds the Drive-like folders, generates a tiny placeholder library if `Raw Data` is empty, imports files by hash, and pre-analyses clips once.

## Environment variables

| Key | Purpose | Default |
| :--- | :--- | :--- |
| `APP_PASSWORD` | Password for every page, API, and media file | empty (auth off; do not host like this) |
| `SESSION_SECRET` | Cookie signing secret | falls back to `APP_PASSWORD` |
| `AI_PROVIDER` | `mock`, `gemini`, or `openai` | `mock` if no key is set |
| `GEMINI_API_KEY` | Gemini key for analysis, agent, calendar, TTS | empty |
| `OPENAI_API_KEY` | Optional later swap; frames + transcript, no native video | empty |
| `CARTESIA_API_KEY` | Voice cloning only, and only with consent | empty |
| `GEMINI_MODEL` | Gemini model | `gemini-3.5-flash-lite` |
| `AI_SPEND_CAP_USD` | Hard estimated spend cap | `10` |
| `AGENT_MAX_STEPS` | Max tool-calling steps per run | `16` |
| `DATA_DIR` | SQLite, library, outputs | `./data` |
| `GENERATE_SAMPLE_LIBRARY` | Generate placeholder clips if the library is empty | `1` |
| `SKIP_REMOTION` | Use the FFmpeg reel fallback (tests / emergency) | `0` |
| `RENDER_WORKERS` | Concurrent heavy jobs | `1` |
| `WHISPER_MODEL` | faster-whisper size for live talking-head analysis | `tiny` |

Never commit `.env`, API keys, or the jury password.

## Test credentials setup

1. Choose a strong password.
2. Set `APP_PASSWORD` (and `SESSION_SECRET`) in Coolify or `.env`.
3. Give judges the URL and that password through the official championship submission.
4. Do not put the password in this repository.

## Add Google Drive footage

The championship build does not connect to Google Drive. Copy the shared folder onto the server volume so it matches this layout:

```
$DATA_DIR/library/
  Raw Data/
    Launch Briefing 2026-12-15/
      clip.mp4
    Workshop Day 2026-12-18/
      clip.mp4
  Assets/
    logo.png
  Export/
```

Event subfolders should be named `Event Name YYYY-MM-DD`. Then call **Import** by restarting the app, or `POST /api/org/library/import`. New files are hashed; the same file is not analysed twice. Judges can also upload one clip of 30 seconds or less for live analysis.

To replace the generated placeholders, delete the placeholder files, copy the real clips into the event folders, restart, and let pre-analysis run once.

## Coolify deploy (CPU VPS)

Do not deploy from this repository automatically. When you are ready:

1. Create a Coolify application from this repo, Dockerfile build.
2. Set the domain, for example `impactflow.innoventixhub.tech`, and force HTTPS.
3. Add a persistent volume mounted at `/data` and set `DATA_DIR=/data`.
4. Set `APP_PASSWORD`, `SESSION_SECRET`, `AI_PROVIDER=gemini`, `GEMINI_API_KEY`, `AI_SPEND_CAP_USD=10`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `RENDER_WORKERS=1`, `COOKIE_SECURE=1`.
5. Limit the container to about 1–2 CPU cores and 2 GB RAM, then adjust after a test render.
6. Keep one replica so only one render runs at a time.
7. Confirm `/api/health` is reachable for Coolify, then sign in and run the demo flow in mock or Gemini mode.

## Demo flow

1. Open the sample library and one stored clip summary.
2. Run the goal. Watch live agent steps.
3. Review the weekly calendar.
4. Create a static post and a short reel (the agent does this after the calendar is saved).
5. Reject one draft with a comment, then approve the replacement.
6. Mark approved items Scheduled. The label is **Scheduled in app — not published to social media**.

Reset restores the demo working state and keeps stored analysis.

## Mock / offline AI

`AI_PROVIDER=mock` runs the same tools, calendar rules, approval, and scheduling without an API key. The UI labels this mode. Paid Gemini or OpenAI calls are not silently replaced with mock output when a cap or rate limit is hit.

## Voiceover (stretch)

A TTS interface is present: Gemini TTS first, Kokoro if Gemini fails and Kokoro is installed, Cartesia cloning only with an explicit consent checkbox. Cloning is not required for the championship demo.

---

# Reel studio (existing engine)

The original studio is still available at `/studio`.

# 🎬 Impact Flow AI — Dynamic Captions & Viral Reels Studio

<div align="center">

> **Transform long videos and podcasts into high-retention, viral short-form clips (9:16 Reels, Shorts, TikTok) with automated viral moment discovery, AI face-tracking reframing, and 24+ dynamic kinetic caption styles.**

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Remotion 4.0](https://img.shields.io/badge/Remotion-4.0.536-0B84F3?style=for-the-badge&logo=react&logoColor=white)](https://www.remotion.dev/)
[![OpenCV](https://img.shields.io/badge/OpenCV-YuNet%20Face%20AI-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)](https://opencv.org/)
[![License: Proprietary](https://img.shields.io/badge/License-Proprietary-red.svg?style=for-the-badge)](LICENSE)

[Features](#-key-features) • [Architecture](#-architecture) • [Quickstart](#-quickstart-guide) • [Web Studio](#-creator-web-studio) • [Styles Library](#-24-signature-caption-styles) • [CLI Usage](#-command-line-interface-cli) • [API](#-rest-api-reference)

<br/>

<img src="docs/dashboard_main.png" alt="Impact Flow AI Studio Dashboard" width="100%" style="border-radius: 12px; border: 1px solid rgba(255,255,255,0.1); box-shadow: 0 16px 40px rgba(0,0,0,0.6);" />

</div>

---

## 🌟 Overview

**Impact Flow AI** is an all-in-one studio designed for creators, editors, and podcast networks. It takes raw, unedited footage (horizontal 16:9 or vertical 9:16) and autonomously extracts the most engaging highlights, frames the active speakers using deep-learning face detection, and renders dynamic, animated captions inspired by top creators like **Ali Abdaal**, **Alex Hormozi**, and **MrBeast**.

Everything runs locally with **zero external dependencies required** (100% offline rule-based heuristic planner), with optional plug-and-play AI acceleration using **Mistral AI** (`open-mistral-7b`) or **Google Gemini** (`gemini-2.5-flash`).

---

## ✨ Key Features

### 🔍 1. AI Viral Moment Discovery (15s, 30s, 60s)
- **High-Impact Speech Detection**: Scans transcripts for breakthrough insights, counterintuitive lessons, high-stakes stories, and heated debates while filtering out mundane chatter.
- **Virality Scoring (7.0 - 10.0)**: Evaluates retention potential, opening hook strength, and cadence density.
- **Guaranteed Curated Output**: Ensures at least 10 high-value candidate clips for long podcasts, scaling up to 25 top moments without flooding the gallery.
- **Auto-Generated Social Media Posts**: Instantly produces viral hooks, descriptions, and hashtags tailored for TikTok, Instagram Reels, and YouTube Shorts.

<br/>
<img src="docs/viral_moments_scanner.png" alt="AI Discovered Viral Moments" width="100%" style="border-radius: 12px; border: 1px solid rgba(255,255,255,0.1); box-shadow: 0 16px 40px rgba(0,0,0,0.6);" />

### 🎯 2. Computer Vision Speaker Tracking & 9:16 Reframe Engine
- **YuNet Deep Learning Face Detector**: Integrated OpenCV neural network detects speaker coordinates across video frames.
- **Mathematical Viewport Centering**: Eliminates awkward edge crops with exact visible-overflow projection, keeping active speakers centered.
- **Multiple Video Layouts**:
  - **Active Speaker Solo Focus**: Dynamically cuts between speakers in a full 9:16 broadcast portrait.
  - **Podcast Split-Screen Stack**: Vertical split screen (dual-speaker or triple-speaker view).
  - **Ambient Frosted Blur (`blur_fit`)**: Sharp centered 16:9 frame layered over a dynamic, blurred 9:16 backdrop.

<br/>
<img src="docs/video_trimmer_studio.png" alt="Computer Vision Speaker Tracking & Dual-Handle Trimmer" width="100%" style="border-radius: 12px; border: 1px solid rgba(255,255,255,0.1); box-shadow: 0 16px 40px rgba(0,0,0,0.6);" />

### 🎨 3. 24+ Signature Caption Styles
- **Creator Pool**: Hormozi Bold, Beast Impact, Highlighter Marker, Karaoke Bounce, Pill Word-by-Word, Neon Glow, Cyber HUD, Typewriter Terminal, Paper Cutout, Cinematic Minimal, Comic Bubble, Fire Burn, Glitch Kinetic, Gradient Outline, Retro Vaporwave, Quote Editorial, 3D Extruded Titles, Arched Letters, and more.
- **Ali Abdaal Editorial Pacing**: Smart multi-style sentence variety rotation that refreshes aesthetics every few sentences to maximize audience retention.
- **Active-Window Pagination Shield**: Strictly caps visible words on screen to 3–5 words at a time, completely preventing giant vertical text walls.

### 🚀 4. Viral Creator Boosters
- **Retention Progress Bar**: Sleek animated progress bar at the bottom or top of the reel.
- **Customizable Top Headline Hooks**: Eye-catching hook titles with configurable fade-out timers (5s, 10s, or persistent).
- **Kinetic Micro-Zooms**: Subtle, punchy camera zooms timed with speech emphasis.
- **Viral Sound Effects & Lo-Fi Audio Layer**: Built-in sound effects (whoosh, pop, ding) and background music tracks with automatic audio ducking.
- **3D Animated Stickers**: High-definition volumetric lighting assets (Microsoft Fluent 3D stickers: fire, rockets, lightbulbs, diamonds, etc.).
- **Automatic Multi-Speaker Diarization**: Distinct highlight colors for host and guest speakers.
- **Brand Watermark Overlay**: Customizable creator handle or brand logo overlay.

### 🎵 5. Robust Ingestion & DASH Audio Multiplexer
- **Silent / DASH Video Auto-Detection**: Detects YouTube DASH video streams that lack audio and prompts for an audio file.
- **Stream Multiplexing**: Merges video and audio in under 2 seconds without re-encoding video via FFmpeg stream mapping.

---

## 🏗️ Architecture

```mermaid
flowchart TD
    A[Source Video File\nMP4 / MOV / DASH] --> B[FFprobe Stream Container Probe]
    B -->|Audio Check| C{Has Audio?}
    C -->|No| D[FFmpeg Stream Multiplexer\nPost /api/merge-audio]
    C -->|Yes| E[faster-whisper Transcription\nWord-Level Timestamps]
    D --> E
    E --> F[Natural Cadence Chunker\nPunctuation & Pause Splits]
    F --> G[Viral Moment Discovery Engine\n15s / 30s / 60s Discussion Finder]
    G --> H[OpenCV YuNet Face Detector\nSpeaker Coordinate Tracking]
    H --> I[Caption Planner & Layout Engine\nSafe-Zone Anti-Collision Guard]
    I --> J[timeline.json\nPydantic v2 Contract]
    J --> K[Remotion React Engine\nReact 18 + Google Fonts + Spring Physics]
    K --> L[Rendered High-Def MP4\n1080x1920 @ 30fps Vertical Reel]

    subgraph "FastAPI Server (:8000)"
        M[Web Studio Frontend SPA\nGlassmorphic UI]
        N[REST API Endpoints\n/api/jobs, /api/clips/discover]
        O[ThreadPool Job Queue\nReal-time Progress Tracker]
        M <--> N
        N --> O
        O --> J
    end
```

---

## 🚀 Quickstart Guide

### 1. Prerequisites
- **Python**: 3.10+ (Python 3.11 recommended)
- **Node.js**: 20.x+ & npm
- **FFmpeg & FFprobe**: Installed and available in system `PATH`
- **Git**: Installed

### 2. Installation

```bash
# Clone the repository
git clone https://github.com/Urk-Khan/Impact-Flow-AI.git
cd Impact-Flow-AI

# Create and activate Python virtual environment
# Windows (PowerShell):
python -m venv .venv
.venv\Scripts\Activate.ps1

# macOS / Linux:
python3 -m venv .venv
source .venv/bin/activate

# Install Python backend dependencies
pip install -r requirements.txt

# Install Remotion React dependencies
cd remotion
npm ci
cd ..
```

### 3. Environment Configuration (Optional for LLM)

```bash
cp .env.example .env
```

| Key | Description | Default |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `none` (offline heuristics), `mistral`, or `gemini` | `none` |
| `MISTRAL_API_KEY` | Mistral AI API key (for Mistral 7B viral discovery) | Optional |
| `GEMINI_API_KEY` | Google Gemini API key (for Gemini Flash planning) | Optional |
| `WHISPER_MODEL` | Faster-Whisper model size (`tiny`, `base`, `small`, `medium`) | `small` |

---

## 🌐 Creator Web Studio

Start the web studio with a single command:

```bash
uvicorn backend.api.app:app --host 127.0.0.1 --port 8000 --reload
```

Visit **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser.

### Studio Capabilities:
1. **Interactive Dual-Studio**: Switch between **Full Video Studio** (caption an entire talk) and **AI Viral Reels Studio** (extract bite-sized reels).
2. **Instant Previews**: Scrub and preview source videos directly in the embedded 9:16 Studio Monitor.
3. **Clip Customizer & Tweaker**: Fine-tune individual headlines, styles, font sizes, background audio, and boost options per reel before rendering.
4. **1-Click Batch Export**: Download all selected viral reels together in a structured `.zip` archive.
5. **Social Post Generator**: Click **"Copy Post"** to copy pre-formatted captions and hashtags ready for publishing.

<br/>

<img src="docs/reel_customizer_tweaker.png" alt="Selected Reel Customizer & Headmarker Tweaker" width="100%" style="border-radius: 12px; border: 1px solid rgba(255,255,255,0.1); box-shadow: 0 16px 40px rgba(0,0,0,0.6);" />

---

## 💻 Command-Line Interface (CLI)

Render videos directly from your terminal:

```bash
# Basic render (default Hormozi bold style)
python -m backend.cli samples/synthetic.mp4 -o out/final.mp4

# Fast draft preview (half resolution, 0s to 10s)
python -m backend.cli samples/synthetic.mp4 -o out/draft.mp4 --draft --start 0 --end 10

# Minimal pill word-by-word style
python -m backend.cli samples/synthetic.mp4 -o out/pill.mp4 --preset minimal_pill

# Specify custom spoken language
python -m backend.cli video.mp4 -o out/spanish.mp4 --language es
```

### CLI Options:

| Flag | Type | Description |
| :--- | :--- | :--- |
| `input` | `str` | Input video file path *(required)* |
| `-o`, `--output` | `str` | Output file destination (default: `out/final.mp4`) |
| `--preset` | `str` | Style preset (`bold_creator`, `calm_serif`, `minimal_pill`) |
| `--llm` | `str` | LLM planner provider (`none`, `mistral`, `gemini`) |
| `--draft` | `flag` | Fast preview at 540x960 resolution |
| `--start` / `--end` | `float` | Clip trim start and end times in seconds |
| `--concurrency` | `int` | Remotion parallel rendering worker count |

---

## 🎨 24 Signature Caption Styles

| Style ID | Font Family | Default Zone | Visual Aesthetic |
| :--- | :--- | :--- | :--- |
| `hormozi_bold` | Montserrat 900 | Lower | Bold uppercase words with vivid yellow/green punch highlights |
| `beast_impact` | Komika Axis | Center / Lower | Heavy comic drop-shadow action style |
| `pill_word` | Montserrat 800 | Lower | Clean high-contrast pill backdrop tracking spoken words |
| `highlighter_marker` | Caveat / Inter | Lower | Realistic animated marker stroke sweeping across key terms |
| `karaoke_bounce` | Montserrat 900 | Lower | Dynamic scaling bounce as each syllable is voiced |
| `title3d` | Montserrat 900 | Center | Volumetric extruded gradient title with glossy drop shadow |
| `cyber_hud` | Orbitron | Upper / Center | Sci-fi HUD brackets with neon digital telemetry |
| `neon_glow` | Montserrat 800 | Center | Vibrant neon cyan/magenta halo glow effect |
| `typewriter_terminal` | Fira Code | Lower | Retro green CRT monospace text with blinking cursor |
| `paper_cutout` | Impact | Center | Tactile jagged sticker cutout with subtle paper tilt |
| `cinematic_minimal` | Inter 500 | Lower | Elegant, understated white typography with subtle drop shadow |
| `comic_bubble` | Bangers | Upper | Pop-art speech balloon with halftone comic accents |
| `fire_burn` | Montserrat 900 | Center | Flaming gradient flare with ember particle animations |
| `glitch_kinetic` | Montserrat 900 | Center | Chromatic RGB split displacement with kinetic punch |
| `retro_vaporwave` | Outrun / Inter | Center | 80s synthwave neon magenta/cyan gradient aesthetic |
| `quote_editorial` | Playfair Display | Upper / Center | High-fashion editorial quote with elegant quotation marks |
| `numbered_point` | Montserrat 800 | Upper | Numbered badge step counter for multi-point tutorials |
| `handwritten` | Caveat 700 | Upper | Spontaneous human note with animated hand-drawn SVG arrow |
| `arc_letters` | Montserrat 900 | Center | Kinetic curved arc typography bending along an elastic path |

---

## 📡 REST API Reference

The backend exposes a fully typed OpenAPI / Swagger interface at `http://127.0.0.1:8000/docs`:

- `POST /api/probe`: Fast FFprobe metadata extraction (duration, resolution, audio streams).
- `POST /api/merge-audio`: Multiplexes an audio track into a silent video stream in <2 seconds.
- `POST /api/clips/discover`: Automatically extracts viral moments (15s, 30s, 60s) with virality scores.
- `POST /api/jobs`: Submits a video rendering job with custom styles, layouts, and boosters.
- `GET /api/jobs/{id}`: Polls live render progress and status.
- `POST /api/jobs/{id}/render-clip`: Renders an extracted viral clip into an independent MP4 reel.
- `POST /api/jobs/{id}/batch-render-clips`: Batch renders multiple selected reels in parallel.
- `GET /api/jobs/{id}/download-all-clips`: Bundles all completed reel MP4s into a single downloadable `.zip`.

---

## 🧪 Testing & Validation

The codebase includes an extensive automated test suite covering transcript chunking, layout safe zones, facial tracking, Remotion baseline rendering, and API contracts:

```bash
# Run the complete test suite
pytest -v
```

```
============================= 110 passed, 2 skipped in 11.96s =============================
```

---

## 📁 Project Structure

```
Impact-Flow-AI/
├── backend/
│   ├── api/             # FastAPI application, route handlers, and runner queue
│   ├── pipeline/        # Probe, Transcribe, Chunk, Viral Clips, YuNet Reframe, Layout, Render
│   ├── schemas/         # Pydantic v2 timeline data schemas & validation contracts
│   └── tests/           # 110+ automated pytest unit and integration tests
├── remotion/
│   ├── src/
│   │   ├── CaptionedVideo/  # Main composition & safe-zone viewport container
│   │   ├── styles/          # 24+ modular React caption style components
│   │   ├── decorations/     # SVG draw-on doodles & 3D stickers
│   │   └── anim/            # Deterministic Remotion spring physics helpers
│   └── public/              # Bundled fonts, stickers, and static assets
├── frontend/            # Glassmorphic single-page creator studio (HTML5/CSS3/ES6)
├── docs/                # Architecture specifications, build plans, and decision logs
├── Dockerfile           # Multi-stage production container
├── requirements.txt     # Python backend dependencies
└── pytest.ini           # Pytest configuration
```

---

## 📄 License

**Proprietary — All Rights Reserved. Copyright (c) 2026 Impact Flow AI.**  
See [LICENSE](LICENSE) for full terms. Third-party attributions are listed in [THIRD_PARTY.md](THIRD_PARTY.md).

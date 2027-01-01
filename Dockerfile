# syntax=docker/dockerfile:1
FROM python:3.11-slim

# Install system dependencies: FFmpeg, curl, git, build-essential,
# plus Chrome Headless Shell libraries required by Remotion.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    wget \
    git \
    build-essential \
    fonts-dejavu-core \
    fonts-liberation \
    espeak-ng \
    libnss3 \
    libnspr4 \
    libdbus-1-3 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libgbm1 \
    libasound2 \
    libxrandr2 \
    libxkbcommon0 \
    libxfixes3 \
    libxcomposite1 \
    libxdamage1 \
    libx11-6 \
    libxext6 \
    libdrm2 \
    libpango-1.0-0 \
    libcairo2 \
    libcups2 \
    libexpat1 \
    && rm -rf /var/lib/apt/lists/*

# Install Node.js 20.x for Remotion
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Remotion dependencies and the pinned Chrome Headless Shell
COPY remotion/package.json remotion/package-lock.json ./remotion/
RUN cd remotion && npm ci && npx remotion browser ensure

# Copy application source code
COPY . .

# Expose FastAPI port
EXPOSE 8000

# Persistent SQLite and media live on a volume mounted at /data
ENV DATA_DIR=/data
ENV WHISPER_MODEL=tiny
ENV WHISPER_DEVICE=cpu
ENV WHISPER_COMPUTE=int8
ENV RENDER_CONCURRENCY=1
ENV RENDER_WORKERS=1
ENV AI_PROVIDER=gemini
ENV GEMINI_MODEL=gemini-3.5-flash-lite
ENV AI_SPEND_CAP_USD=10
RUN mkdir -p /data

# Default entrypoint starts the password-protected ImpactFlow AI app
CMD ["uvicorn", "backend.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

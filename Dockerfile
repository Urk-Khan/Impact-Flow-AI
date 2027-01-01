# syntax=docker/dockerfile:1
FROM python:3.11-slim

# Install system dependencies: FFmpeg, curl, git, build-essential
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    curl \
    wget \
    git \
    build-essential \
    fonts-dejavu-core \
    espeak-ng \
    && rm -rf /var/lib/apt/lists/*

# Install Node.js 20.x for Remotion
RUN curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Remotion dependencies
COPY remotion/package.json remotion/package-lock.json ./remotion/
RUN cd remotion && npm ci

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

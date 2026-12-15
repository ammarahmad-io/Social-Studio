FROM python:3.11-slim

# Stream Python logs immediately to Render/Docker logs
ENV PYTHONUNBUFFERED=1

# Install FFmpeg (includes ffprobe) for media preflight & audio extraction
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (cached by Docker unless requirements.txt changes)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source code
COPY app ./app

# Render injects $PORT (defaults to 8000 locally)
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

FROM python:3.12-slim
# ffmpeg provides ffprobe for container/codec inspection (OpenCV is the fallback).
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 sportiq
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
ENV SPORTIQ_DATA_DIR=/data
RUN mkdir -p /data && chown sportiq /data
USER sportiq
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

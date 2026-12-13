FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    WAITRESS_THREADS=2 \
    AUTO_START_WORKER=True

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
# Use headless OpenCV inside Linux container to reduce image size and RAM usage
RUN sed 's/opencv-python==/opencv-python-headless==/' requirements.txt > /tmp/requirements-docker.txt && \
    pip install --no-cache-dir -r /tmp/requirements-docker.txt

COPY . .

RUN mkdir -p models_weights media/uploads media/processed && \
    curl -fL -o models_weights/yolox_tiny.onnx https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx && \
    curl -fL -o models_weights/yolox_nano.onnx https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx && \
    DJANGO_DEBUG=True python manage.py collectstatic --noinput

CMD ["sh", "-c", "python manage.py migrate --noinput && python serve_prod.py"]

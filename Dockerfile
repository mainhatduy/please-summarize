FROM python:3.11-slim

# Ngăn Python tạo *.pyc và đệm stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Khóa số luồng tính toán để tránh tranh chấp CPU trên VPS 1 vCPU
ENV OMP_NUM_THREADS=1
ENV OPENBLAS_NUM_THREADS=1
ENV MKL_NUM_THREADS=1

WORKDIR /bot

COPY requirements.txt .

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# Chạy bot
CMD ["python", "-m", "app.main"]
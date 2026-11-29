FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# เก็บข้อมูลแชท/รูป/คีย์ไว้ใน volume ที่ mount ที่ /data
ENV DATA_DIR=/data HTTPS=1 PYTHONUNBUFFERED=1
CMD gunicorn -w 1 --threads 16 --timeout 60 -b 0.0.0.0:${PORT:-8000} app:app

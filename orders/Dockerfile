# B bosqichi, 2-variant: optimallashtirilgan Dockerfile
FROM python:3.12-slim

ARG APP_VERSION=1.0.0
ENV APP_VERSION=${APP_VERSION} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 1) Avval faqat kutubxonalar ro'yxati — bu qatlam kod o'zgarganda keshdan olinadi
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Keyin ilova kodi
COPY main.py .

# 3) root bo'lmagan foydalanuvchi
RUN useradd --create-home --uid 10001 appuser
USER 10001

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

# Используем официальный образ Python 3.11 (поддерживает discord.py 2.4.0+)
FROM python:3.11-slim

WORKDIR /app

# Устанавливаем системные зависимости для компиляции (если понадобятся)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libffi-dev \
    && rm -rf /var/lib/apt/lists/*

# Копируем requirements.txt и устанавливаем Python-зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Копируем код бота
COPY main.py .env.example ./

# .env не копируем — он содержит секреты. Создайте .env из .env.example
# и примонтируйте его или скопируйте в контейнер при запуске.

# Запускаем бота
CMD ["python", "main.py"]
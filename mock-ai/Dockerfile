FROM python:3.12-slim

WORKDIR /app

# Zaleznosci najpierw (lepsze cache warstwy)
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Kod serwera + nagrane odpowiedzi AI
COPY serwer.py /app/serwer.py
COPY nagrania /app/nagrania

EXPOSE 8000

# Uvicorn w jednym procesie, bez autoreload (produkcyjnie w demo)
CMD ["uvicorn", "serwer:app", "--host", "0.0.0.0", "--port", "8000"]

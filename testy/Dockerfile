# Testy E2E demo "Zbieracz ofert budowlanych"
# Uruchomienie: docker compose --profile testy run --rm testy
FROM python:3.12-slim

# Narzedzia pomocnicze (curl do diagnostyki, netcat do czekania na porty)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
        netcat-openbsd \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Zaleznosci Pythona
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Konfiguracja pytest + testy
COPY conftest.py /app/conftest.py
COPY test_e2e.py /app/test_e2e.py

# Uruchomienie testow
# --tb=short -> krotki stack trace (czytelniejszy log)
# -v         -> pelne nazwy testow
# -p no:cacheprovider -> brak .pytest_cache w zamontowanym wolumenie
CMD ["pytest", "-v", "--tb=short", "-p", "no:cacheprovider", "/app/"]

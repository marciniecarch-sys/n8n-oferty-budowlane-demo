FROM python:3.12-slim

WORKDIR /app

# procps da nam ps/healthcheck, tini zapewnia poprawna obsluge sygnalow
RUN apt-get update \
    && apt-get install -y --no-install-recommends procps tini \
    && rm -rf /var/lib/apt/lists/*

# Zaleznosci najpierw (lepsze cache warstwy)
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Kod symulatora + scenariusze
COPY symulator.py /app/symulator.py
COPY stan.py /app/stan.py
COPY scenariusze.yml /app/scenariusze.yml

# Katalogi: stan (mozna podpiac wolumen) + miejsce na dane ofert (bind z hosta)
RUN mkdir -p /app/stan /dane/oferty

# Oferty montowane z hosta przez docker compose (readonly bind)
VOLUME ["/dane/oferty"]

ENV SCENARIUSZE=/app/scenariusze.yml \
    OFERTA_DIR=/dane/oferty \
    STAN_DIR=/app/stan \
    STAN_PATH=/app/stan/stan.json \
    SYMULATOR_POLL_SEKUNDY=2 \
    PYTHONUNBUFFERED=1

# Healthcheck: proces python zyje
HEALTHCHECK --interval=15s --timeout=5s --retries=4 \
    CMD pgrep -f "python.*symulator.py" >/dev/null || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-u", "symulator.py"]

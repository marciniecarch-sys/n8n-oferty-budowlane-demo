#!/bin/sh
# start.sh — entrypoint kontenera n8n demo "Zbieracz ofert budowlanych".
# POSIX sh (n8nio/n8n:3.4.4 to hardened Alpine, bez bash — nie da sie go doinstalowac).
# Pierwszy start: importuje credentials + workflow, aktywuje workflow.
# Kolejne starty: wykrywa znacznik i od razu uruchamia n8n w foreground.
#
# Skrypt MUSI miec LF (wymuszone w .gitattributes).

set -e

ZNACZNIK=/home/node/.n8n/.bootstrapped
N8N_URL=http://localhost:5678

# Spacja-separowana lista ID workflow (POSIX sh nie ma arrays).
WORKFLOW_IDS="00-bledy 01-wysylka 02-odbior-ofert 03-przypomnienia-raport 04-api-strony 05-sprawdzenie-czlowieka 06-sterowanie-demo"

czekaj_na_healthz() {
    # Czeka max 60 s na odpowiedz /healthz. Pierwszy start uruchamia migracje
    # bazy i tworzenie wlasciciela z env.
    i=1
    while [ "$i" -le 60 ]; do
        if wget -q -O - "$N8N_URL/healthz" 2>/dev/null | grep -q '"status":"ok"'; then
            echo "[start.sh] n8n healthz: ok (po ${i} s)"
            return 0
        fi
        sleep 1
        i=$((i + 1))
    done
    echo "[start.sh] BLAD: n8n nie wstalo w 60 s"
    return 1
}

if [ ! -f "$ZNACZNIK" ]; then
    echo "[start.sh] Pierwszy start - bootstrap n8n..."

    /docker-entrypoint.sh start &
    N8N_PID=$!

    if ! czekaj_na_healthz; then
        kill -TERM "$N8N_PID" 2>/dev/null || true
        exit 1
    fi

    # 3 s zapasu - healthz odpowiada przed zakonczeniem tworzenia wlasciciela.
    sleep 3

    echo "[start.sh] Import credentials..."
    n8n import:credentials --separate --input=/demo/credentials/ || echo "[start.sh] UWAGA: import credentials nie powiodl sie"

    echo "[start.sh] Import workflow..."
    n8n import:workflow --separate --input=/demo/workflows/ || echo "[start.sh] UWAGA: import workflow nie powiodl sie"

    echo "[start.sh] Aktywacja workflow..."
    for wf_id in $WORKFLOW_IDS; do
        echo "[start.sh]   publish:workflow --id=$wf_id"
        n8n publish:workflow --id="$wf_id" || echo "[start.sh]   UWAGA: publish $wf_id nie powiodl sie"
    done

    # Zatrzymaj n8n lagodnie - triggery sa re-uruchamiane dopiero po restarcie.
    echo "[start.sh] Lagodne zatrzymanie n8n przed exec..."
    kill -TERM "$N8N_PID"
    wait "$N8N_PID" 2>/dev/null || true

    # Znacznik w wolumenie - przetrwa restart kontenera.
    mkdir -p /home/node/.n8n
    touch "$ZNACZNIK"
    echo "[start.sh] Bootstrap zakonczony."
else
    echo "[start.sh] Znacznik $ZNACZNIK istnieje - pomijam bootstrap."
fi

echo "[start.sh] Uruchamiam n8n w foreground..."
exec /docker-entrypoint.sh start

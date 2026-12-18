# Dockerfile n8n demo "Zbieracz ofert budowlanych".
# Rozszerza oficjalny obraz o bash + skrypt startowy, który raz importuje
# credentials i workflow do bazy i aktywuje je.
#
# Wersja przypięta — polecenia import/publish mogą zostać wycofane w
# przyszłości, bez tej wersji demo przestanie działać.
FROM n8nio/n8n:3.4.4

# bash potrzebny dla start.sh (alpine bazowo ma tylko sh/busybox),
# wget do sprawdzania /healthz.
USER root
RUN apk add --no-cache bash wget

# Entrypoint bootstrapu + dane demo (importowane raz, przy pierwszym starcie).
COPY --chmod=0755 start.sh /start.sh
COPY --chown=node:node credentials/ /demo/credentials/
COPY --chown=node:node workflows/ /demo/workflows/

# n8n działa jako użytkownik `node` z obrazu bazowego.
USER node

ENTRYPOINT ["/bin/bash", "/start.sh"]

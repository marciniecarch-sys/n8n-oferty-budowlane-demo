# Strona demo + proxy do n8n
FROM nginx:1.27-alpine

# Konfiguracja proxy
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Pliki statyczne (HTML/CSS/JS). Bez zależności zewnętrznych — działa offline.
COPY index.html styles.css app.js /usr/share/nginx/html/

EXPOSE 8090

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8090/ >/dev/null || exit 1

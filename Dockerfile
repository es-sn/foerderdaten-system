FROM python:3.14-slim

WORKDIR /app

# psycopg2-binary ist self-contained, braucht keine libpq-dev
# gcc wird für einige Python-Pakete beim Build benötigt
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Requirements zuerst kopieren — Docker cached diese Schicht
# Nur bei Änderung an requirements.txt wird neu installiert
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Kein COPY des Projektcodes — kommt per Volume-Mount zur Laufzeit
# Dadurch sind Code-Änderungen in PyCharm sofort im Container sichtbar

CMD ["uvicorn", "api.worker:app", "--host", "0.0.0.0", "--port", "8001", "--log-level", "info"]
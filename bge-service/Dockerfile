# BGE-M3 Embedding-Service (dense + sparse).
# Eigenständiges Image — FlagEmbedding/torch landen NUR hier, nicht im
# schlanken Backend-/Worker-Image.
FROM python:3.11-slim

WORKDIR /app

# torch zuerst und explizit als CPU-Wheel installieren — sonst zieht pip die
# große CUDA-Variante (~2,5 GB). Gilt auch auf dem GPU-Server: bge-m3 bleibt
# bewusst auf der CPU. Version fest, passend zu FlagEmbedding/transformers.
RUN pip install --no-cache-dir torch==2.12.1 --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

# HF_HOME zeigt auf das gemountete Volume → Modell wird nur einmal geladen
# und überlebt Container-Neustarts.
ENV HF_HOME=/models

EXPOSE 8002

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8002"]
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer fontconfig fonts-liberation2 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir fastapi==0.115.12 uvicorn==0.34.2 python-multipart==0.0.20 PyMuPDF==1.25.5 defusedxml==0.7.1 lxml==6.1.3
WORKDIR /srv
COPY deploy/renderer.py ./
RUN useradd --uid 10001 --create-home renderer
USER 10001:10001
CMD ["uvicorn", "renderer:app", "--host", "0.0.0.0", "--port", "8082", "--no-access-log"]

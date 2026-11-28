FROM python:3.11-slim
RUN pip install --no-cache-dir torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu && \
    pip install --no-cache-dir transformers==4.51.3 fastapi==0.115.12 uvicorn==0.34.2 huggingface-hub==0.30.2
WORKDIR /srv
RUN pip install --no-cache-dir accelerate==1.6.0 lm-format-enforcer==0.11.3
COPY deploy/local_model.py deploy/download_model.py ./
COPY deploy/local-output-schema.json ./
RUN useradd --uid 10001 --create-home model
USER 10001:10001
CMD ["uvicorn", "local_model:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]

# API/agente y bot de Telegram (misma imagen). Las tools del PC no corren aquí.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 XDG_STATE_HOME=/state
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 1000 --create-home ulu \
    && mkdir /state && chown ulu /state
COPY . .
USER ulu
CMD ["python", "main.py"]

FROM python:3.13-slim
WORKDIR /srv
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock && useradd --uid 10001 --no-create-home app && install -d -o app -g app /data
COPY vendor/fuck_data_brokers ./fuck_data_brokers
COPY app ./app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER app
CMD ["python", "-m", "app.main"]

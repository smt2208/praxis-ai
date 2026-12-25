FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt
RUN useradd -m praxis
COPY app app
USER praxis
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

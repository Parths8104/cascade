FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY pyproject.toml README.md .
COPY src/ ./src/
RUN pip install -e .

COPY examples/ ./examples/

RUN useradd --create-home --shell /bin/bash cascade \
    && chown -R cascade:cascade /app
USER cascade

ENTRYPOINT ["cascade"]
CMD ["--help"]

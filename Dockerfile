FROM docker.io/library/python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY web/public/sample.log ./web/public/sample.log
RUN pip install --no-cache-dir .

RUN useradd --system app
USER app
ENTRYPOINT ["incident-investigator"]

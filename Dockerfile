FROM docker.io/library/python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY web/public/sample.log ./web/public/sample.log
RUN pip install --no-cache-dir .

RUN useradd --system app
USER app
ENTRYPOINT ["incident-investigator"]
# For hosts such as Render that start the image without a command. Compose always gives one.
CMD ["api", "--host", "0.0.0.0", "--port", "10000"]

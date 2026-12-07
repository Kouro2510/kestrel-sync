FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TIKTOKEN_CACHE_DIR=/app/.tiktoken \
    OUT_DIR=/app/out

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"

COPY kbsync ./kbsync
COPY main.py ask.py ./

RUN useradd --create-home app && mkdir -p /app/out && chown -R app /app/out /app/.tiktoken
USER app

# `docker run IMAGE` and `docker run IMAGE main.py` both run one sync and exit.
ENTRYPOINT ["python"]
CMD ["main.py"]

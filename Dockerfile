FROM python:3.12-slim AS wheels
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip wheel --wheel-dir=/wheels -r requirements.txt

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN --mount=type=bind,from=wheels,source=/wheels,target=/wheels pip install --no-cache-dir --no-index /wheels/*.whl
ENV PYTHONDONTWRITEBYTECODE=1

FROM runtime AS test
COPY requirements-test.txt .
RUN pip install --no-cache-dir -r requirements-test.txt
COPY . .
CMD ["sh", "-ec", "black --check . && pylint *.py tests && pysayme check --behaviour && python -m pytest -n auto --dist=worksteal --cov=. --cov-fail-under=86"]

FROM runtime AS app
COPY *.py .
ADD --chmod=644 --checksum=sha256:f0b5dfd798483896c428ffd211fab3726bb1830bba6fc940da6fa4eb2d0715df https://github.com/anarkiwi/fpu060/releases/download/v0.1.0/softieee.library .
ADD --chmod=644 --checksum=sha256:921cd11198b38daa92789d8a7b752bd4fb1ba4ec1e33c24001d78ce5602e54a9 https://github.com/anarkiwi/fpu060/releases/download/v0.1.0/FastFPU .
ADD --chmod=644 --checksum=sha256:e9451fc070174605f7ba2c5baf44f5cf94e85d458f5e140c4c77426fe0f3ac9d https://github.com/anarkiwi/fpu060/releases/download/v0.1.0/FastFPU-rounding .
ENTRYPOINT ["python", "amirebound.py"]

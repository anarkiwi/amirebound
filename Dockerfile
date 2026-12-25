ARG FPU060=amirebound-fpu060:local
FROM ${FPU060} AS fpu060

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
COPY --from=fpu060 /softieee.library /FastFPU /FastFPU-rounding ./
ENTRYPOINT ["python", "amirebound.py"]

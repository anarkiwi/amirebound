FROM python:3.12-slim AS wheels
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip wheel --wheel-dir=/wheels -r requirements.txt

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN --mount=type=bind,from=wheels,source=/wheels,target=/wheels pip install --no-cache-dir --no-index /wheels/*.whl
ENV PYTHONDONTWRITEBYTECODE=1

FROM runtime AS imager
ADD --checksum=sha256:7ac5ecfcd6680455f6162ac2e414796ac58571baa805c94251eaf0c4ecc9b737 https://github.com/henrikstengaard/hst-imager/releases/download/2.1.747/hst-imager_v2.1.747-75a8710_console_linux_x64.zip /hst.zip
RUN python -m zipfile -e /hst.zip /hst && chmod 755 /hst/hst.imager

FROM runtime AS test
COPY requirements-test.txt .
RUN pip install --no-cache-dir -r requirements-test.txt
COPY . .
CMD ["sh", "-ec", "black --check . && pylint *.py tests && pysayme check --behaviour && python -m pytest -n auto --dist=worksteal -p no:pysayme --cov=. --cov-fail-under=86"]

FROM runtime AS app
COPY *.py platforms.toml .
COPY scripts scripts
COPY --from=imager /hst/hst.imager /usr/local/bin/
ENV HOME=/tmp DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 DOTNET_BUNDLE_EXTRACT_BASE_DIR=/tmp/dotnet
ADD --chmod=644 --checksum=sha256:f0b5dfd798483896c428ffd211fab3726bb1830bba6fc940da6fa4eb2d0715df https://github.com/anarkiwi/fpu060/releases/download/v0.1.0/softieee.library .
ADD --chmod=644 --checksum=sha256:921cd11198b38daa92789d8a7b752bd4fb1ba4ec1e33c24001d78ce5602e54a9 https://github.com/anarkiwi/fpu060/releases/download/v0.1.0/FastFPU .
ADD --chmod=644 --checksum=sha256:e9451fc070174605f7ba2c5baf44f5cf94e85d458f5e140c4c77426fe0f3ac9d https://github.com/anarkiwi/fpu060/releases/download/v0.1.0/FastFPU-rounding .
ENTRYPOINT ["python", "amirebound.py"]

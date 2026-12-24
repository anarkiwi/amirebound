FROM debian:trixie-slim AS emulator
RUN apt-get update && apt-get install -y --no-install-recommends \
    fs-uae libgl1-mesa-dri xvfb xauth ffmpeg \
    && rm -rf /var/lib/apt/lists/*
FROM emulator
ENV HOME=/tmp ALSOFT_DRIVERS=null SDL_AUDIODRIVER=dummy LIBGL_ALWAYS_SOFTWARE=1
COPY capture.sh /usr/local/bin/
ENTRYPOINT ["xvfb-run","-s","-screen 0 800x600x24","/usr/local/bin/capture.sh"]

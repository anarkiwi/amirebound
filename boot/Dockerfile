FROM debian:trixie-slim AS build
RUN sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/debian.sources \
    && apt-get update && apt-get build-dep -y --no-install-recommends fs-uae \
    && apt-get install -y --no-install-recommends dpkg-dev
WORKDIR /src
RUN apt-get source fs-uae=3.1.66-2 && mv fs-uae-3.1.66 fs-uae
WORKDIR /src/fs-uae
COPY fs-uae-68lc060.patch /src/
RUN patch -p1 < /src/fs-uae-68lc060.patch && ./configure --disable-jit \
    && make -j"$(nproc)" && strip fs-uae

FROM debian:trixie-slim AS emulator
RUN apt-get update && apt-get install -y --no-install-recommends \
    fs-uae libgl1-mesa-dri xvfb xauth ffmpeg \
    && rm -rf /var/lib/apt/lists/*
FROM emulator
ENV HOME=/tmp ALSOFT_DRIVERS=null SDL_AUDIODRIVER=dummy LIBGL_ALWAYS_SOFTWARE=1
COPY --from=build /src/fs-uae/fs-uae /usr/bin/
COPY capture.sh /usr/local/bin/
ENTRYPOINT ["xvfb-run","-s","-screen 0 800x600x24","/usr/local/bin/capture.sh"]

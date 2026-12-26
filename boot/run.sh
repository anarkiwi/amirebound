#!/bin/sh
set -eu
profile=${1:?Usage: boot/run.sh PROFILE IMAGE [DURATION]}
image=${2:?Missing path to raw disk image}
archive=${ARCHIVE:-/synology/scratch-archive/retro/commodore/amiga}
case "$profile" in
    a600-furia | a600-furia-ecsv2) rom=a600/3.2.3 main=ks-323-600-uae.bin ;;
    cd32-tf360) rom=cd32/3.2 main=ks-32-cd32-uae.bin ;;
    *) echo "Unsupported profile: $profile" >&2; exit 2 ;;
esac
output=${OUTPUT:-"$PWD/build/boot"}
mkdir -p "$output"
docker build -t amirebound:boot "$(dirname "$0")"
exec docker run --rm --init --network none --read-only --tmpfs /tmp --user "$(id -u):$(id -g)" \
    --mount "type=bind,source=$archive/roms/$rom,target=/roms,readonly" \
    --mount "type=bind,source=$image,target=/flash.hdf,readonly" \
    --mount "type=bind,source=$output,target=/out" \
    ${KICKSTART:+--mount "type=bind,source=$KICKSTART,target=/roms/$main,readonly"} \
    amirebound:boot "$profile" "${3:-25}"

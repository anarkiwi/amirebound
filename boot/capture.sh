#!/bin/sh
set -eu
case "$1" in
    a600-furia | a600-furia-ecsv2) model=A600 cpu=68EC020 rom=ks-323-600-uae.bin ;;
    cd32-tf360) model=CD32 cpu=68LC060 rom=ks-32-cd32-uae.bin ;;
    *) echo "Unsupported profile: $1" >&2; exit 2 ;;
esac
output=/out/$1
duration=${2:-25}
case "$duration" in
    0*|*[!0-9]*) echo "Expected a positive integer duration" >&2; exit 2 ;;
esac
mkdir -m 700 "$output"
cat >/tmp/boot.fs-uae <<EOF2
[fs-uae]
amiga_model = $model
cpu = $cpu
accuracy = 0
uae_cpu_speed = max
fast_memory = 8192
chip_memory = 2048
kickstart_file = /roms/$rom
hard_drive_0 = /flash.hdf
hard_drive_0_type = rdb
hard_drive_0_read_only = 1
floppy_drive_count = 0
window_width = 800
window_height = 600
fullscreen = 1
fullscreen_width = 800
fullscreen_height = 600
logs_dir = $output
EOF2
if [ "$model" = CD32 ]; then
    perl -e '
        open my $left, "<", $ARGV[0] or die $!;
        open my $right, "<", $ARGV[1] or die $!;
        while (read($left, my $hi, 2)) {
            read($right, my $lo, 2) == 2 or die "short bank";
            print scalar reverse($hi), scalar reverse($lo);
        }
    ' /roms/ks_cd32_from_amigashop/"CD 3.2 Bank "[01].BIN >/tmp/combined
    dd if=/tmp/combined of=/tmp/ext.rom bs=512K count=1 status=none
    echo '5bef3d628ce59cc02a66e6e4ae0da48f60e78f7f  /tmp/ext.rom' | sha1sum -c -
    echo 'kickstart_ext_file = /tmp/ext.rom' >>/tmp/boot.fs-uae
fi
timeout -k 10 "$((duration + 10))" fs-uae /tmp/boot.fs-uae >"$output/console.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || :' EXIT
timeout "$((duration + 5))" ffmpeg -loglevel error -stats -f x11grab -framerate 1 -i "$DISPLAY" \
    -frames:v "$duration" -threads 1 "$output/frame-%03d.png"
# A clean exit flushes the emulator's buffered log.
kill "$pid"
wait "$pid" || :
grep -F "Partition 'flash' " "$output/fs-uae.log.txt"
grep -F "Partition 'flash2' " "$output/fs-uae.log.txt"

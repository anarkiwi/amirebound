# amirebound

Docker tools for preparing English AmigaOS 3.2 and 3.2.3 installation media and packing installed system directories into raw RDB images.

| Profile | Hardware | Extras |
| --- | --- | --- |
| `a600-furia` | A600, Furia | FuriaTune, offline |
| `cd32-tf360` | CD32, TF360, 68LC060 | MMULib, SoftIEEE, SLIP, Roadshow, MUI, AmiSSL, IBrowse |

```sh
make check PROFILE=a600-furia
make prepare PROFILE=cd32-tf360
# Complete the Amiga installation in build/cd32-tf360/system
make pack PROFILE=cd32-tf360 SIZE_MIB=1024
make test
```

See [installation](docs/installation.md) for private inputs, the native installer step and image verification. Set `ARCHIVE` and `OUTPUT` to absolute paths on the Docker host. Keep all generated files private.

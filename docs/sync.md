# Update games on a card

`make sync` replaces the `user` partition of a card with a new collection. It does not write to `system` and `state`, so settings and WHDLoad saves stay.

Make the new [selection](library.md) first. `DATA` is the whole collection for this machine, not only the new titles. Find the card with `lsblk`, and unmount it if it is mounted.

```sh
make sync CARD=/dev/sdX DATA=/private/a600-furia-data
make sync CARD=/dev/sdX DATA=/private/a600-furia-data WRITE=1
```

The first command only lists what would be added, changed and removed. It opens the card read-only. The second one does the update. `CARD` can also be the path of an image. Your account needs access to Docker, but not to the device.

An update takes these steps.

1. It checks that the card has the partitions and volumes of this project.
2. It copies `state` to `backup-DATE` in `OUTPUT`.
3. It builds the new `user` partition in a temporary file there. `OUTPUT` needs free space for the whole collection. If the collection does not fit on the card, the card is not changed.
4. It writes the blocks in use to the card, reads them back and compares them.

If the update is interrupted, `user` is missing until you run it again. The other partitions still work.

## Your own files

The build records the files it places in `user:Contents.gz`. The update stops if `user` has other files, or files which were edited. Move them to `state`, or add `DISCARD=1` to remove them. Copies of removed files go to `user` in the backup.

Cards from earlier versions have no record. On the first update every file which differs from the new collection is listed, including old versions of titles. Check the list before you use `DISCARD=1`.

Icon positions do not count as edits. The update arranges the icons again.

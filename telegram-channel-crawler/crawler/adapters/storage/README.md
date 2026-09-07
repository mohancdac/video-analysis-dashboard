# `crawler/adapters/storage/` — the media on the disk

| Module | Contents |
|---|---|
| `filesystem.py` | The blob store on the local disk, addressed by content. |

The port is `domain/ports/media_store.py`.

## How the store works

The key of a blob is the SHA-256 hash of its bytes. The store writes the file under
`media/<first two characters>/<hash>`, and it returns the hash.

**Nothing in the database keeps a path.** `media.objects` keys a row by the hash. The rows in
`message_media` point at the hash.

This gives two properties:

- The same image in twenty channels is one file and one row.
- The `media/` directory can move to a NAS as one unit. No path needs a change.

## Naming a file

`domain/policy/media.py` decides the name and the extension. The policy reads the **bytes**,
not the metadata that the channel declared.

> **WARNING: Trust the declared metadata for the cost only. Trust the bytes for the name.**
> A channel that declares `image/png` for a 20 MB video wastes one download, and the system
> still names the file correctly. To trust the declaration for a filename is how a prepared
> attachment selects its own path on the disk.

## WARNING: this directory holds evidence

`media/` holds material from live investigations. Git does not track it, on purpose.

Do not push it to a remote repository. Do not copy it to a shared drive without a decision
from the person who owns the case.

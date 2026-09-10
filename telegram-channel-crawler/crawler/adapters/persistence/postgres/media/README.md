# `media/` — the blobs and the OCR state

The `media` schema is global. The text inside an image does not change with the crawl that
found the image.

| Module | Contents |
|---|---|
| `schema.py` | The DDL: `objects`, and the roster of desktop workers. |
| `ocr_queue_repository.py` | The OCR queue, and the desktops that empty it. |

## `media.objects`

One row for each blob, ever, keyed by the content hash. The current count is 104,621.

The row holds the size, the format, the MIME type, the time of the first sighting, and the
OCR state. It does **not** hold a path. The bytes are on the disk under
`adapters/storage/filesystem.py`, in a directory that a person can move to a NAS as one unit.

The same image in twenty channels is one row and one blob.

## The OCR queue

The rules are in `domain/policy/ocr_queue.py`. This module does the storage.

A desktop leases a blob. The lease has an end time. If the desktop stops, the lease expires
and a different desktop can take the work. `attempts` counts the tries. `last_error` says
what went wrong.

**A blob reaches FAILED only after three desktops failed on it.** To go back from FAILED is a
manual action, on purpose. A blob that defeated three machines will probably defeat a fourth,
and an automatic retry would hide a real problem.

## The state of the OCR system

The pull API, the queue, the roster of workers and the desktop client all exist. 104,621
blobs are on the disk, and 99,555 of them have a result.

A measurement showed that this is a task of refinement, not the limit on the system. Only six
channels have images and no readable text.

**OCR text is derived, not evidence.** The page says that a machine read the text, and it
prints the hash so that a person can open the original. `message_evidence.raw_text` never
holds OCR text.

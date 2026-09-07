"""One router per resource. `app.py` mounts them and owns nothing else.

Split by what a caller asks about rather than by verb, so the read and the write of one
resource sit together: Stage B's `POST /api/channels/{id}/risk` belongs beside the GET that
shows the score it overrides, not in a `writes.py` at the other end of the package.
"""

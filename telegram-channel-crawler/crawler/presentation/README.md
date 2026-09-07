# `crawler/presentation/` — what a person or a machine talks to

| Directory | Contents |
|---|---|
| [`streamlit/`](streamlit/) | The console. Six pages, plus the parts that they share. |
| [`api/`](api/) | The pull API that an OCR desktop talks to. |
| [`cli/`](cli/) | The command-line entry points. |

## The one rule

**Authorization is in the use case. It is never here.**

To hide a page from an analyst is navigation. The function is still possible to import, and
the next view that a person writes will not know that it must ask. `require(actor, Action.X)`
at the top of the use case protects each caller.

`nav.specs_for()` hides what the system refuses anyway. That is a courtesy to the user, not a
control.

A view catches `NotAuthorized` and shows a message. It does not show a traceback.

## What a view can do

A view collects the input, calls a use case through `deps.py`, and draws the result. It does
not open a connection, and it does not decide anything that a policy could decide.

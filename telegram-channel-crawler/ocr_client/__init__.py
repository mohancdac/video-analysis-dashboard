"""The OCR desktop client.

Ships separately from the crawler and depends on nothing in it — enforced by an import-linter
contract, so "you can copy this directory onto a machine and run it" stays true rather than
becoming aspirational. Its only coupling to the server is the HTTP contract in `api.py`.
"""

__version__ = "1.0.0"

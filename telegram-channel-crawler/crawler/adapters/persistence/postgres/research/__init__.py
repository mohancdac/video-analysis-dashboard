"""The labelling study's own schema. Nothing in the crawl reads it.

Separate from `public` so that `DROP SCHEMA research CASCADE` removes the whole experiment
and changes nothing else — and so that `reset_run`, which empties `public`, cannot destroy
a day of hand labelling.
"""

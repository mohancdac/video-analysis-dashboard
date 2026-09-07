"""Entities: the nouns, as immutable value objects.

Deliberately not ORM rows. A repository in the adapter layer maps database rows to
these, so domain and application code never handles a tuple whose column order it has
to remember.
"""

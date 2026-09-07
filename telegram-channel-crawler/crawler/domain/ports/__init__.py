"""Ports: what the domain needs from the outside world, stated as Protocols.

Add a port only where a seam is real — two implementations, or a dependency that makes
tests slow or non-deterministic (Telegram, the clock). Python's duck typing means a
single-implementation repository does not need a Protocol to be substitutable in a test,
and writing one anyway is ceremony, not architecture.
"""

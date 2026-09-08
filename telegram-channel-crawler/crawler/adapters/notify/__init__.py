"""Outbound notifications: telling another system something we have finished.

One module per recipient. Nothing else in the codebase knows their URLs exist, the same role
`adapters/telegram/telethon_source.py` plays for MTProto and `adapters/link_check.py` for
website probes.
"""

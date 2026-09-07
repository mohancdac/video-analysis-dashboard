"""Telegram adapters: Telethon lives behind this boundary and nowhere else.

The flat layout already had this property by accident — only the worker, the login flow
and the account manager import telethon. Keeping it explicit means MTProto quirks
(per-account access hashes, flood waits, ChatInviteAlready vs ChatInvite) get translated
into domain terms here instead of leaking into use cases.
"""

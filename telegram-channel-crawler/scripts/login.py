"""
Interactive Telegram Login Script for Telethon.
Run this script to authenticate your Telegram session.
"""

import asyncio
import getpass
import argparse
import config
from telethon import TelegramClient, errors
from crawler.adapters.telegram import account_manager

async def login(session_name=None, phone=None):
    session_name = session_name or config.SESSION_NAME or "crawler_session"
    api_id = config.API_ID
    api_hash = config.API_HASH
    phone = phone or config.PHONE

    if not api_id or not api_hash or not phone:
        print("ERROR: Please make sure TELEGRAM_API_ID, TELEGRAM_API_HASH, and TELEGRAM_PHONE are set in .env")
        return

    print("=== Telegram Auth Helper ===")
    print(f"Session: {session_name}")
    print(f"Phone:   {phone}")

    client = TelegramClient(account_manager.session_path(session_name), api_id, api_hash)
    await client.connect()

    if await client.is_user_authorized():
        me = await client.get_me()
        print(f"\n[ALREADY LOGGED IN] Logged in as: {me.first_name} (@{me.username or 'No Username'}, ID: {me.id})")
        await client.disconnect()
        return

    print(f"\nSending login code to Telegram account for {phone}...")
    try:
        sent = await client.send_code_request(phone)
        print(f"Code sent! (Delivery type: {type(sent.type).__name__})")
        print("\n*** IMPORTANT: Open your TELEGRAM APP on your phone/desktop. ***")
        print("*** The code is in the 'Telegram' system notification chat inside the app. ***\n")

        code = input("Please enter the 5-digit login code: ").strip()

        try:
            me = await client.sign_in(phone=phone, code=code)
        except errors.SessionPasswordNeededError:
            pwd = getpass.getpass("Two-step verification is enabled. Enter your 2FA password: ")
            me = await client.sign_in(password=pwd)

        print(f"\n✅ SUCCESS! Logged in as: {me.first_name} (@{me.username or 'No Username'}, ID: {me.id})")
        print(f"Session saved to '{session_name}.session'.")

    except errors.FloodWaitError as e:
        print(f"❌ Rate limited by Telegram. Please wait {e.seconds} seconds before trying again.")
    except Exception as e:
        print(f"❌ Login failed: {e}")
    finally:
        await client.disconnect()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Authorize a Telegram session file for a crawler account.")
    parser.add_argument("--session", default=None, help="Session name (defaults to config.SESSION_NAME)")
    parser.add_argument("--phone", default=None, help="Phone number (defaults to config.PHONE)")
    args = parser.parse_args()

    asyncio.run(login(args.session, args.phone))

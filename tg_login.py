"""Telegram user login driven from the bot chat. Each step is a separate connection;
the half-finished login travels in a Telethon StringSession."""
import asyncio, importlib.util


class LoginError(Exception):
    pass


def available():
    return bool(importlib.util.find_spec("telethon"))


def _run(api_id, api_hash, session, action):
    async def main():
        from telethon import TelegramClient, errors
        from telethon.sessions import StringSession

        client = TelegramClient(StringSession(session), int(api_id), api_hash)
        try:
            await asyncio.wait_for(client.connect(), 30)
            result = await asyncio.wait_for(action(client, errors), 45)
            return client.session.save(), result
        except LoginError:
            raise
        except Exception as e:
            names = {"ApiIdInvalidError": "API_ID বা API_HASH ভুল।",
                     "PhoneNumberInvalidError": "ফোন নম্বর ভুল।",
                     "PhoneCodeInvalidError": "কোড ভুল।",
                     "PhoneCodeExpiredError": "কোডের মেয়াদ শেষ। আবার লগইন শুরু করুন।",
                     "PasswordHashInvalidError": "পাসওয়ার্ড ভুল।",
                     "FloodWaitError": f"অনেকবার চেষ্টা হয়েছে। {getattr(e, 'seconds', '')} সেকেন্ড পরে আবার করুন।"}
            raise LoginError(names.get(type(e).__name__, f"{type(e).__name__}: {e}")) from None
        finally:
            await client.disconnect()

    return asyncio.run(main())


def send_code(api_id, api_hash, phone):
    """-> (session, phone_code_hash)"""
    async def action(client, errors):
        return (await client.send_code_request(phone)).phone_code_hash
    return _run(api_id, api_hash, "", action)


def sign_in(api_id, api_hash, session, phone, code, code_hash):
    """-> (session, needs_password)"""
    async def action(client, errors):
        try:
            await client.sign_in(phone, code, phone_code_hash=code_hash)
        except errors.SessionPasswordNeededError:
            return True
        return False
    return _run(api_id, api_hash, session, action)


def check_password(api_id, api_hash, session, password):
    async def action(client, errors):
        await client.sign_in(password=password)
    return _run(api_id, api_hash, session, action)[0]


def log_out(api_id, api_hash, session):
    async def action(client, errors):
        await client.log_out()
    _run(api_id, api_hash, session, action)

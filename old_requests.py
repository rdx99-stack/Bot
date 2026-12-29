"""Approves requests that were already pending. Telegram allows only a USER account to
list / bulk-approve them, so this part uses Telethon with your own (admin) account."""
import asyncio, importlib.util


def ready(session, api_id, api_hash):
    return bool(session and api_id and api_hash and importlib.util.find_spec("telethon"))


def approve_old(session, api_id, api_hash, chat_id, require_username=False):
    return asyncio.run(_run(session, api_id, api_hash, chat_id, require_username))


async def _run(session, api_id, api_hash, chat_id, require_username):
    from telethon import TelegramClient, errors, functions, types

    from telethon.sessions import StringSession

    client = TelegramClient(StringSession(session), int(api_id), api_hash)
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise RuntimeError("লগইন বাতিল হয়েছে, বটে আবার 🔐 লগইন করুন")
        try:
            peer = await client.get_input_entity(chat_id)
        except ValueError:
            await client.get_dialogs()  # fill the entity cache
            peer = await client.get_input_entity(chat_id)

        async def call(request):
            for _ in range(5):
                try:
                    return await client(request)
                except errors.FloodWaitError as e:
                    await asyncio.sleep(e.seconds + 1)
            raise RuntimeError("বারবার flood limit, পরে আবার চেষ্টা করুন")

        async def page(offset_date=None, offset_user=None):
            return await call(functions.messages.GetChatInviteImportersRequest(
                peer=peer, requested=True, limit=100, offset_date=offset_date,
                offset_user=offset_user or types.InputUserEmpty()))

        first = await page()
        total = left = first.count
        if not total:
            return 0, 0

        # fast path: approve everything, repeating while the number keeps going down
        if not require_username:
            while left:
                try:
                    await call(functions.messages.HideAllChatJoinRequestsRequest(peer=peer, approved=True))
                except errors.RPCError:
                    break  # fall back to one by one
                await asyncio.sleep(2)
                now = (await page()).count
                if now >= left:
                    break
                left = now
            if not left:
                return total, 0

        # one by one: skips users Telegram refuses (e.g. joined too many channels)
        done = total - left
        offset_date = offset_user = None
        result = await page()
        while result.importers:
            users = {u.id: u for u in result.users}
            for imp in result.importers:
                user = users[imp.user_id]
                target = types.InputUser(user.id, user.access_hash)
                has_name = bool(user.username or getattr(user, "usernames", None))
                approve = has_name or not require_username
                try:
                    await call(functions.messages.HideChatJoinRequestRequest(
                        peer=peer, user_id=target, approved=approve))
                    done += approve
                except errors.RPCError:
                    pass  # stays pending, reported in "left"
                await asyncio.sleep(0.1)
                offset_date, offset_user = imp.date, target
            result = await page(offset_date, offset_user)
        return done, (await page()).count
    finally:
        await client.disconnect()

"""Offline tests: a fake Bot API server and a fake Telethon."""
import asyncio, json, sys, tempfile, threading, time, types, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import bot
import old_requests

CALLS, ERRORS, UPDATES = [], {}, []
CH = {"id": -1001, "type": "channel", "title": "Test", "username": "TestCh"}


class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        method = self.path.rsplit("/", 1)[1]
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        data = json.loads(raw) if "json" in self.headers["Content-Type"] else {"raw": raw}
        CALLS.append((method, data))
        if ERRORS.get(method):
            code, body = 400, ERRORS[method].pop(0)
        else:
            result = {"getMe": {"id": 9},  "getChat": CH, "getChatMemberCount": 5,
                      "getChatMember": {"status": "administrator", "can_invite_users": True},
                      "createChatInviteLink": {"invite_link": "https://t.me/+x"},
                      "copyMessage": {"message_id": 77}}.get(method, True)
            if method == "getUpdates":
                time.sleep(0.05)
                result = UPDATES.pop(0) if UPDATES else []
            code, body = 200, {"ok": True, "result": result}
        out = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()


def err(desc, **extra):
    return {"ok": False, "error_code": 400, "description": desc, **extra}


class BotTest(unittest.TestCase):
    def setUp(self):
        CALLS.clear()
        ERRORS.clear()
        self.b = bot.Bot("T", 1, ":memory:", f"http://127.0.0.1:{server.server_port}")
        self.b.handle({"my_chat_member": {"chat": CH, "from": {"id": 1}, "new_chat_member":
                       {"status": "administrator", "can_invite_users": True}}})
        self.press("ok:-1001")

    def press(self, data, uid=1):
        CALLS.clear()
        self.b.handle({"callback_query": {"id": "q", "from": {"id": uid}, "data": data,
                                          "message": {"chat": {"id": uid, "type": "private"}}}})
        return " ".join(d.get("text", "") for m, d in CALLS if m == "sendMessage")

    def type(self, text):
        CALLS.clear()
        self.b.handle({"message": {"message_id": 9, "chat": {"id": 1, "type": "private"}, "from": {"id": 1}, "text": text}})
        return " ".join(d.get("text", "") for m, d in CALLS if m == "sendMessage")

    def datas(self):
        return [b["callback_data"] for _, d in CALLS
                for row in d.get("reply_markup", {}).get("inline_keyboard", []) for b in row]

    def join(self, uid, username="u", date=None):
        self.b.handle({"chat_join_request": {"chat": CH, "date": int(date or time.time()), "user_chat_id": uid,
                       "from": {"id": uid, "first_name": "=N", "username": username}}})

    def cmd(self, text, uid=1, reply=False):
        CALLS.clear()
        msg = {"chat": {"id": uid, "type": "private"}, "from": {"id": uid}, "text": text}
        if reply:
            msg["reply_to_message"] = {"message_id": 7}
        self.b.handle({"message": msg})
        return " ".join(d.get("text", "") for m, d in CALLS if m == "sendMessage")

    def names(self):
        return [m for m, _ in CALLS]

    def status(self, uid):
        return self.b.sql("SELECT status FROM requests WHERE user_id=?", uid)[0]["status"]

    def test_approve_welcome_filter(self):
        self.cmd("/welcome @testch hi {name}\nbye")
        self.cmd("/filter -1001 on")
        self.join(5)
        self.join(6, "")
        CALLS.clear()
        self.b.process_queue()
        self.assertEqual((self.status(5), self.status(6)), ("approved", "declined"))
        self.assertEqual(self.names(), ["sendMessage", "approveChatJoinRequest", "declineChatJoinRequest"])
        self.assertEqual(CALLS[0][1]["text"], "hi =N\nbye")

    def test_auto_off_delay_and_manual(self):
        self.cmd("/auto -1001 off")
        self.join(5)
        self.assertEqual(self.b.process_queue(), 0)
        self.cmd("/approveall -1001")
        self.b.process_queue()
        self.assertEqual(self.status(5), "approved")
        self.join(6)
        self.cmd("/declineall -1001 confirm")
        self.b.process_queue()
        self.assertEqual(self.status(6), "declined")
        self.cmd("/auto -1001 on")
        self.cmd("/delay -1001 60")
        self.join(8)
        self.assertEqual(self.b.process_queue(), 0)

    def test_errors_and_rate_limit(self):
        self.join(5)
        ERRORS["approveChatJoinRequest"] = [err("Too Many Requests", parameters={"retry_after": 0})]
        self.b.process_queue()
        self.assertEqual(self.status(5), "approved")
        for uid, text, expected in [(6, "Bad Request: USER_CHANNELS_TOO_MUCH", "failed"),
                                    (7, "Bad Request: HIDE_REQUESTER_MISSING", "gone"),
                                    (8, "Bad Request: not enough rights", "pending")]:
            self.join(uid)
            ERRORS["approveChatJoinRequest"] = [err(text)]
            self.b.process_queue()
            self.assertEqual(self.status(uid), expected)

    def test_security(self):
        self.assertEqual(self.cmd("/channels", uid=2), "")
        self.assertEqual(CALLS, [])
        self.cmd("/addadmin 2")
        self.assertNotIn("Test", self.cmd("/channels", uid=2))
        self.press("grant:2:-1001")
        self.assertIn("Test", self.cmd("/channels", uid=2))
        self.assertIn("শুধু ওনার", self.cmd("/addadmin 3", uid=2))
        self.cmd("/deladmin 2")
        self.assertEqual(self.cmd("/channels", uid=2), "")
    def test_every_command(self):
        self.join(5)
        for text in ["/start", "/help", "/channels", "/addchannel @testch", "/info -1001", "/stats", "/admins",
                     "/old -1001", "/link -1001", "/title -1001 New Name", "/desc -1001 text",
                     "/pin -1001 3", "/unpin -1001 3", "/delete -1001 3", "/ban -1001 5", "/unban -1001 5",
                     "/post all", "/schedule -1001 1", "/scheduled", "/cancel 1", "/declineall -1001"]:
            out = self.cmd(text, reply=True)
            self.assertTrue(out, text)
            self.assertNotIn("❌", out, text)
        self.cmd("/export -1001")
        self.assertIn(b"'=N", CALLS[0][1]["raw"])
        for bad in ["/auto -1001 maybe", "/pin -1001", "/delay abc 1", "/cancel 99", "/nothing"]:
            self.assertTrue(self.cmd(bad), bad)

    def test_buttons(self):
        self.cmd("/start")
        kb = CALLS[0][1]["reply_markup"]["keyboard"]
        styles = {b["style"] for row in kb for b in row}
        self.assertEqual(styles, {"primary", "success", "danger"})
        for row in bot.KEYBOARD:
            for label, _ in row:
                out = self.cmd(label)
                self.assertTrue(out, label)
                self.assertNotIn("{ch}", out)
        self.assertEqual(self.cmd("❓ হেল্প", uid=2), "")
        self.cmd("/addadmin 2")
        self.cmd("/start", uid=2)
        self.assertNotIn("👮", str(CALLS[0][1]["reply_markup"]))

    def test_press_every_button(self):
        self.cmd("/addadmin 2")
        self.join(5)
        todo = []
        for row in bot.KEYBOARD:
            for label, _ in row:
                self.assertTrue(self.cmd(label), label)
                todo += self.datas()
        seen = set()
        while todo:
            data = todo.pop(0)
            if data in seen or data.startswith(("rm:", "no:")):
                continue
            seen.add(data)
            with self.assertNoLogs("bot", "WARNING"):
                out = self.press(data)
            todo += self.datas()
            self.assertTrue(out or "sendDocument" in self.names(), data)
            self.assertNotIn("❌ ভুল", out, data)
            self.assertNotIn("❌ সমস্যা", out, data)
        self.assertGreater(len(seen), 35)

    def test_typed_answers(self):
        for kind, answer, method in [("title", "New", "setChatTitle"),
                                     ("desc", "d", "setChatDescription"), ("pin", "https://t.me/x/12", "pinChatMessage"),
                                     ("unpin", "12", "unpinChatMessage"), ("delete", "12", "deleteMessage"),
                                     ("ban", "55", "banChatMember"), ("unban", "55", "unbanChatMember")]:
            self.press(f"ask:{kind}:-1001")
            self.assertTrue(self.type(answer), kind)
            if method:
                self.assertIn(method, self.names())
            self.assertNotIn(1, self.b.state)
        self.press("pick:post:all")
        self.type("hello")
        self.press("nobtn")
        self.assertIn("copyMessage", self.names())
        self.press("pick:schedule:-1001")
        self.type("later")
        self.press("nobtn")
        self.type("abc")
        self.assertIn("✅", self.type("10"))
        self.cmd("➕ চ্যানেল যোগ")
        self.assertIn("✅", self.type("@testch"))

    def test_post_buttons(self):
        self.press("pick:post:all")
        self.type("hello")
        self.assertNotIn("copyMessage", self.names())
        self.type("wrong text")
        self.assertNotIn("copyMessage", self.names())
        self.type("Join - us - t.me/x | Site - https://e.com\n@abc")
        kb = dict(CALLS)["copyMessage"]["reply_markup"]["inline_keyboard"]
        self.assertEqual([[b["text"] for b in r] for r in kb], [["Join - us", "Site"], ["🔗 লিংক খুলুন"]])
        self.assertEqual(kb[0][0]["url"], "https://t.me/x")
        self.press("pick:post:-1001")
        self.type("hello")
        self.press("nobtn")
        self.assertNotIn("reply_markup", dict(CALLS)["copyMessage"])
        self.press("nobtn")
        self.assertNotIn("copyMessage", self.names())

    def test_scheduled_post_with_buttons(self):
        self.press("pick:schedule:-1001")
        self.type("later")
        self.type("A - https://e.com")
        self.assertIn("✅", self.type("10"))
        self.b.sql("UPDATE scheduled SET at=0")
        CALLS.clear()
        self.b.run_scheduled()
        self.assertIn("reply_markup", dict(CALLS)["copyMessage"])

    def test_welcome_text_goes_only_to_new_member(self):
        self.press("ask:welcome:-1001")
        self.type("hi {name} @ {channel}")
        self.join(5)
        CALLS.clear()
        self.b.process_queue()
        sent = [d for m, d in CALLS if m == "sendMessage"]
        self.assertEqual([(d["chat_id"], d["text"]) for d in sent], [(5, "hi =N @ Test")])

    def test_one_reply_per_press(self):
        labels = [label for row in bot.KEYBOARD for label, _ in row]
        for text in labels + ["/start", "/help", "/channels", "/stats"]:
            self.cmd(text)
            self.assertEqual(self.names().count("sendMessage"), 1, text)

    def test_admins_are_isolated(self):
        def add(cid, title, adder):
            self.b.handle({"my_chat_member": {"chat": {"id": cid, "type": "channel", "title": title},
                           "from": {"id": adder, "first_name": "x"}, "new_chat_member":
                           {"status": "administrator", "can_invite_users": True}}})
        self.cmd("/addadmin 2")
        self.cmd("/addadmin 3")
        self.assertIn("চ্যানেল: 0", self.cmd("/stats", uid=2))
        add(-1002, "Two", 2)
        self.press("ok:-1002", uid=2)
        for uid, seen, hidden in [(2, "Two", "Test"), (1, "Test", None), (3, None, "Two")]:
            out = self.cmd("/channels", uid=uid)
            if seen:
                self.assertIn(seen, out)
            if hidden:
                self.assertNotIn(hidden, out)
        # forged or stale buttons and typed commands do nothing on others' channels
        for data in ["view:-1001", "ok:-1001", "no:-1001", "rm:-1001", "do:auto:-1001:off", "pick:ban:-1001",
                     "ask:title:-1001", "grant:2:-1001", "access:2", "addadmin", "deladmin:3"]:
            self.press(data, uid=2)
            self.assertNotIn("leaveChat", self.names(), data)
            self.assertNotIn(2, self.b.state, data)
        for text in ["/auto -1001 off", "/export -1001", "/ban -1001 5", "/post -1001", "/addadmin 9"]:
            self.cmd(text, uid=2, reply=True)
            self.assertFalse({"sendDocument", "banChatMember", "copyMessage"} & set(self.names()), text)
        row = self.b.sql("SELECT auto, approved FROM channels WHERE id=-1001")[0]
        self.assertEqual((row["auto"], row["approved"]), (1, 1))
        self.cmd("/post all", uid=2, reply=True)
        self.assertEqual([d["chat_id"] for m, d in CALLS if m == "copyMessage"], [-1002])
        # claiming an existing channel by typing its name is refused
        self.assertIn("⛔", self.cmd("/addchannel @testch", uid=2))
        # owner grants: may use it, may not disable or remove it
        self.press("grant:3:-1001")
        self.assertIn("Test", self.cmd("/channels", uid=3))
        self.press("rm:-1001", uid=3)
        self.assertNotIn("leaveChat", self.names())
        # taking access away also stops that admin's scheduled posts
        self.cmd("/schedule -1001 1", uid=3, reply=True)
        self.press("grant:3:-1001")
        self.assertEqual(self.b.sql("SELECT COUNT(*) n FROM scheduled")[0]["n"], 0)
        # the owner's "off" cannot be reversed by the admin who added the channel
        self.press("no:-1002")
        self.press("ok:-1002", uid=2)
        self.assertEqual(self.b.sql("SELECT approved FROM channels WHERE id=-1002")[0]["approved"], 0)
        self.cmd("/deladmin 2")
        self.assertEqual(self.cmd("/channels", uid=2), "")

    def test_approval_required(self):
        other = {**CH, "id": -1002, "username": "o"}
        CALLS.clear()
        self.b.handle({"my_chat_member": {"chat": other, "from": {"id": 50}, "new_chat_member":
                       {"status": "administrator", "can_invite_users": True}}})
        self.assertNotIn("leaveChat", self.names())
        self.assertIn("ok:-1002", self.datas())
        self.b.handle({"chat_join_request": {"chat": other, "date": int(time.time()), "user_chat_id": 7,
                       "from": {"id": 7, "first_name": "A"}}})
        self.assertEqual(self.b.process_queue(), 0)
        self.assertEqual(self.press("ok:-1002", uid=50), "")
        self.assertIn("অনুমোদিত নয়", self.cmd("/auto -1002 off"))
        self.press("ok:-1002")
        self.assertEqual(self.b.process_queue(), 1)
        self.press("no:-1002")
        self.press("rm:-1002")
        self.assertEqual(len(self.b.sql("SELECT * FROM channels")), 1)

    def test_old_database_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            import sqlite3
            db = sqlite3.connect(tmp + "/db")
            db.execute("CREATE TABLE channels(id INTEGER PRIMARY KEY, title TEXT, username TEXT, auto INTEGER "
                       "DEFAULT 1, delay INTEGER DEFAULT 0, filter INTEGER DEFAULT 0, welcome TEXT DEFAULT '')")
            db.execute("INSERT INTO channels(id,title) VALUES(-5,'old')")
            db.commit()
            db.close()
            b = bot.Bot("T", 1, tmp + "/db")
            self.assertEqual(b.sql("SELECT approved FROM channels")[0]["approved"], 1)
            b.db.close()

    def test_schedule_and_offset(self):
        self.cmd("/schedule -1001 1", reply=True)
        self.b.sql("UPDATE scheduled SET at=0")
        CALLS.clear()
        self.b.run_scheduled()
        self.b.run_scheduled()
        self.assertEqual(self.names(), ["copyMessage"])
        self.assertEqual(self.b.consume([{"update_id": 4}], 0), 5)


class EndToEndTest(unittest.TestCase):
    def test_running_bot(self):
        CALLS.clear()
        ERRORS.clear()
        UPDATES[:] = [
            [{"update_id": 1, "my_chat_member": {"chat": CH, "from": {"id": 1}, "new_chat_member":
              {"status": "administrator", "can_invite_users": True}}}],
            [{"update_id": 9, "callback_query": {"id": "q", "from": {"id": 1}, "data": "ok:-1001", "message": {"chat": {"id": 1, "type": "private"}}}}],
            [{"update_id": 2, "chat_join_request": {"chat": CH, "date": int(time.time()),
              "user_chat_id": 5, "from": {"id": 5, "first_name": "A"}}}]]
        with tempfile.TemporaryDirectory() as tmp:
            b = bot.Bot("T", 1, tmp + "/db", f"http://127.0.0.1:{server.server_port}")
            threading.Thread(target=b.run, daemon=True).start()
            for _ in range(50):
                if any(m == "approveChatJoinRequest" for m, _ in CALLS):
                    break
                time.sleep(0.1)
            polls = [d for m, d in CALLS if m == "getUpdates"]
            self.assertIn("approveChatJoinRequest", [m for m, _ in CALLS])
            self.assertEqual(polls[0]["timeout"], 25)
            self.assertIn("chat_join_request", polls[0]["allowed_updates"])
            b.api = lambda *a, **k: time.sleep(60)  # park the daemon threads' network use
            time.sleep(0.3)


class PhoneTest(unittest.TestCase):
    def test_messages_are_never_resent(self):
        b = bot.Bot("T", 1, ":memory:")
        calls = []

        def drop(*a, **k):
            calls.append(1)
            raise bot.urllib.error.URLError("reset")

        with mock.patch.object(bot.urllib.request, "urlopen", drop):
            b.send(1, "hi")
        self.assertEqual(len(calls), 1)

    def test_second_copy_refused(self):
        first, second = bot.Bot("lock", 1, ":memory:"), bot.Bot("lock", 1, ":memory:")
        first.lock_instance()
        with self.assertRaises(SystemExit):
            second.lock_instance()
        first.instance.close()


    def test_retries_dropped_connection(self):
        b = bot.Bot("T", 1, ":memory:", f"http://127.0.0.1:{server.server_port}")
        real, left = bot.urllib.request.urlopen, [2]

        def flaky(*a, **k):
            if left[0]:
                left[0] -= 1
                raise bot.urllib.error.URLError(ConnectionResetError(104, "reset"))
            return real(*a, **k)

        with mock.patch.object(bot.urllib.request, "urlopen", flaky):
            self.assertEqual(b.api("getMe"), {"id": 9})

    def test_scheduled_post_survives_no_internet(self):
        b = bot.Bot("T", 1, ":memory:", "http://127.0.0.1:1")
        b.sql("INSERT INTO scheduled(chat_id,from_chat,msg_id,at) VALUES(1,1,1,0)")
        b.run_scheduled()
        self.assertEqual(len(b.sql("SELECT * FROM scheduled WHERE at>0")), 1)

    def test_first_run_setup(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {}, clear=True):
            path = tmp + "/.env"
            with mock.patch("builtins.input", side_effect=["bad", "1:abc", "x", "42"]):
                bot.setup(path)
            with open(path, encoding="utf-8") as f:
                saved = f.read()
            self.assertIn("BOT_TOKEN=1:abc", saved)
            self.assertIn("OWNER_ID=42", saved)


class LoginAndBackupTest(unittest.TestCase):
    def setUp(self):
        BotTest.setUp(self)

    press, type, cmd, names, datas = BotTest.press, BotTest.type, BotTest.cmd, BotTest.names, BotTest.datas

    def login(self, need_password):
        with mock.patch.object(bot.tg_login, "available", lambda: True), \
             mock.patch.object(bot.tg_login, "send_code", lambda *a: ("s1", "h")), \
             mock.patch.object(bot.tg_login, "sign_in", return_value=("s2", need_password)) as sign, \
             mock.patch.object(bot.tg_login, "check_password", lambda *a: "s3"):
            self.press("login")
            self.type("123")
            self.type("a" * 32)
            self.assertIn("deleteMessage", self.names())
            self.type("+880 1700-000000")
            self.assertIn("key:ok", self.datas())
            for k in ["1", "2", "9", "x", "3", "4", "5", "ok"]:
                self.press("key:" + k)
            self.assertEqual(sign.call_args[0][4], "12345")
            if need_password:
                self.type("my pass")
                self.assertIn("deleteMessage", self.names())

    def test_login_plain_and_two_step(self):
        self.login(False)
        self.assertEqual(self.b.creds(), ("s2", "123", "a" * 32))
        with mock.patch.object(bot.tg_login, "log_out", lambda *a: None):
            self.press("logout")
        self.assertEqual(self.b.creds(), ("", "", ""))
        self.login(True)
        self.assertEqual(self.b.get("session"), "s3")

    def test_only_owner_logs_in(self):
        self.cmd("/addadmin 2")
        for data in ["login", "logout", "key:1"]:
            self.press(data, uid=2)
            self.assertNotIn(2, self.b.state)
        self.assertIn("শুধু ওনার", self.cmd("🔐 লগইন", uid=2))

    def test_backup_restores_after_wipe_and_is_encrypted(self):
        self.b.secret = "k1"
        self.b.put("session", "TOPSECRET")
        stored = {}
        real = self.b.api

        def api(method, files=None, **kw):
            if method in ("sendDocument", "editMessageMedia"):
                stored["blob"] = list(files.values())[0][1]
                stored[method] = stored.get(method, 0) + 1
                return {"message_id": 77}
            return True

        self.b.api = api
        self.b.save_backup()
        self.b.save_backup()
        self.b.sql("UPDATE channels SET delay=9")
        self.b.save_backup()
        self.assertEqual((stored["sendDocument"], stored["editMessageMedia"]), (1, 1))
        self.assertNotIn(b"TOPSECRET", stored["blob"])
        with self.assertRaises(ValueError):
            bot.backup.open_sealed("wrong", stored["blob"])

        fresh = bot.Bot("T", 1, ":memory:", secret="k1")
        fresh.api = lambda method, **kw: ({"pinned_message": {"message_id": 77, "document":
            {"file_name": "backup.bin", "file_id": "f"}}} if method == "getChat" else {"file_path": "p"})
        body = mock.MagicMock()
        body.__enter__.return_value.read.return_value = stored["blob"]
        with mock.patch.object(bot.urllib.request, "urlopen", return_value=body):
            fresh.restore_backup()
        self.assertEqual(fresh.get("session"), "TOPSECRET")
        self.assertEqual(fresh.sql("SELECT delay, approved FROM channels")[0]["delay"], 9)

    def test_health_port(self):
        srv = bot.health_server(0)
        url = f"http://127.0.0.1:{srv.server_port}/"
        with bot.urllib.request.urlopen(url) as r:
            self.assertEqual(r.read(), b"ok")
        srv.shutdown()


class OldRequestsTest(unittest.TestCase):
    def run_fake(self, ids, stuck=(), require=False):
        pending = list(ids)

        class RPCError(Exception):
            pass

        class Flood(RPCError):
            seconds = 0

        def req(kind):
            return lambda **kw: (kind, kw)

        class Client:
            def __init__(s, *a): pass
            async def connect(s): pass
            async def disconnect(s): pass
            async def is_user_authorized(s): return True
            async def get_input_entity(s, x): return x

            async def __call__(s, r):
                kind, kw = r
                if kind == "list":
                    start = getattr(kw["offset_user"], "id", 0)
                    part = sorted(i for i in pending if i > start)[:100]
                    return types.SimpleNamespace(
                        count=len(pending),
                        importers=[types.SimpleNamespace(user_id=i, date=0) for i in part],
                        users=[types.SimpleNamespace(id=i, access_hash=0, username="x" if i % 2 else None)
                               for i in part])
                if kind == "all":
                    if stuck:
                        raise RPCError()
                    del pending[:100]
                    return
                uid = kw["user_id"].id
                if uid in stuck:
                    raise RPCError()
                pending.remove(uid)

        fake = types.ModuleType("telethon")
        fake.TelegramClient = Client
        fake.errors = types.SimpleNamespace(RPCError=RPCError, FloodWaitError=Flood)
        fake.functions = types.SimpleNamespace(messages=types.SimpleNamespace(
            GetChatInviteImportersRequest=req("list"), HideAllChatJoinRequestsRequest=req("all"),
            HideChatJoinRequestRequest=req("one")))
        fake.types = types.SimpleNamespace(
            InputUserEmpty=lambda: None, InputUser=lambda i, h: types.SimpleNamespace(id=i))

        async def no_sleep(_):
            pass

        sessions = types.ModuleType("telethon.sessions")
        sessions.StringSession = lambda s="": s
        with mock.patch.dict(sys.modules, {"telethon": fake, "telethon.sessions": sessions}), mock.patch.object(asyncio, "sleep", no_sleep):
            return old_requests.approve_old("s", 1, "h", -1001, require)

    def test_bulk(self):
        self.assertEqual(self.run_fake(range(1, 351)), (350, 0))
        self.assertEqual(self.run_fake([]), (0, 0))

    def test_fallback_skips_stuck(self):
        self.assertEqual(self.run_fake(range(1, 251), stuck={3}), (249, 1))

    def test_username_filter(self):
        self.assertEqual(self.run_fake(range(1, 251), require=True), (125, 0))


if __name__ == "__main__":
    unittest.main()

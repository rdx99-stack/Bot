"""Telegram channel join-request manager. Python 3.9+, stdlib only."""
import csv, hashlib, io, json, logging, os, queue, re, socket, sqlite3, sys, threading, time, uuid, zlib
import urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import backup
import old_requests
import tg_login

# ===================== এখানে বসান =====================
BOT_TOKEN = "9214812858:AAFjc4OsMVP2MkOXwOeB6p8wjbu5XKfAGFI"   # যেমন "123456789:AAH..."
OWNER_ID = "9044886736"    # যেমন "987654321" (শুধু সংখ্যা)
# নিচেরটি বদলাবেন না (ব্যাকআপ খুলতে লাগে)
SECRET_KEY = "d0f7418010ec2cce1cbabf8dff768eed38b8225510eef833f569abe76eee8907"
# ======================================================

log = logging.getLogger("bot")

HELP = """❓ হেল্প

যেভাবে কাজ করে
১. যে কেউ বটকে তার চ্যানেলের অ্যাডমিন করতে পারে।
২. আপনি অনুমোদন দিলে তবেই বট সেখানে কাজ করবে।
৩. অনুমোদনের অনুরোধ আপনার কাছে নিজে থেকে আসবে। 📢 চ্যানেল লিস্ট থেকেও অনুমোদন বা বন্ধ করা যায়।

বাটন
📢 চ্যানেল লিস্ট - অনুমোদন, বন্ধ, রিমুভ
➕ চ্যানেল যোগ - লিস্টে না আসা চ্যানেল যোগ
⚡ অটো অ্যাকসেপ্ট - চালু / বন্ধ
📥 পুরোনো রিকোয়েস্ট - জমে থাকা সব অ্যাকসেপ্ট (আগে 🔐 লগইন করতে হবে)
✅ সব অ্যাকসেপ্ট / ❌ সব বাতিল - কিউতে থাকা রিকোয়েস্ট
👋 স্বাগত মেসেজ - শুধু লেখা; কেবল নতুন মেম্বার পায়। {name} ও {channel} ব্যবহার করা যায়
⏱ দেরি ও ফিল্টার - দেরিতে অ্যাকসেপ্ট, username ফিল্টার
📝 পোস্ট / ⏰ শিডিউল - এখনই বা পরে পোস্ট, নিচে লিংক বাটনসহ
🛠 ম্যানেজমেন্ট - তথ্য, লিংক, CSV, নাম, বিবরণ, pin, delete
🚫 ব্যান / আনব্যান - ইউজার আইডি দিয়ে
📊 পরিসংখ্যান
👮 অ্যাডমিন - শুধু ওনার। প্রত্যেক অ্যাডমিন কেবল তাকে দেওয়া বা তার নিজের যোগ করা চ্যানেল দেখে

বাটন চাপুন → চ্যানেল বেছে নিন → বট যা চাইবে তা পাঠান।"""

# Reply-keyboard buttons. Colours: primary = blue, success = green, danger = red.
KEYBOARD = [
    [("📢 চ্যানেল লিস্ট", "primary"), ("➕ চ্যানেল যোগ", "success")],
    [("⚡ অটো অ্যাকসেপ্ট", "success"), ("📥 পুরোনো রিকোয়েস্ট", "success")],
    [("✅ সব অ্যাকসেপ্ট", "success"), ("❌ সব বাতিল", "danger")],
    [("👋 স্বাগত মেসেজ", "primary"), ("⏱ দেরি ও ফিল্টার", "primary")],
    [("📝 পোস্ট", "primary"), ("⏰ শিডিউল", "primary")],
    [("🛠 ম্যানেজমেন্ট", "primary"), ("🚫 ব্যান / আনব্যান", "danger")],
    [("📊 পরিসংখ্যান", "primary"), ("👮 অ্যাডমিন", "danger")],
    [("❓ হেল্প", "success"), ("🔐 লগইন", "primary")],
]

# keyboard button -> action that needs a channel
PICK = {"⚡ অটো অ্যাকসেপ্ট": "auto", "📥 পুরোনো রিকোয়েস্ট": "old", "✅ সব অ্যাকসেপ্ট": "approveall",
        "❌ সব বাতিল": "declineall", "👋 স্বাগত মেসেজ": "welcome", "⏱ দেরি ও ফিল্টার": "delay",
        "📝 পোস্ট": "post", "⏰ শিডিউল": "schedule", "🛠 ম্যানেজমেন্ট": "manage", "🚫 ব্যান / আনব্যান": "ban"}

PROMPTS = {
    "api_id": "১/৪: আপনার API_ID পাঠান (my.telegram.org থেকে)।",
    "api_hash": "২/৪: এখন API_HASH পাঠান। আমি মেসেজটি মুছে দেব।",
    "phone": "৩/৪: ফোন নম্বর পাঠান, যেমন +8801XXXXXXXXX",
    "post": "📝 যে লেখা, ছবি বা ভিডিও পোস্ট করবেন সেটি এখন পাঠান।",
    "schedule": "⏰ যে মেসেজটি পরে পোস্ট হবে সেটি পাঠান।",
    "welcome": "👋 স্বাগত মেসেজটি লিখে পাঠান। {name} ও {channel} ব্যবহার করতে পারবেন।",
    "title": "চ্যানেলের নতুন নাম পাঠান।", "desc": "চ্যানেলের নতুন বিবরণ পাঠান।",
    "pin": "যে পোস্ট pin করবেন তার লিংক বা নম্বর পাঠান।",
    "unpin": "যে পোস্ট unpin করবেন তার লিংক বা নম্বর পাঠান।",
    "delete": "যে পোস্ট মুছবেন তার লিংক বা নম্বর পাঠান।",
    "ban": "যাকে ব্যান করবেন তার Telegram আইডি পাঠান।",
    "unban": "যাকে আনব্যান করবেন তার Telegram আইডি পাঠান।",
    "addchannel": "➕ চ্যানেলের @username বা -100 দিয়ে শুরু আইডি পাঠান, অথবা চ্যানেলের যেকোনো পোস্ট forward করুন।\nআগে বটকে ওই চ্যানেলের অ্যাডমিন করতে হবে।",
    "addadmin": "যাকে অনুমতি দেবেন তার Telegram আইডি পাঠান।",
}


BUTTON_HELP = """🔘 পোস্টের নিচে বাটন দিতে এভাবে লিখে পাঠান:

আমাদের চ্যানেল - https://t.me/example

পাশাপাশি দুটি বাটন:
ওয়েবসাইট - https://example.com | গ্রুপ - @example

প্রতিটি নতুন লাইনে নতুন সারি। শুধু লিংক দিলেও বাটন হবে।
বাটন না চাইলে "বাটন ছাড়া" চাপুন।"""


def parse_buttons(text):
    """'Name - link | Name2 - link2' lines -> button rows, or None if anything is wrong."""
    rows = []
    for line in text.strip().splitlines():
        row = []
        for part in filter(None, (p.strip() for p in line.split("|"))):
            m = re.fullmatch(r"(?:(.*?)\s*[-–—]\s*)?((?:https?://|tg://|t\.me/|@)\S+)", part)
            if not m:
                return None
            label, url = m.group(1) or "🔗 লিংক খুলুন", m.group(2)
            if url.startswith("@"):
                url = "https://t.me/" + url[1:]
            elif url.startswith("t.me/"):
                url = "https://" + url
            row.append({"text": label, "url": url, "style": "primary"})
        if row:
            rows.append(row)
    return rows or None


def btn(text, data, style=None):
    return {"text": text, "callback_data": data, **({"style": style} if style else {})}


class ApiError(Exception):
    def __init__(self, code, desc):
        super().__init__(desc)
        self.code, self.desc = code, desc


class Bot:
    def __init__(self, token, owner_id, db_path="bot.db", api_base="https://api.telegram.org",
                 sweep_minutes=30, secret=""):
        self.url = f"{api_base}/bot{token}/"
        self.owner = int(owner_id)
        self.secret = secret
        self.backup_hash = None
        self.sweep_seconds = sweep_minutes * 60
        self.lock = threading.RLock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS channels(id INTEGER PRIMARY KEY, title TEXT, username TEXT,
          auto INTEGER DEFAULT 1, delay INTEGER DEFAULT 0, filter INTEGER DEFAULT 0, welcome TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS requests(chat_id INTEGER, user_id INTEGER, name TEXT, username TEXT,
          user_chat_id INTEGER, date INTEGER, status TEXT DEFAULT 'pending', due REAL,
          welcomed INTEGER DEFAULT 0, forced INTEGER DEFAULT 0, PRIMARY KEY(chat_id, user_id));
        CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS scheduled(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER,
          from_chat INTEGER, msg_id INTEGER, at REAL);
        CREATE TABLE IF NOT EXISTS access(admin_id INTEGER, chat_id INTEGER, added INTEGER DEFAULT 0,
          PRIMARY KEY(admin_id, chat_id));
        CREATE TABLE IF NOT EXISTS blocked(chat_id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        """)
        if "approved" not in [r["name"] for r in self.sql("PRAGMA table_info(channels)")]:
            self.sql("ALTER TABLE channels ADD COLUMN approved INTEGER DEFAULT 0")
            self.sql("UPDATE channels SET approved=1")  # added earlier by an authorised user
        if "markup" not in [r["name"] for r in self.sql("PRAGMA table_info(scheduled)")]:
            self.sql("ALTER TABLE scheduled ADD COLUMN markup TEXT")
        self.state = {}  # user_id -> input the bot is waiting for
        self.old_jobs = queue.Queue()
        self.old_waiting = set()
        self.warned = {}

    # ---------- basics ----------
    def sql(self, query, *args):
        with self.lock, self.db:
            return self.db.execute(query, args).fetchall()

    def api(self, method, files=None, http_timeout=60, **params):
        if files:
            boundary = uuid.uuid4().hex
            body = b""
            for k, v in params.items():
                body += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
            for k, (fname, data) in files.items():
                body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{fname}"\r\n'
                         "Content-Type: application/octet-stream\r\n\r\n").encode() + data + b"\r\n"
            body += f"--{boundary}--\r\n".encode()
            ctype = f"multipart/form-data; boundary={boundary}"
        else:
            body, ctype = json.dumps(params).encode(), "application/json"
        for attempt in range(5):
            req = urllib.request.Request(self.url + method, body, {"Content-Type": ctype})
            try:
                with urllib.request.urlopen(req, timeout=http_timeout) as r:
                    res = json.load(r)
            except urllib.error.HTTPError as e:
                try:
                    res = json.load(e)
                except ValueError:
                    res = {"ok": False, "error_code": e.code, "description": str(e)}
            except urllib.error.URLError:
                safe = method.startswith(("get", "approve", "decline", "answer", "deleteWebhook"))
                if safe and attempt < 2:
                    time.sleep(1)
                    continue
                raise
            if res.get("ok"):
                return res["result"]
            wait = res.get("parameters", {}).get("retry_after")
            if wait is not None and attempt < 4:
                log.warning("rate limit, waiting %ss", wait)
                time.sleep(wait + 0.5)
                continue
            raise ApiError(res.get("error_code"), res.get("description", "unknown error"))

    def send(self, chat_id, text):
        for i in range(0, len(text), 4000):
            try:
                self.api("sendMessage", chat_id=chat_id, text=text[i:i + 4000])
            except Exception as e:
                log.warning("send failed: %s", e)

    def allowed(self, user_id):
        return user_id == self.owner or bool(self.sql("SELECT 1 FROM admins WHERE id=?", user_id))

    # ---------- permissions ----------
    def can_use(self, uid, cid):
        """Owner: every channel. Admin: only their own."""
        return uid == self.owner or bool(self.allowed(uid) and self.sql(
            "SELECT 1 FROM access WHERE admin_id=? AND chat_id=?", uid, cid))

    def can_manage(self, uid, cid):
        """Approve / disable / remove: owner, or the admin who added the channel."""
        if uid == self.owner:
            return True
        return bool(self.allowed(uid) and not self.sql("SELECT 1 FROM blocked WHERE chat_id=?", cid)
                    and self.sql("SELECT 1 FROM access WHERE admin_id=? AND chat_id=? AND added=1", uid, cid))

    def visible(self, uid, approved_only=False):
        rows = self.sql("SELECT * FROM channels ORDER BY approved, title")
        return [c for c in rows if self.can_use(uid, c["id"]) and (c["approved"] or not approved_only)]

    def forget(self, cid):
        for table, column in (("channels", "id"), ("scheduled", "chat_id"), ("access", "chat_id")):
            self.sql(f"DELETE FROM {table} WHERE {column}=?", cid)

    # ---------- updates ----------
    def handle(self, update):
        if "chat_join_request" in update:
            self.on_join(update["chat_join_request"])
        elif "my_chat_member" in update:
            self.on_membership(update["my_chat_member"])
        elif "callback_query" in update:
            self.on_callback(update["callback_query"])
        elif "message" in update:
            self.on_message(update["message"])

    def save_channel(self, chat):
        self.sql("INSERT INTO channels(id,title,username) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE "
                 "SET title=excluded.title, username=excluded.username",
                 chat["id"], chat.get("title", ""), (chat.get("username") or "").lower())

    def on_membership(self, m):
        chat, status = m["chat"], m["new_chat_member"]["status"]
        if chat["type"] == "private":
            return
        if status in ("left", "kicked"):
            self.forget(chat["id"])
        elif status == "administrator":
            self.register(chat, m.get("from"), m["new_chat_member"].get("can_invite_users"))

    def register(self, chat, who=None, can_invite=True):
        known = self.sql("SELECT approved FROM channels WHERE id=?", chat["id"])
        self.save_channel(chat)
        if known:
            if can_invite:
                self.auto_old(chat["id"])
            return
        adder = f"\nযোগ করেছেন: {who.get('first_name', '')} ({who['id']})" if who else ""
        warn = "" if can_invite else "\n⚠️ Invite Users অনুমতি দেওয়া নেই।"
        targets = [self.owner]
        if who and who["id"] != self.owner and self.allowed(who["id"]):
            self.sql("INSERT OR REPLACE INTO access VALUES(?,?,1)", who["id"], chat["id"])
            if not self.sql("SELECT 1 FROM blocked WHERE chat_id=?", chat["id"]):
                targets.append(who["id"])
        for target in targets:
            try:
                self.api("sendMessage", chat_id=target,
                         text=f"🆕 নতুন চ্যানেল: {chat.get('title')}\n{chat['id']}{adder}{warn}\n\nঅনুমোদন দেবেন?",
                         reply_markup={"inline_keyboard": [[btn("✅ অনুমোদন", f"ok:{chat['id']}", "success"),
                                                            btn("❌ রিমুভ", f"rm:{chat['id']}", "danger")]]})
            except ApiError as e:
                log.warning("notify failed: %s", e)

    def on_join(self, r):
        chat, u = r["chat"], r["from"]
        if not self.sql("SELECT 1 FROM channels WHERE id=?", chat["id"]):
            try:  # the bot missed being added: list the channel now, still unapproved
                self.register(chat)
            except Exception as e:  # never lose the request because the notice failed
                log.warning("notify failed: %s", e)
        delay = self.sql("SELECT delay FROM channels WHERE id=?", chat["id"])[0]["delay"]
        name = f"{u.get('first_name', '')} {u.get('last_name', '')}".strip()
        self.sql("INSERT OR REPLACE INTO requests(chat_id,user_id,name,username,user_chat_id,date,due) "
                 "VALUES(?,?,?,?,?,?,?)", chat["id"], u["id"], name, u.get("username", ""),
                 r.get("user_chat_id"), r["date"], time.time() + delay)

    # ---------- approval queue ----------
    def decide(self, row, approve):
        key = (row["chat_id"], row["user_id"])
        try:
            self.api("approveChatJoinRequest" if approve else "declineChatJoinRequest",
                     chat_id=key[0], user_id=key[1])
            status = "approved" if approve else "declined"
        except ApiError as e:
            d = e.desc.upper()
            if "HIDE_REQUESTER_MISSING" in d or "ALREADY_PARTICIPANT" in d:
                status = "gone"
            elif "CHANNELS_TOO_MUCH" in d or "DEACTIVATED" in d or "USER_ID_INVALID" in d:
                status = "failed"
            else:  # e.g. missing admin right: keep it and retry later
                self.sql("UPDATE requests SET due=? WHERE chat_id=? AND user_id=?", time.time() + 300, *key)
                if time.time() - self.warned.get(key[0], 0) > 3600:
                    self.warned[key[0]] = time.time()
                    self.send(self.owner, f"⚠️ {key[0]}: অ্যাকসেপ্ট করা যাচ্ছে না: {e.desc}")
                return False
        self.sql("UPDATE requests SET status=? WHERE chat_id=? AND user_id=?", status, *key)
        return True

    def process_queue(self, limit=25):
        rows = self.sql("SELECT r.*, c.filter, c.welcome, c.title FROM requests r JOIN channels c "
                        "ON c.id=r.chat_id WHERE r.status='pending' AND c.approved=1 AND (c.auto=1 OR r.forced>0) AND r.due<=? "
                        "ORDER BY r.due LIMIT ?", time.time(), limit)
        for row in rows:
            approve = row["forced"] != 2 and not (row["filter"] and not row["username"])
            # the bot may DM a requester only for ~5 minutes and before the request is processed
            if (approve and row["welcome"] and row["user_chat_id"] and not row["welcomed"]
                    and time.time() - row["date"] < 290):
                text = row["welcome"].replace("{name}", row["name"]).replace("{channel}", row["title"])
                self.send(row["user_chat_id"], text)
                self.sql("UPDATE requests SET welcomed=1 WHERE chat_id=? AND user_id=?",
                         row["chat_id"], row["user_id"])
            try:
                self.decide(row, approve)
            except Exception as e:  # network trouble: stays pending
                log.warning("approve error: %s", e)
                self.sql("UPDATE requests SET due=? WHERE chat_id=? AND user_id=?",
                         time.time() + 30, row["chat_id"], row["user_id"])
        return len(rows)

    def run_scheduled(self):
        for row in self.sql("SELECT * FROM scheduled WHERE at<=?", time.time()):
            if not self.can_use(row["from_chat"], row["chat_id"]):
                self.sql("DELETE FROM scheduled WHERE id=?", row["id"])
                continue
            try:
                self.send_post(row["chat_id"], row["from_chat"], row["msg_id"], json.loads(row["markup"] or "null"))
            except urllib.error.URLError:  # no internet: nothing was sent, retry later
                self.sql("UPDATE scheduled SET at=? WHERE id=?", time.time() + 60, row["id"])
                continue
            except Exception as e:
                self.send(self.owner, f"⚠️ শিডিউল পোস্ট #{row['id']} ব্যর্থ: {e}")
            self.sql("DELETE FROM scheduled WHERE id=?", row["id"])

    # ---------- account login (owner only) ----------
    def get(self, key):
        rows = self.sql("SELECT value FROM settings WHERE key=?", key)
        return rows[0]["value"] if rows else ""

    def put(self, key, value):
        self.sql("INSERT OR REPLACE INTO settings VALUES(?,?)", key, value)

    def creds(self):
        return self.get("session"), self.get("api_id"), self.get("api_hash")

    def login_panel(self, me, uid):
        if uid != self.owner:
            return self.say(me, "⛔ শুধু ওনার পারবেন।")
        if self.get("session"):
            return self.say(me, "✅ অ্যাকাউন্ট লগইন আছে। পুরোনো রিকোয়েস্ট অ্যাকসেপ্ট চালু।",
                            [[btn("🚪 লগআউট", "logout", "danger")]])
        self.say(me, "🔐 পুরোনো রিকোয়েস্ট অ্যাকসেপ্ট করতে আপনার টেলিগ্রাম অ্যাকাউন্ট লগইন লাগে।\n"
                     "যে অ্যাকাউন্ট চ্যানেলের অ্যাডমিন, সেটি দিন।", [[btn("🔐 লগইন শুরু", "login", "success")]])

    def keypad(self, me, prefix=""):
        rows = [[btn(d, f"key:{d}", "primary") for d in line] for line in ("123", "456", "789")]
        rows.append([btn("⌫", "key:x", "danger"), btn("0", "key:0", "primary"), btn("✅", "key:ok", "success")])
        rows.append([btn("✖️ বাতিল", "cancel", "danger")])
        self.say(me, prefix + "৪/৪: টেলিগ্রাম অ্যাপে আসা কোডটি নিচের বাটনে চেপে দিন, তারপর ✅।\n"
                     "কোডটি লিখে পাঠাবেন না, পাঠালে টেলিগ্রাম কোড বাতিল করে দেয়।", rows)

    def press_key(self, q, me, uid, key):
        st = self.state.get(uid)
        if uid != self.owner or not st or st["kind"] != "code":
            return self.say(me, "লগইনের সময় শেষ। আবার 🔐 লগইন চাপুন।")
        if key == "x":
            st["code"] = st["code"][:-1]
        elif key.isdecimal():
            st["code"] = (st["code"] + key)[:8]
        elif len(st["code"]) >= 4:
            del self.state[uid]
            try:
                session, need_password = tg_login.sign_in(
                    st["api_id"], st["api_hash"], st["session"], st["phone"], st["code"], st["hash"])
            except tg_login.LoginError as e:
                return self.say(me, f"❌ {e}\nআবার 🔐 লগইন চাপুন।")
            if need_password:
                self.state[uid] = {**st, "kind": "password", "session": session}
                return self.say(me, "🔑 Two-step পাসওয়ার্ড পাঠান। আমি মেসেজটি মুছে দেব।",
                                [[btn("✖️ বাতিল", "cancel", "danger")]])
            return self.finish_login(me, session, st)
        try:  # show only how many digits were entered
            self.api("answerCallbackQuery", callback_query_id=q["id"], text="কোড: " + "•" * len(st["code"]))
        except ApiError:
            pass

    def finish_login(self, me, session, st):
        for key, value in (("api_id", st["api_id"]), ("api_hash", st["api_hash"]), ("session", session)):
            self.put(key, value)
        self.say(me, "✅ লগইন সফল! পুরোনো রিকোয়েস্ট অ্যাকসেপ্ট শুরু হচ্ছে।")
        for c in self.visible(self.owner, approved_only=True):
            self.auto_old(c["id"])

    def login_input(self, msg, uid, st, text):
        me, kind = msg["chat"]["id"], st["kind"]
        if kind != "api_id":  # remove secrets from the chat
            try:
                self.api("deleteMessage", chat_id=me, message_id=msg["message_id"])
            except ApiError as e:
                log.warning("could not delete a secret message: %s", e.desc)
        cancel = [[btn("✖️ বাতিল", "cancel", "danger")]]
        if kind == "api_id":
            if not text.isdecimal():
                return self.say(me, "API_ID শুধু সংখ্যা হবে।", cancel)
            st.update(kind="api_hash", api_id=text)
        elif kind == "api_hash":
            if not re.fullmatch(r"[0-9a-fA-F]{32}", text):
                return self.say(me, "API_HASH ৩২ অক্ষরের হয়। আবার পাঠান।", cancel)
            st.update(kind="phone", api_hash=text)
        elif kind == "phone":
            phone = re.sub(r"[\s-]", "", text)
            if not re.fullmatch(r"\+\d{8,15}", phone):
                return self.say(me, "+880 সহ পুরো নম্বর দিন।", cancel)
            del self.state[uid]
            try:
                session, code_hash = tg_login.send_code(st["api_id"], st["api_hash"], phone)
            except tg_login.LoginError as e:
                return self.say(me, f"❌ {e}")
            self.state[uid] = {**st, "kind": "code", "phone": phone, "session": session,
                               "hash": code_hash, "code": ""}
            return self.keypad(me)
        elif kind == "code":
            del self.state[uid]
            return self.say(me, "⚠️ কোড লিখে পাঠানোয় সেটি বাতিল হতে পারে। আবার 🔐 লগইন করে বাটনে চেপে দিন।")
        else:  # password
            try:
                session = tg_login.check_password(st["api_id"], st["api_hash"], st["session"],
                                                  msg.get("text", ""))
            except tg_login.LoginError as e:
                return self.say(me, f"❌ {e} আবার পাসওয়ার্ড পাঠান।", cancel)
            del self.state[uid]
            return self.finish_login(me, session, st)
        self.ask_again(me, st["kind"])

    def ask_again(self, me, kind):
        self.say(me, PROMPTS[kind], [[btn("✖️ বাতিল", "cancel", "danger")]])

    def logout(self, me):
        session, api_id, api_hash = self.creds()
        note = ""
        if session:
            try:
                tg_login.log_out(api_id, api_hash, session)
            except tg_login.LoginError as e:
                note = f"\n⚠️ {e}\nটেলিগ্রাম Settings → Devices থেকে সেশনটি বন্ধ করুন।"
        self.sql("DELETE FROM settings WHERE key IN ('session','api_id','api_hash')")
        self.say(me, "🚪 লগআউট হলো।" + note)

    # ---------- backup (free hosts wipe the disk on every restart) ----------
    TABLES = ("channels", "admins", "access", "blocked", "scheduled", "settings")

    def snapshot(self):
        return {t: [dict(r) for r in self.sql(f"SELECT * FROM {t} ORDER BY rowid")
                    if not (t == "settings" and r["key"] == "backup_msg")] for t in self.TABLES}

    def save_backup(self):
        data = self.snapshot()
        if not any(data.values()):
            return
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        if digest == self.backup_hash:
            return
        files = {"f": ("backup.bin", backup.seal(self.secret, data))}
        old = self.get("backup_msg")
        if old:
            try:  # replace the pinned file in place: no chat spam
                self.api("editMessageMedia", chat_id=self.owner, message_id=int(old), files=files,
                         media=json.dumps({"type": "document", "media": "attach://f"}))
                self.backup_hash = digest
                return
            except ApiError as e:
                log.warning("backup edit failed, sending a new one: %s", e.desc)
        sent = self.api("sendDocument", chat_id=self.owner, disable_notification="true",
                        caption="🔒 বটের ব্যাকআপ। মুছবেন না, unpin করবেন না।",
                        files={"document": files["f"]})
        self.api("pinChatMessage", chat_id=self.owner, message_id=sent["message_id"], disable_notification=True)
        self.put("backup_msg", str(sent["message_id"]))
        self.backup_hash = digest

    def restore_backup(self):
        """Fills an empty database from the pinned backup. Raises if that is not safe."""
        if any(self.sql(f"SELECT 1 FROM {t} LIMIT 1") for t in self.TABLES):
            return
        pinned = self.api("getChat", chat_id=self.owner).get("pinned_message") or {}
        doc = pinned.get("document") or {}
        if doc.get("file_name") != "backup.bin":
            return
        path = self.api("getFile", file_id=doc["file_id"])["file_path"]
        url = self.url.replace("/bot", "/file/bot", 1) + path
        with urllib.request.urlopen(url, timeout=60) as r:
            data = backup.open_sealed(self.secret, r.read())
        for table in self.TABLES:
            known = [c["name"] for c in self.sql(f"PRAGMA table_info({table})")]
            for row in data.get(table, []):
                cols = [c for c in row if c in known]
                self.sql(f"INSERT OR REPLACE INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                         *[row[c] for c in cols])
        self.put("backup_msg", str(pinned["message_id"]))
        log.info("ব্যাকআপ থেকে তথ্য ফিরিয়ে আনা হলো।")

    def start_backup(self):
        """Restore first; never overwrite a backup that could not be read."""
        if not self.secret:
            return log.warning("SECRET_KEY নেই: ব্যাকআপ বন্ধ।")
        while True:
            try:
                self.restore_backup()
                break
            except ValueError as e:
                log.error("ব্যাকআপ পড়া গেল না: %s", e)
                self.send(self.owner, "❌ ব্যাকআপ খোলা যাচ্ছে না। SECRET_KEY আগেরটি দিন। ততক্ষণ নতুন ব্যাকআপ বন্ধ।")
                return
            except ApiError as e:
                log.warning("ব্যাকআপের জন্য বটে /start দিন: %s", e.desc)
            except Exception as e:
                log.warning("restore failed, retrying: %s", e)
            time.sleep(10)

        def loop():
            while True:
                try:
                    self.save_backup()
                except Exception as e:
                    log.warning("backup failed: %s", e)
                    time.sleep(30)
                time.sleep(10)

        threading.Thread(target=loop, daemon=True).start()

    # ---------- old pending requests (needs user session) ----------
    def auto_old(self, chat_id):
        if self.sql("SELECT 1 FROM channels WHERE id=? AND approved=1 AND auto=1 AND delay=0", chat_id):
            self.queue_old(chat_id, None)

    def queue_old(self, chat_id, reply_to):
        if not old_requests.ready(*self.creds()):
            if reply_to:
                self.send(reply_to, "⚠️ আগে ওনারকে 🔐 লগইন করতে হবে।")
            return
        if chat_id not in self.old_waiting:
            self.old_waiting.add(chat_id)
            self.old_jobs.put((chat_id, reply_to))

    def run_old_job(self, chat_id, reply_to):
        try:
            rows = self.sql("SELECT * FROM channels WHERE id=? AND approved=1", chat_id)
            if not rows:
                return
            done, left = old_requests.approve_old(
                *self.creds(), chat_id, bool(rows[0]["filter"]))
            if reply_to or done:
                self.send(reply_to or self.owner,
                          f"✅ {rows[0]['title']}: পুরোনো {done} জন অ্যাকসেপ্ট, বাকি {left} জন।")
        except Exception as e:
            log.warning("old requests failed for %s: %s", chat_id, e)
            if reply_to:
                self.send(reply_to, f"❌ পুরোনো রিকোয়েস্টে সমস্যা: {e}")
        finally:
            self.old_waiting.discard(chat_id)

    # ---------- posts ----------
    def send_post(self, cid, from_chat, msg_id, buttons=None):
        extra = {"reply_markup": {"inline_keyboard": buttons}} if buttons else {}
        self.api("copyMessage", chat_id=cid, from_chat_id=from_chat, message_id=msg_id, **extra)

    def ask_buttons(self, me):
        self.say(me, BUTTON_HELP, [[btn("➡️ বাটন ছাড়া", "nobtn", "success")],
                                   [btn("✖️ বাতিল", "cancel", "danger")]])

    def finish_buttons(self, me, uid, buttons):
        st = self.state.get(uid)
        if not st or st["kind"] != "buttons":
            return self.say(me, "এই অনুরোধটি আর নেই। আবার শুরু করুন।")
        if st["then"] == "schedule":
            st.update(kind="minutes", buttons=buttons)
            return self.say(me, "কত মিনিট পরে পোস্ট হবে? শুধু সংখ্যা পাঠান।",
                            [[btn("✖️ বাতিল", "cancel", "danger")]])
        del self.state[uid]  # first, so a double tap cannot post twice
        msg = {"chat": {"id": me}, "reply_to_message": st["source"], "buttons": buttons}
        self.run_command("post", [st["cid"]], f"/post {st['cid']}", msg, uid)

    # ---------- commands ----------
    def on_message(self, msg):
        uid = msg.get("from", {}).get("id")
        text = msg.get("text", "")
        if msg["chat"]["type"] != "private" or not self.allowed(uid):
            return  # strangers get no reply at all
        me = msg["chat"]["id"]
        is_button = any(text == label for row in KEYBOARD for label, _ in row)
        try:
            if is_button:
                self.state.pop(uid, None)
                self.button(me, uid, text)
            elif text.startswith("/") and self.state.get(uid, {}).get("kind") != "password":
                self.state.pop(uid, None)
                parts = text.split()
                self.run_command(parts[0][1:].split("@")[0].lower(), parts[1:], text, msg, uid)
            elif uid in self.state:
                self.on_input(msg, uid)
            else:
                self.say(me, "নিচের বাটন থেকে বেছে নিন।", reply_markup=self.keyboard(uid))
        except Exception as e:
            log.exception("message failed")
            self.send(me, f"❌ সমস্যা: {e}")

    def run_command(self, cmd, args, text, msg, uid):
        try:
            reply = self.command(cmd, args, text, msg, uid)
        except (IndexError, ValueError):
            reply = "❌ ভুল ফরম্যাট। /help দেখুন।"
        except ApiError as e:
            reply = f"❌ টেলিগ্রাম: {e.desc}"
            if "member list is inaccessible" in e.desc:
                reply = "❌ বট এই চ্যানেলে অ্যাডমিন নয়। আগে অ্যাডমিন করুন।"
        except Exception as e:
            log.exception("command failed")
            reply = f"❌ সমস্যা: {e}"
        if reply:
            self.send(msg["chat"]["id"], reply)
        return reply

    def say(self, chat_id, text, rows=None, **extra):
        if rows:
            extra["reply_markup"] = {"inline_keyboard": rows}
        self.api("sendMessage", chat_id=chat_id, text=text[:4000], **extra)

    def keyboard(self, user_id):
        rows = [[{"text": text, "style": style} for text, style in row
                 if text not in ("👮 অ্যাডমিন", "🔐 লগইন") or user_id == self.owner] for row in KEYBOARD]
        return {"keyboard": rows, "resize_keyboard": True, "is_persistent": True}

    def approve_channel(self, cid):
        self.sql("UPDATE channels SET approved=1 WHERE id=?", cid)
        self.auto_old(cid)

    def channel_card(self, me, uid, cid):
        rows = self.sql("SELECT * FROM channels WHERE id=?", cid)
        if not rows or not self.can_use(uid, cid):
            return self.say(me, "চ্যানেলটি আপনার লিস্টে নেই।")
        c = rows[0]
        waiting = self.sql("SELECT COUNT(*) n FROM requests WHERE chat_id=? AND status='pending'", cid)[0]["n"]
        toggle = btn("⛔ বন্ধ করুন", f"no:{cid}", "danger") if c["approved"] else btn("✅ অনুমোদন", f"ok:{cid}", "success")
        self.say(me, f"📢 {c['title']}\n{cid}\nঅনুমোদন: {'হ্যাঁ' if c['approved'] else 'না'}\n"
                     f"অটো: {'চালু' if c['auto'] else 'বন্ধ'} | দেরি: {c['delay']}s | ফিল্টার: {'চালু' if c['filter'] else 'বন্ধ'}\n"
                     f"অপেক্ষমাণ রিকোয়েস্ট: {waiting}",
                 [[toggle, btn("🗑 রিমুভ", f"rm:{cid}", "danger")]] if self.can_manage(uid, cid) else None)

    def access_panel(self, me, admin_id):
        """Owner only: choose which channels one admin can use."""
        if not self.sql("SELECT 1 FROM admins WHERE id=?", admin_id):
            return self.say(me, "এই আইডি অ্যাডমিন নয়।")
        rows = [[btn(f"{'✅' if self.can_use(admin_id, c['id']) else '⬜'} {c['title']}",
                     f"grant:{admin_id}:{c['id']}")] for c in self.visible(self.owner)[:90]]
        self.say(me, f"👤 অ্যাডমিন {admin_id}\n✅ দেওয়া চ্যানেলগুলোই শুধু সে দেখতে পাবে। বদলাতে চাপুন।"
                 if rows else "এখনো কোনো চ্যানেল নেই।", rows)

    def button(self, me, uid, text):
        if text == "❓ হেল্প":
            self.say(me, HELP, reply_markup=self.keyboard(uid))
        elif text == "📊 পরিসংখ্যান":
            self.run_command("stats", [], "/stats", {"chat": {"id": me}}, uid)
        elif text == "➕ চ্যানেল যোগ":
            self.ask(me, uid, "addchannel")
        elif text == "🔐 লগইন":
            self.login_panel(me, uid)
        elif text == "👮 অ্যাডমিন":
            self.admin_panel(me, uid)
        elif text == "📢 চ্যানেল লিস্ট":
            rows = self.visible(uid)[:90]
            if not rows:
                return self.say(me, "লিস্ট খালি। বটকে চ্যানেলের অ্যাডমিন করুন, অথবা ➕ চ্যানেল যোগ চাপুন।")
            self.say(me, "📢 চ্যানেল লিস্ট\n✅ = অনুমোদিত, ⏳ = বাকি", [
                [btn(f"{'✅' if c['approved'] else '⏳'} {c['title']}", f"view:{c['id']}")] for c in rows])
        else:
            action = PICK[text]
            rows = self.visible(uid, approved_only=True)[:90]
            if not rows:
                return self.say(me, "কোনো অনুমোদিত চ্যানেল নেই। আগে 📢 চ্যানেল লিস্ট থেকে অনুমোদন দিন।")
            buttons = [[btn(c["title"] or str(c["id"]), f"pick:{action}:{c['id']}", "primary")] for c in rows]
            if action == "post":
                buttons.append([btn("📣 সব চ্যানেলে", "pick:post:all", "success")])
            self.say(me, f"{text}\nচ্যানেল বেছে নিন:", buttons)

    def admin_panel(self, me, uid):
        if uid != self.owner:
            return self.say(me, "⛔ শুধু ওনার পারবেন।")
        ids = [r["id"] for r in self.sql("SELECT id FROM admins")]
        self.say(me, "👮 অ্যাডমিন\n" + ("⚙️ = চ্যানেল দিন বা সরান, 🗑 = অ্যাডমিন বাদ" if ids else "কেউ নেই।"),
                 [[btn(f"⚙️ {i}", f"access:{i}", "primary"), btn(f"🗑 {i}", f"deladmin:{i}", "danger")] for i in ids] +
                 [[btn("➕ অ্যাডমিন যোগ", "addadmin", "success")]])

    def ask(self, me, uid, kind, cid=None):
        self.state[uid] = {"kind": kind, "cid": cid}
        self.say(me, PROMPTS[kind], [[btn("✖️ বাতিল", "cancel", "danger")]])

    def menu(self, me, uid, action, cid):
        """A channel was picked for an action."""
        if action in ("post", "schedule"):
            return self.ask(me, uid, action, cid)
        if action == "old":
            return self.run_command("old", [cid], f"/old {cid}", {"chat": {"id": me}}, uid)
        c = self.channel(cid, uid)
        run = lambda label, cmd, arg="", style="primary": btn(label, f"do:{cmd}:{cid}:{arg}", style)
        inp = lambda label, kind, style="primary": btn(label, f"ask:{kind}:{cid}", style)
        if action == "auto":
            text = f"অটো অ্যাকসেপ্ট এখন: {'চালু' if c['auto'] else 'বন্ধ'}"
            rows = [[run("✅ চালু", "auto", "on", "success"), run("⛔ বন্ধ", "auto", "off", "danger")]]
        elif action == "approveall":
            text, rows = "অপেক্ষমাণ সবাইকে অ্যাকসেপ্ট করবেন?", [[run("✅ হ্যাঁ", "approveall", "", "success")]]
        elif action == "declineall":
            text, rows = "⚠️ সব রিকোয়েস্ট বাতিল করবেন? ফেরানো যাবে না।", [[run("❌ হ্যাঁ, বাতিল", "declineall", "confirm", "danger")]]
        elif action == "welcome":
            text = f"এখনকার মেসেজ:\n{c['welcome'] or 'নেই'}"
            rows = [[inp("✏️ নতুন মেসেজ", "welcome", "success"), run("⛔ বন্ধ", "welcome", "off", "danger")]]
        elif action == "delay":
            text = f"দেরি: {c['delay']} সেকেন্ড | ফিল্টার: {'চালু' if c['filter'] else 'বন্ধ'}"
            rows = [[run("সাথে সাথে", "delay", "0"), run("৩০ সে.", "delay", "30")],
                    [run("১ মিনিট", "delay", "60"), run("৫ মিনিট", "delay", "300")],
                    [run("ফিল্টার চালু", "filter", "on", "success"), run("ফিল্টার বন্ধ", "filter", "off", "danger")]]
        elif action == "manage":
            text = f"🛠 {c['title']}"
            rows = [[run("ℹ️ তথ্য", "info"), run("🔗 লিংক", "link")],
                    [run("📄 CSV", "export"), inp("✏️ নাম", "title")],
                    [inp("📃 বিবরণ", "desc"), inp("📌 Pin", "pin")],
                    [inp("📍 Unpin", "unpin"), inp("🗑 Delete", "delete", "danger")]]
        else:
            text, rows = "ব্যান / আনব্যান", [[inp("🚫 ব্যান", "ban", "danger"), inp("✅ আনব্যান", "unban", "success")]]
        self.say(me, text, rows)

    def on_callback(self, q):
        uid, msg = q["from"]["id"], q.get("message")
        if not self.allowed(uid) or not msg or msg["chat"]["type"] != "private":
            return
        me = msg["chat"]["id"]
        if not q["data"].startswith("key:"):  # keypad presses are answered with the digit count
            try:
                self.api("answerCallbackQuery", callback_query_id=q["id"])
            except ApiError:
                pass  # an old button: still carry out the action
        try:
            kind, _, rest = q["data"].partition(":")
            if kind == "key":
                return self.press_key(q, me, uid, rest)
            if kind == "nobtn":
                return self.finish_buttons(me, uid, None)
            self.state.pop(uid, None)
            if kind == "cancel":
                self.say(me, "বাতিল হলো।")
            elif kind == "login" and uid == self.owner:
                if not tg_login.available():
                    return self.say(me, "❌ telethon ইনস্টল নেই: pip install telethon")
                self.ask(me, uid, "api_id")
            elif kind == "logout" and uid == self.owner:
                self.logout(me)
            elif kind == "view":
                self.channel_card(me, uid, int(rest))
            elif kind in ("ok", "no", "rm"):
                cid = int(rest)
                if not self.sql("SELECT 1 FROM channels WHERE id=?", cid):
                    return self.say(me, "চ্যানেলটি আর লিস্টে নেই।")
                if not self.can_manage(uid, cid):
                    return self.say(me, "⛔ এই কাজ শুধু ওনার পারবেন।")
                if kind == "ok":
                    self.sql("DELETE FROM blocked WHERE chat_id=?", cid)
                    self.approve_channel(cid)
                    return self.channel_card(me, uid, cid)
                if uid == self.owner:  # the owner's "off" cannot be undone by an admin
                    self.sql("INSERT OR IGNORE INTO blocked VALUES(?)", cid)
                if kind == "no":
                    self.sql("UPDATE channels SET approved=0 WHERE id=?", cid)
                    self.sql("DELETE FROM scheduled WHERE chat_id=?", cid)
                    self.channel_card(me, uid, cid)
                else:
                    try:
                        self.api("leaveChat", chat_id=cid)
                    except ApiError as e:
                        log.warning("leave failed: %s", e)
                    self.forget(cid)
                    self.say(me, "🗑 চ্যানেল রিমুভ হলো।")
            elif kind == "access" and uid == self.owner:
                self.access_panel(me, int(rest))
            elif kind == "grant" and uid == self.owner:
                admin_id, cid = map(int, rest.split(":"))
                if self.can_use(admin_id, cid):
                    self.sql("DELETE FROM access WHERE admin_id=? AND chat_id=?", admin_id, cid)
                    self.sql("DELETE FROM scheduled WHERE from_chat=? AND chat_id=?", admin_id, cid)
                elif self.allowed(admin_id):
                    self.sql("INSERT OR REPLACE INTO access VALUES(?,?,0)", admin_id, cid)
                self.access_panel(me, admin_id)
            elif kind == "pick":
                action, cid = rest.split(":")
                self.menu(me, uid, action, cid)
            elif kind == "do":
                cmd, cid, arg = rest.split(":")
                args = [cid] + ([arg] if arg else [])
                self.run_command(cmd, args, " ".join(["/" + cmd] + args), {"chat": {"id": me}}, uid)
            elif kind == "ask":
                action, cid = rest.split(":")
                self.channel(cid, uid)
                self.ask(me, uid, action, cid)
            elif kind == "addadmin" and uid == self.owner:
                self.ask(me, uid, "addadmin")
            elif kind == "deladmin" and uid == self.owner:
                self.run_command("deladmin", [rest], f"/deladmin {rest}", {"chat": {"id": me}}, uid)
        except ApiError as e:
            self.send(me, f"❌ {e.desc}")
        except Exception as e:
            log.exception("button failed")
            self.send(me, f"❌ সমস্যা: {e}")

    def on_input(self, msg, uid):
        """The person answered a question the bot asked."""
        me, text = msg["chat"]["id"], msg.get("text", "").strip()
        st = self.state[uid]
        kind, cid = st["kind"], st["cid"]
        if kind in ("api_id", "api_hash", "phone", "code", "password"):
            return self.login_input(msg, uid, st, text)
        def retry(why):
            self.say(me, why, [[btn("✖️ বাতিল", "cancel", "danger")]])
        if kind in ("post", "schedule"):
            st.update(kind="buttons", then=kind, source=msg)
            return self.ask_buttons(me)
        elif kind == "buttons":
            buttons = parse_buttons(text)
            if not buttons:
                self.say(me, "❌ লেখার ধরন ঠিক হয়নি।")
                return self.ask_buttons(me)
            return self.finish_buttons(me, uid, buttons)
        elif kind == "minutes":
            if not text.isdecimal() or not 0 < int(text) <= 525600:
                return retry("শুধু মিনিটের সংখ্যা পাঠান, যেমন 30")
            del self.state[uid]
            self.channel(cid, uid)
            buttons = st.get("buttons")
            self.sql("INSERT INTO scheduled(chat_id,from_chat,msg_id,at,markup) VALUES(?,?,?,?,?)",
                     int(cid), me, st["source"]["message_id"], time.time() + int(text) * 60,
                     json.dumps(buttons, ensure_ascii=False) if buttons else None)
            return self.say(me, f"✅ {text} মিনিট পরে পোস্ট হবে। মূল মেসেজটি মুছবেন না।")
        elif kind == "addchannel":
            origin = msg.get("forward_origin", {}).get("chat")
            ref = str(origin["id"]) if origin else text
            if not (ref.startswith("@") or (ref.startswith("-100") and ref[1:].isdecimal())):
                return retry("@username, -100 দিয়ে শুরু আইডি, অথবা চ্যানেলের পোস্ট forward করুন।")
            cmd, args, full = "addchannel", [ref], f"/addchannel {ref}"
        elif not text:
            return retry("লেখা পাঠান।")
        elif kind == "addadmin":
            if not text.isdecimal():
                return retry("শুধু সংখ্যার আইডি পাঠান।")
            cmd, args, full = "addadmin", [text], f"/addadmin {text}"
        else:
            if kind in ("pin", "unpin", "delete"):
                text = text.rstrip("/").split("/")[-1].split("?")[0]
            if kind in ("pin", "unpin", "delete", "ban", "unban") and not text.isdecimal():
                return retry("সঠিক সংখ্যা বা লিংক পাঠান।")
            cmd, args, full = kind, [cid] + text.split(), f"/{kind} {cid} {text}"
        del self.state[uid]
        reply = self.run_command(cmd, args, full, msg, uid)
        if not reply and cmd != "export":
            self.say(me, "✅ সম্পন্ন।")

    def channel(self, ref, uid):
        if ref.startswith("@"):
            rows = self.sql("SELECT * FROM channels WHERE username=?", ref[1:].lower())
        else:
            rows = self.sql("SELECT * FROM channels WHERE id=?", int(ref))
        if not rows or not self.can_use(uid, rows[0]["id"]):  # same answer: do not reveal others' channels
            raise ApiError(400, "এই চ্যানেল তালিকায় নেই। /channels দেখুন।")
        if not rows[0]["approved"]:
            raise ApiError(400, "চ্যানেলটি এখনো অনুমোদিত নয়।")
        return rows[0]

    def setting(self, cid, column, value):  # column is always a literal from this file
        self.sql(f"UPDATE channels SET {column}=? WHERE id=?", value, cid)

    def command(self, cmd, a, text, msg, uid):
        me = msg["chat"]["id"]
        if cmd in ("start", "help", "menu"):
            self.api("sendMessage", chat_id=me, reply_markup=self.keyboard(uid),
                     text="👋 চ্যানেল ম্যানেজার বটে স্বাগতম!\nনিচের বাটন থেকে বেছে নিন। সব নিয়ম দেখতে ❓ হেল্প চাপুন।")
            return None
        if cmd in ("addadmin", "deladmin", "admins"):
            if uid != self.owner:
                return "⛔ শুধু ওনার পারবেন।"
            if cmd == "admins":
                ids = [str(r["id"]) for r in self.sql("SELECT id FROM admins")]
                return "অ্যাডমিন: " + (", ".join(ids) or "কেউ নেই")
            target = int(a[0])
            if cmd == "addadmin":
                if target == self.owner:
                    return "আপনি নিজেই ওনার।"
                self.sql("INSERT OR IGNORE INTO admins VALUES(?)", target)
                self.send(me, f"✅ অ্যাডমিন যোগ হলো: {target}")
                self.access_panel(me, target)
                return None
            self.sql("DELETE FROM admins WHERE id=?", target)
            self.sql("DELETE FROM access WHERE admin_id=?", target)
            self.sql("DELETE FROM scheduled WHERE from_chat=?", target)
            self.state.pop(target, None)
            return f"✅ অনুমতি বাতিল: {target}"
        if cmd == "channels":
            rows = self.visible(uid)
            return "\n\n".join(
                f"{c['title']} {'✅' if c['approved'] else '⏳ অনুমোদন বাকি'}\n{c['id']}\nঅটো: {'on' if c['auto'] else 'off'} | দেরি: {c['delay']}s | "
                f"ফিল্টার: {'on' if c['filter'] else 'off'} | স্বাগত: {'on' if c['welcome'] else 'off'}"
                for c in rows) or "কোনো চ্যানেল নেই। বটকে চ্যানেলের অ্যাডমিন করুন।"
        if cmd == "addchannel":
            chat = self.api("getChat", chat_id=a[0])
            bot_id = self.api("getMe")["id"]
            member = self.api("getChatMember", chat_id=chat["id"], user_id=bot_id)
            if member["status"] != "administrator":
                return "❌ আগে বটকে অ্যাডমিন করুন।"
            if uid != self.owner:
                # an admin may only claim a new channel that they really control on Telegram
                mine = self.api("getChatMember", chat_id=chat["id"], user_id=uid)
                controls = mine["status"] == "creator" or (
                    mine["status"] == "administrator" and mine.get("can_promote_members"))
                known = self.sql("SELECT 1 FROM channels WHERE id=?", chat["id"])
                if (not controls or (known and not self.can_manage(uid, chat["id"]))
                        or self.sql("SELECT 1 FROM blocked WHERE chat_id=?", chat["id"])):
                    return "⛔ এই চ্যানেল যোগ করার অনুমতি আপনার নেই। ওনারকে বলুন।"
                self.sql("INSERT OR REPLACE INTO access VALUES(?,?,1)", uid, chat["id"])
            self.sql("DELETE FROM blocked WHERE chat_id=?", chat["id"])
            self.save_channel(chat)
            self.approve_channel(chat["id"])
            return f"✅ যোগ হলো: {chat.get('title')}"
        if cmd == "stats":
            mine = self.visible(uid)
            counts = {}
            for c in mine:
                for r in self.sql("SELECT status, COUNT(*) n FROM requests WHERE chat_id=? GROUP BY status", c["id"]):
                    counts[r["status"]] = counts.get(r["status"], 0) + r["n"]
            return f"চ্যানেল: {len(mine)}\n" + "\n".join(f"{k}: {v}" for k, v in counts.items())
        if cmd == "scheduled":
            rows = [r for r in self.sql("SELECT * FROM scheduled ORDER BY at") if self.can_use(uid, r["chat_id"])]
            return "\n".join(f"#{r['id']} → {r['chat_id']}, {max(0, int((r['at'] - time.time()) / 60))} মিনিট বাকি"
                             for r in rows) or "কিছু নেই।"
        if cmd == "cancel":
            row = self.sql("SELECT chat_id FROM scheduled WHERE id=?", int(a[0]))
            if not row or not self.can_use(uid, row[0]["chat_id"]):
                return "এই নম্বর নেই।"
            self.sql("DELETE FROM scheduled WHERE id=?", int(a[0]))
            return "✅ বাতিল হলো।"
        if cmd == "post":
            src = msg.get("reply_to_message")
            if not src:
                return "যে মেসেজটি পোস্ট করবেন, তাতে reply করে কমান্ড দিন।"
            targets = self.visible(uid, approved_only=True) if a[0].lower() == "all" else [self.channel(a[0], uid)]
            ok, errors = 0, []
            for c in targets:
                try:
                    self.send_post(c["id"], me, src["message_id"], msg.get("buttons"))
                    ok += 1
                except ApiError as e:
                    errors.append(f"{c['title']}: {e.desc}")
            return "\n".join([f"✅ {ok}টি চ্যানেলে পোস্ট হলো।"] + errors)

        known = ("info auto old approveall declineall delay filter welcome export schedule pin unpin "
                 "delete link title desc ban unban").split()
        if cmd not in known:
            return "অজানা কমান্ড। /help দেখুন।"
        c = self.channel(a[0], uid)
        cid = c["id"]
        rest = text.split(maxsplit=2)[2] if len(a) > 1 else ""
        if cmd == "info":
            count = self.api("getChatMemberCount", chat_id=cid)
            m = self.api("getChatMember", chat_id=cid, user_id=self.api("getMe")["id"])
            return (f"{c['title']}\nসাবস্ক্রাইবার: {count}\nবট: {m['status']}\n"
                    f"Invite অনুমতি: {'হ্যাঁ' if m.get('can_invite_users') else 'না'}")
        if cmd in ("auto", "filter"):
            value = {"on": 1, "off": 0}.get(a[1].lower())
            if value is None:
                raise ValueError
            self.setting(cid, cmd, value)
            return f"✅ {cmd}: {a[1].lower()}"
        if cmd == "delay":
            seconds = int(a[1])
            if not 0 <= seconds <= 86400:
                return "০ থেকে ৮৬৪০০ সেকেন্ড দিন।"
            self.setting(cid, "delay", seconds)
            return f"✅ নতুন রিকোয়েস্ট {seconds} সেকেন্ড পরে অ্যাকসেপ্ট হবে।"
        if cmd == "welcome":
            if not rest:
                raise ValueError
            self.setting(cid, "welcome", "" if rest.lower() == "off" else rest)
            return "✅ সেভ হলো।"
        if cmd == "old":
            self.queue_old(cid, me)
            return "⏳ অনুরোধ নেওয়া হলো।" if cid in self.old_waiting else None
        if cmd in ("approveall", "declineall"):
            if cmd == "declineall" and a[1:] != ["confirm"]:
                return f"নিশ্চিত হলে লিখুন: /declineall {a[0]} confirm"
            n = self.sql("SELECT COUNT(*) n FROM requests WHERE chat_id=? AND status='pending'", cid)[0]["n"]
            self.sql("UPDATE requests SET forced=?, due=? WHERE chat_id=? AND status='pending'",
                     1 if cmd == "approveall" else 2, time.time(), cid)
            return f"⏳ {n} টি রিকোয়েস্ট প্রসেস হচ্ছে। ফলাফল /stats-এ দেখুন।"
        if cmd == "export":
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["user_id", "name", "username", "status", "date"])
            for r in self.sql("SELECT * FROM requests WHERE chat_id=?", cid):
                # block spreadsheet formula injection from user-chosen names
                name = "'" + r["name"] if r["name"].startswith(("=", "+", "-", "@")) else r["name"]
                w.writerow([r["user_id"], name, r["username"], r["status"], r["date"]])
            self.api("sendDocument", chat_id=me,
                     files={"document": ("requests.csv", out.getvalue().encode("utf-8-sig"))})
            return None
        if cmd == "schedule":
            src, minutes = msg.get("reply_to_message"), int(a[1])
            if not src or minutes < 1:
                return "মেসেজে reply করে দিন: /schedule <ch> <মিনিট>"
            self.sql("INSERT INTO scheduled(chat_id,from_chat,msg_id,at) VALUES(?,?,?,?)",
                     cid, me, src["message_id"], time.time() + minutes * 60)
            return f"✅ {minutes} মিনিট পরে পোস্ট হবে। মূল মেসেজটি মুছবেন না।"
        if cmd in ("pin", "unpin", "delete"):
            method = {"pin": "pinChatMessage", "unpin": "unpinChatMessage", "delete": "deleteMessage"}[cmd]
            self.api(method, chat_id=cid, message_id=int(a[1]))
        elif cmd == "link":
            return self.api("createChatInviteLink", chat_id=cid, creates_join_request=True)["invite_link"]
        elif cmd in ("title", "desc"):
            if not rest:
                raise ValueError
            if cmd == "title":
                self.api("setChatTitle", chat_id=cid, title=rest)
                self.setting(cid, "title", rest)
            else:
                self.api("setChatDescription", chat_id=cid, description=rest)
        elif cmd in ("ban", "unban"):
            extra = {"only_if_banned": True} if cmd == "unban" else {}
            self.api("banChatMember" if cmd == "ban" else "unbanChatMember",
                     chat_id=cid, user_id=int(a[1]), **extra)
        return "✅ সম্পন্ন।"

    # ---------- run ----------
    def worker(self):
        while True:
            try:
                self.run_scheduled()
                if not self.process_queue():
                    time.sleep(1)
            except Exception:
                log.exception("worker error")
                time.sleep(5)

    def old_worker(self):
        next_sweep = 0
        while True:
            try:
                if self.sweep_seconds and time.time() >= next_sweep:
                    next_sweep = time.time() + self.sweep_seconds
                    for c in self.sql("SELECT id FROM channels WHERE approved=1 AND auto=1 AND delay=0"):
                        self.queue_old(c["id"], None)
                self.run_old_job(*self.old_jobs.get(timeout=5))
            except queue.Empty:
                pass
            except Exception:
                log.exception("old worker error")
                time.sleep(5)

    def lock_instance(self):
        token = self.url.rsplit("/bot", 1)[1]
        self.instance = socket.socket()
        try:
            self.instance.bind(("127.0.0.1", 20000 + zlib.crc32(token.encode()) % 20000))
        except OSError:
            print("❌ বটটি এই ফোনে আগে থেকেই চলছে। আগেরটি বন্ধ করুন: pkill -f bot.py")
            raise SystemExit(2)

    def run(self):
        self.lock_instance()
        while True:
            try:
                me = self.api("getMe")
                self.api("deleteWebhook", drop_pending_updates=False)
                break
            except ApiError as e:
                if e.code in (401, 404):
                    print("❌ BOT_TOKEN ভুল। python config.py চালিয়ে আবার দিন।")
                    raise SystemExit(2)
                log.warning("start failed: %s", e)
            except Exception as e:
                log.warning("ইন্টারনেট পাওয়া যাচ্ছে না, আবার চেষ্টা হচ্ছে: %s", e)
            time.sleep(5)
        log.info("started as @%s", me.get("username"))
        self.start_backup()  # before any update is handled
        for target in (self.worker, self.old_worker):
            threading.Thread(target=target, daemon=True).start()
        offset = failures = 0
        while True:
            try:
                updates = self.api("getUpdates", http_timeout=40, timeout=25, offset=offset,
                                   allowed_updates=["message", "callback_query", "my_chat_member", "chat_join_request"])
                offset = self.consume(updates, offset)
                if failures >= 3:
                    log.info("সংযোগ আবার ঠিক হয়েছে।")
                failures = 0
            except KeyboardInterrupt:
                raise
            except Exception as e:
                if getattr(e, "code", None) == 409:
                    log.warning("এই বট আরেক জায়গায় চলছে! একটি বন্ধ করুন।")
                failures += 1
                if failures >= 3 or getattr(e, "code", None):
                    log.warning("সংযোগে সমস্যা, আবার চেষ্টা হচ্ছে: %s", e)
                time.sleep(min(failures, 10))

    def consume(self, updates, offset):
        for u in updates:
            offset = u["update_id"] + 1
            try:
                self.handle(u)
            except Exception:
                log.exception("update failed")
        return offset


def load_env(path=".env"):
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def health_server(port):
    """Render's free web service needs an open port; a pinger hitting it keeps the bot awake."""
    class Health(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(b"ok")
        do_HEAD = do_GET

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Health)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def load_settings():
    """Order: host environment, then settings.py, then the values at the top of this file."""
    try:
        import settings
    except ImportError:
        settings = None
    for key in ("BOT_TOKEN", "OWNER_ID", "SECRET_KEY"):
        value = str(getattr(settings, key, "")).strip() or str(globals()[key]).strip()
        if value and not os.environ.get(key):
            os.environ[key] = value


def setup(path=".env", force=False):
    """Ask for settings in the terminal (phones hide .env files) and save them."""
    load_env(path)
    old = {k: os.environ.get(k, "") for k in ("BOT_TOKEN", "OWNER_ID", "SECRET_KEY", "SWEEP_MINUTES")}
    if not force and old["BOT_TOKEN"] and old["OWNER_ID"].isdigit():
        return
    def ask(key, label, valid):
        while True:
            value = input(f"{label}: ").strip() or old[key]
            if valid(value):
                old[key] = value
                return
            print("সঠিক হয়নি, আবার দিন।")
    if not (sys.stdin and sys.stdin.isatty()) and os.getenv("PORT"):  # hosted: nobody can type
        token, owner = old["BOT_TOKEN"], old["OWNER_ID"]
        print("❌ সেটিং অসম্পূর্ণ (নতুন bot.py চলছে)")
        print("BOT_TOKEN:", "আছে" if token else "ফাঁকা")
        print("OWNER_ID:", "আছে" if owner.isdigit() else ("সংখ্যা নয়" if owner else "ফাঁকা"))
        print("bot.py-র উপরে মান বসিয়ে Commit করুন, তারপর Deploy latest commit দিন।")
        raise SystemExit(2)
    try:
        ask("BOT_TOKEN", "বট টোকেন (BotFather থেকে)", lambda v: ":" in v and " " not in v)
        ask("OWNER_ID", "আপনার Telegram আইডি (শুধু সংখ্যা)", str.isdigit)
        old["SECRET_KEY"] = old["SECRET_KEY"] or uuid.uuid4().hex + uuid.uuid4().hex
    except EOFError:
        print("❌ সেটিং নেই। টার্মিনালে python config.py চালান।")
        raise SystemExit(2)
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(f"{k}={v}\n" for k, v in old.items())
    os.environ.update(old)
    print("✅ সেভ হলো।")


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print("bot.py সংস্করণ: FINAL-29", flush=True)
    load_settings()
    setup()
    if os.getenv("PORT"):  # hosted (Render)
        if not os.getenv("SECRET_KEY"):
            print("❌ Environment-এ SECRET_KEY দিন (যেকোনো লম্বা গোপন লেখা)।")
            raise SystemExit(2)
        health_server(int(os.environ["PORT"]))
    try:
        Bot(os.environ["BOT_TOKEN"], os.environ["OWNER_ID"], secret=os.getenv("SECRET_KEY", ""), sweep_minutes=int(os.getenv("SWEEP_MINUTES") or 30),
            api_base=os.getenv("TG_API_BASE") or "https://api.telegram.org").run()
    except KeyboardInterrupt:
        print("বট বন্ধ হলো।")


if __name__ == "__main__":
    main()

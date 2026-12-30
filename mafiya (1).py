#!/usr/bin/env python3
"""Tirik Mahalla Mafiyasi - Telegram bot. Faqat standart Python (pip kerak emas)."""
import html
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(BASE, ".mafiya_token")
DATA_FILE = os.path.join(BASE, "mafiya_data.json")

MIN_PLAYERS, MAX_PLAYERS = 4, 20
T_JOIN, T_NIGHT, T_DAY, T_VOTE = 90, 60, 60, 45

MAFIA = ("don", "mafia")
ROLES = {
    "don": ("🎩 Don", "Mafiya boshlig'i. Ovozlar teng bo'lsa sizniki hal qiladi."),
    "mafia": ("🔫 Mafiya", "Sheriklar bilan kechasi qurbon tanlaysiz."),
    "doctor": ("💊 Tabib", "Kechasi bir kishini qutqarasiz (ketma-ket bir odamni emas)."),
    "police": ("👮 Uchastkovoy", "Kechasi bir kishining mafiya yoki yo'qligini tekshirasiz."),
    "gossip": ("🗣 G'iybatchi qo'shni", "Kechasi bir uyni kuzatasiz: kim kirganini ko'rasiz."),
    "rais": ("🏛 Mahalla raisi", "Kunduzi ovozingiz 2 ta hisoblanadi."),
    "citizen": ("👤 Aholi", "Mafiyani toping va ovoz bering."),
}
EVENTS = {
    "normal": "",
    "dark": "💡 <b>Svet o'chdi!</b> Uchastkovoy va G'iybatchi bu kecha hech narsa ko'rmaydi.",
    "rain": "🌧 <b>Jala quydi!</b> Izlar yuviladi, ertalab dalil bo'lmaydi.",
    "wedding": "🎉 <b>Mahallada to'y!</b> Tabib to'yda, bu kecha davolamaydi.",
}

API = ""
WEB_URL = sys.argv[1] if len(sys.argv) > 1 else ""  # Arena (Mini App) manzili
BOT_USERNAME = ""
games = {}
db = {"chats": {}}


def esc(s):
    return html.escape(str(s))


def api(method, _timeout=30, **params):
    """Telegram so'rovi. Xato bo'lsa None qaytaradi."""
    data = json.dumps(params).encode()
    for _ in range(3):
        try:
            req = urllib.request.Request(API + method, data, {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=_timeout) as r:
                return json.load(r).get("result")
        except urllib.error.HTTPError as e:
            try:
                body = json.load(e)
            except Exception:
                body = {}
            if e.code == 429:
                time.sleep(body.get("parameters", {}).get("retry_after", 3))
                continue
            if method == "getUpdates":
                print("Xato:", e.code, body.get("description", ""))
                time.sleep(5)
            return None
        except Exception as e:
            if method == "getUpdates":
                print("Internet xatosi:", type(e).__name__)
                time.sleep(3)
            return None
    return None


def kb(rows):
    return {"inline_keyboard": rows}


def btn(text, data=None, url=None):
    return {"text": text, "url": url} if url else {"text": text, "callback_data": data}


def send(chat_id, text, markup=None):
    p = dict(chat_id=chat_id, text=text, parse_mode="HTML", disable_web_page_preview=True)
    if markup:
        p["reply_markup"] = markup
    return api("sendMessage", **p)


def edit(chat_id, msg_id, text, markup=None):
    p = dict(chat_id=chat_id, message_id=msg_id, text=text, parse_mode="HTML")
    if markup:
        p["reply_markup"] = markup
    return api("editMessageText", **p)


def delete(chat_id, msg_id):
    if msg_id:
        api("deleteMessage", chat_id=chat_id, message_id=msg_id)


def answer(cb_id, text="", alert=False):
    api("answerCallbackQuery", callback_query_id=cb_id, text=text, show_alert=alert)


# ---------- saqlash ----------
def load_db():
    global db
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            db = json.load(f)
    except FileNotFoundError:
        pass
    except ValueError:
        os.replace(DATA_FILE, DATA_FILE + ".buzilgan")


def save_db():
    with open(DATA_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False)
    os.replace(DATA_FILE + ".tmp", DATA_FILE)


def city(chat_id, title=None):
    c = db["chats"].setdefault(str(chat_id), {"title": "Mahalla", "games": 0, "players": {}, "last": ""})
    if title:
        c["title"] = title
    return c


# ---------- yordamchi ----------
def link(g, uid):
    return '<a href="tg://user?id=%d">%s</a>' % (uid, esc(g["players"][uid]["name"]))


def alive(g):
    return [u for u, p in g["players"].items() if p["alive"]]


def find_game(uid):
    for g in games.values():
        if uid in g["players"]:
            return g
    return None


def target_buttons(g, prefix, targets):
    return kb([[btn(g["players"][t]["name"], "%s:%d:%d:%d" % (prefix, g["chat"], g["round"], t))]
               for t in targets])


# ---------- ro'yxat ----------
def lobby_text(g):
    names = "\n".join("%d. %s" % (i, link(g, u)) for i, u in enumerate(g["players"], 1)) or "—"
    c = city(g["chat"])
    memory = ""
    if c["players"]:
        best = max(c["players"].values(), key=lambda p: p["mafia_wins"])
        if best["mafia_wins"]:
            memory = "\n🕵️ Eng ayyor mafiya: <b>%s</b> (%d g'alaba)" % (esc(best["name"]), best["mafia_wins"])
        if c["last"]:
            memory += "\n📜 O'tgan safar: %s" % c["last"]
    return ("🏘 <b>Mahallada tinchlik buzildi!</b>%s\n\nO'yinchilar (%d):\n%s\n\n"
            "Kamida %d kishi. Tayyor bo'lsa /boshla" % (memory, len(g["players"]), names, MIN_PLAYERS))


def lobby_kb(g):
    return kb([[btn("➕ Qo'shilish", url="https://t.me/%s?start=j%d" % (BOT_USERNAME, -g["chat"]))]])


def new_game(chat, user):
    cid = chat["id"]
    if cid in games:
        send(cid, "O'yin allaqachon ketyapti. To'xtatish: /stop")
        return
    city(cid, chat.get("title"))
    g = dict(chat=cid, owner=user["id"], players={}, phase="join", round=0, deadline=time.time() + T_JOIN,
             msg=None, night={}, votes={}, event="normal", last_heal=None, quiet=0)
    games[cid] = g
    m = send(cid, lobby_text(g), lobby_kb(g))
    g["msg"] = m and m["message_id"]


def join(uid, name, cid):
    g = games.get(cid)
    if not g or g["phase"] != "join":
        send(uid, "Hozir ro'yxat ochiq emas.")
    elif find_game(uid):
        send(uid, "Siz allaqachon o'yindasiz.")
    elif len(g["players"]) >= MAX_PLAYERS:
        send(uid, "Joy qolmadi.")
    else:
        g["players"][uid] = {"name": name[:25], "role": "citizen", "alive": True, "whisper": False}
        send(uid, "✅ Qo'shildingiz! Guruhga qayting, rolingiz shu yerga keladi.")
        edit(cid, g["msg"], lobby_text(g), lobby_kb(g))


# ---------- o'yin ----------
def deal_roles(n):
    mafia = max(1, n // 4)
    roles = ["don"] + ["mafia"] * (mafia - 1) + ["doctor", "police"]
    if n >= 5:
        roles.append("gossip")
    if n >= 6:
        roles.append("rais")
    roles += ["citizen"] * (n - len(roles))
    random.shuffle(roles)
    return roles


def start_game(g):
    if len(g["players"]) < MIN_PLAYERS:
        send(g["chat"], "Kamida %d o'yinchi kerak. O'yin bekor qilindi." % MIN_PLAYERS)
        del games[g["chat"]]
        return
    delete(g["chat"], g["msg"])
    g["msg"] = None
    for uid, role in zip(g["players"], deal_roles(len(g["players"]))):
        g["players"][uid]["role"] = role
    mafia = [u for u, p in g["players"].items() if p["role"] in MAFIA]
    for uid, p in g["players"].items():
        name, about = ROLES[p["role"]]
        text = "Rolingiz: <b>%s</b>\n%s" % (name, about)
        if uid in mafia and len(mafia) > 1:
            text += "\nSheriklar: " + ", ".join(link(g, u) for u in mafia if u != uid)
            text += "\nBu yerga yozganingiz kechasi sheriklarga boradi."
        send(uid, text)
    start_night(g)


def start_night(g):
    g["round"] += 1
    g["phase"] = "night"
    g["night"] = {"kill": {}, "heal": None, "check": None, "watch": None, "need": set()}
    g["event"] = random.choices(["normal", "dark", "rain", "wedding"], [67, 11, 11, 11])[0]
    if g["round"] == 1 and g["event"] == "wedding":
        g["event"] = "normal"
    g["deadline"] = time.time() + T_NIGHT
    delete(g["chat"], g["msg"])
    m = send(g["chat"], "🌙 <b>%d-kecha.</b> Mahalla uxlaydi... (%d soniya)\n%s"
             % (g["round"], T_NIGHT, EVENTS[g["event"]]),
             kb([[btn("🤫 Botga o'tish", url="https://t.me/" + BOT_USERNAME)]]))
    g["msg"] = m and m["message_id"]
    for uid in alive(g):
        role = g["players"][uid]["role"]
        others = [u for u in alive(g) if u != uid]
        if role in MAFIA:
            ask(g, uid, "k", "Kimni yo'q qilamiz?", [u for u in others if g["players"][u]["role"] not in MAFIA])
        elif role == "doctor" and g["event"] != "wedding":
            ask(g, uid, "h", "Kimni davolaysiz?", [u for u in alive(g) if u != g["last_heal"]])
        elif role == "police" and g["event"] != "dark":
            ask(g, uid, "c", "Kimni tekshirasiz?", others)
        elif role == "gossip" and g["event"] != "dark":
            ask(g, uid, "w", "Kimning uyini kuzatasiz?", others)
    if g["event"] != "wedding":
        g["last_heal"] = None


def ask(g, uid, prefix, question, targets):
    g["night"]["need"].add(uid)
    send(uid, question, target_buttons(g, prefix, targets))


def clue_for(g, killer):
    """Qotil ismida YO'Q, lekin boshqa tiriklarda BOR harf."""
    own = g["players"][killer]["name"].lower()
    pool = [ch for u in alive(g) if u != killer for ch in g["players"][u]["name"].lower()
            if ch.isalpha() and ch not in own]
    return random.choice(pool).upper() if pool else None


def end_night(g):
    n, ps = g["night"], g["players"]
    living = alive(g)
    kills = {m: t for m, t in n["kill"].items() if m in living}
    victim = killer = None
    if kills:
        tally = {}
        for m, t in kills.items():
            tally[t] = tally.get(t, 0) + (1.5 if ps[m]["role"] == "don" else 1)
        victim = max(tally, key=tally.get)
        killer = random.choice([m for m, t in kills.items() if t == victim])
    g["last_heal"] = n["heal"] if g["event"] != "wedding" else g["last_heal"]

    for uid in living:
        role = ps[uid]["role"]
        if role == "police" and n["check"]:
            bad = ps[n["check"]]["role"] in MAFIA
            send(uid, "🔎 %s — %s" % (link(g, n["check"]), "🔴 MAFIYA!" if bad else "🟢 mafiya emas"))
        if role == "gossip" and n["watch"]:
            w = n["watch"]
            seen = [m for m, t in kills.items() if t == w and m == killer]
            seen += [u for u in living if ps[u]["role"] == "doctor" and n["heal"] == w and u != w]
            seen += [u for u in living if ps[u]["role"] == "police" and n["check"] == w]
            random.shuffle(seen)
            send(uid, "👀 %s uyiga kirganlar: %s"
                 % (link(g, w), ", ".join(link(g, u) for u in seen) or "hech kim"))

    paper = "📰 <b>MAHALLA GAZETASI, %d-son</b>\n\n" % g["round"]
    if victim is None:
        paper += "Tun tinch o'tdi. Hatto qo'shnining iti ham hurmadi."
        g["quiet"] += 1
    elif victim == n["heal"]:
        paper += "Kimdir %s eshigini buzdi, lekin Tabib yetib keldi. Qurbon omon!" % link(g, victim)
        g["quiet"] += 1
    else:
        g["quiet"] = 0
        story = random.choice(["somsa tandiri yonidan topildi", "choyxonadan qaytmadi",
                               "hovlisida hushsiz topildi", "non olgani chiqib g'oyib bo'ldi"])
        paper += "Shov-shuv! %s %s.\nU <b>%s</b> edi." % (link(g, victim), story, ROLES[ps[victim]["role"]][0])
        ps[victim]["alive"] = False
        letter = clue_for(g, killer)
        if g["event"] != "rain" and letter:
            paper += "\n\n🔍 <b>Dalil:</b> qotilning ismida «%s» harfi yo'q." % esc(letter)
    delete(g["chat"], g["msg"])
    g["msg"] = None
    send(g["chat"], paper)
    if victim is not None and not ps[victim]["alive"]:
        offer_whisper(g, victim)
    if not check_win(g):
        g["phase"] = "day"
        g["deadline"] = time.time() + T_DAY
        send(g["chat"], "☀️ Muhokama boshlandi (%d soniya).\nTiriklar: %s"
             % (T_DAY, ", ".join(link(g, u) for u in alive(g))))


def offer_whisper(g, uid):
    send(uid, "👻 Endi siz arvohsiz. Tiriklarga BIR marta ishora yuboring. Kimdan gumondasiz?",
         kb([[btn(g["players"][t]["name"], "g:%d:0:%d" % (g["chat"], t))] for t in alive(g)]))


def vote_kb(g):
    return target_buttons(g, "v", alive(g))


def start_vote(g):
    g["phase"] = "vote"
    g["votes"] = {}
    g["deadline"] = time.time() + T_VOTE
    m = send(g["chat"], vote_text(g), vote_kb(g))
    g["msg"] = m and m["message_id"]


def vote_text(g):
    who = ", ".join(link(g, u) for u in g["votes"]) or "—"
    return "⚖️ <b>Kimni mahalladan haydaymiz?</b> (%d soniya)\nOvoz berdi: %s" % (T_VOTE, who)


def end_vote(g):
    tally = {}
    for voter, t in g["votes"].items():
        tally[t] = tally.get(t, 0) + (2 if g["players"][voter]["role"] == "rais" else 1)
    top = [t for t in tally if tally[t] == max(tally.values())]
    delete(g["chat"], g["msg"])
    g["msg"] = None
    out = None
    if len(top) != 1:
        send(g["chat"], "🤷 Mahalla kelisholmadi. Hech kim haydalmadi.")
        g["quiet"] += 1
    else:
        out = top[0]
        g["quiet"] = 0
        g["players"][out]["alive"] = False
        send(g["chat"], "🚪 %s haydaldi (%d ovoz). U <b>%s</b> edi."
             % (link(g, out), tally[out], ROLES[g["players"][out]["role"]][0]))
    if not check_win(g):
        if out is not None:
            offer_whisper(g, out)
        start_night(g)


def check_win(g):
    living = alive(g)
    mafia = sum(g["players"][u]["role"] in MAFIA for u in living)
    if mafia == 0:
        finish(g, "town")
    elif mafia >= len(living) - mafia:
        finish(g, "mafia")
    elif g["quiet"] >= 8:
        finish(g, "draw")
    else:
        return False
    return True


def finish(g, winner):
    c = city(g["chat"])
    c["games"] += 1
    lines = []
    for uid, p in g["players"].items():
        is_mafia = p["role"] in MAFIA
        won = winner != "draw" and is_mafia == (winner == "mafia")
        s = c["players"].setdefault(str(uid), {"name": p["name"], "games": 0, "points": 0, "mafia_wins": 0})
        s["name"] = p["name"]
        s["games"] += 1
        s["points"] += 3 if won else 1
        s["mafia_wins"] += 1 if won and is_mafia else 0
        lines.append("%s %s — %s" % ("🏆" if won else "▫️", link(g, uid), ROLES[p["role"]][0]))
    title = {"town": "Aholi yutdi!", "mafia": "Mafiya yutdi!", "draw": "Durang."}[winner]
    c["last"] = {"town": "aholi mafiyani quvgan edi", "mafia": "mahalla mafiya qo'liga o'tgan edi",
                 "draw": "hech kim yutmagan edi"}[winner]
    save_db()
    delete(g["chat"], g["msg"])
    send(g["chat"], "🏁 <b>%s</b>\n\n%s\n\n/oyin — yana, /top — reyting" % (title, "\n".join(lines)))
    del games[g["chat"]]


def advance(g):
    {"join": start_game, "night": end_night, "day": start_vote, "vote": end_vote}[g["phase"]](g)


def tick():
    for g in list(games.values()):
        if time.time() >= g["deadline"]:
            try:
                advance(g)
            except Exception as e:
                print("O'yin xatosi:", repr(e))
                games.pop(g["chat"], None)
                send(g["chat"], "Xatolik yuz berdi, o'yin to'xtatildi. /oyin")


# ---------- xabarlar ----------
def is_admin(cid, uid):
    m = api("getChatMember", chat_id=cid, user_id=uid)
    return bool(m) and m.get("status") in ("creator", "administrator")


def on_message(msg):
    chat, user = msg["chat"], msg.get("from")
    if not user or user.get("is_bot"):
        return
    cid, uid = chat["id"], user["id"]
    text = msg.get("text", "")
    parts = text.split()
    cmd = ""
    if parts and parts[0].startswith("/"):
        cmd, _, target = parts[0].lower().partition("@")
        if target and target != BOT_USERNAME.lower():
            return
    if chat["type"] == "private":
        if cmd == "/start" and len(parts) > 1 and parts[1].startswith("j") and parts[1][1:].isdigit():
            join(uid, user.get("first_name") or "O'yinchi", -int(parts[1][1:]))
            return
        g = find_game(uid)
        if g and text and not cmd and g["phase"] == "night":
            p = g["players"][uid]
            if p["alive"] and p["role"] in MAFIA:
                for u in alive(g):
                    if u != uid and g["players"][u]["role"] in MAFIA:
                        send(u, "🤫 %s: %s" % (esc(p["name"]), esc(text[:500])))
                return
        markup = None
        if WEB_URL.startswith("https://"):
            markup = kb([[{"text": "🃏 Arenaga kirish", "web_app": {"url": WEB_URL}}]])
        send(uid, "Salom! Meni guruhga qo'shing, admin qiling va guruhda /oyin yozing.", markup)
        return

    g = games.get(cid)
    if cmd in ("/oyin", "/game"):
        new_game(chat, user)
    elif cmd == "/boshla":
        if g and g["phase"] == "join" and (uid in g["players"] or uid == g["owner"]):
            if len(g["players"]) < MIN_PLAYERS:
                send(cid, "Yana %d kishi kerak." % (MIN_PLAYERS - len(g["players"])))
            else:
                start_game(g)
    elif cmd == "/stop":
        if g and (uid == g["owner"] or is_admin(cid, uid)):
            delete(cid, g["msg"])
            del games[cid]
            send(cid, "⛔ O'yin to'xtatildi.")
    elif cmd == "/top":
        rows = sorted(city(cid)["players"].values(), key=lambda p: -p["points"])[:10]
        send(cid, "🏆 <b>Reyting</b>\n" + ("\n".join(
            "%d. %s — %d ball (%d o'yin)" % (i, esc(p["name"]), p["points"], p["games"])
            for i, p in enumerate(rows, 1)) or "Hali o'yin bo'lmagan."))
    elif cmd == "/mahallalar":
        rows = sorted(db["chats"].values(), key=lambda c: -c["games"])[:10]
        send(cid, "🏘 <b>Eng faol mahallalar</b>\n" + "\n".join(
            "%d. %s — %d o'yin" % (i, esc(c["title"]), c["games"]) for i, c in enumerate(rows, 1)))
    elif cmd in ("/start", "/help"):
        send(cid, "/oyin — ro'yxat\n/boshla — boshlash\n/stop — to'xtatish\n/top — reyting\n/mahallalar")
    elif g and g["phase"] != "join" and not cmd:
        p = g["players"].get(uid)
        # kechasi hamma jim; kunduzi o'lganlar va tomoshabinlar jim
        if g["phase"] == "night" or not p or not p["alive"]:
            if not is_admin(cid, uid):
                delete(cid, msg["message_id"])


def on_callback(cb):
    uid = cb["from"]["id"]
    try:
        kind, cid, rnd, target = cb["data"].split(":")
        cid, rnd, target = int(cid), int(rnd), int(target)
    except (KeyError, ValueError):
        return answer(cb["id"])
    g = games.get(cid)
    if not g or uid not in g["players"] or target not in g["players"]:
        return answer(cb["id"], "Bu tugma siz uchun emas yoki eskirgan.", True)
    p, msg = g["players"][uid], cb.get("message")

    if kind == "g":
        if p["alive"] or p["whisper"]:
            return answer(cb["id"], "Ishora yuborib bo'lgansiz.", True)
        p["whisper"] = True
        name = g["players"][target]["name"]
        hint = random.choice(["ismida %d ta belgi bor" % len(name),
                              "ismi «%s» bilan boshlanadi" % esc(name[0].upper())])
        send(cid, "👻 <b>Arvoh shivirladi:</b> «Gumonim shunday odamda: %s...»" % hint)
    elif kind == "v":
        if g["phase"] != "vote" or rnd != g["round"] or not p["alive"] or not g["players"][target]["alive"]:
            return answer(cb["id"], "Ovoz bera olmaysiz.", True)
        if target == uid:
            return answer(cb["id"], "O'zingizga ovoz bera olmaysiz.", True)
        g["votes"][uid] = target
        answer(cb["id"], "Ovozingiz: " + g["players"][target]["name"])
        edit(cid, g["msg"], vote_text(g), vote_kb(g))
        if len(g["votes"]) == len(alive(g)):
            g["deadline"] = 0
        return
    else:
        need_role = {"k": MAFIA, "h": ("doctor",), "c": ("police",), "w": ("gossip",)}.get(kind, ())
        if (g["phase"] != "night" or rnd != g["round"] or not p["alive"] or p["role"] not in need_role
                or not g["players"][target]["alive"] or uid not in g["night"]["need"]):
            return answer(cb["id"], "Vaqt o'tdi.", True)
        if kind == "k":
            g["night"]["kill"][uid] = target
        else:
            g["night"][{"h": "heal", "c": "check", "w": "watch"}[kind]] = target
        g["night"]["need"].discard(uid)
        if not g["night"]["need"]:
            g["deadline"] = min(g["deadline"], time.time() + 3)
    answer(cb["id"], "Qabul qilindi ✅")
    if msg:
        edit(msg["chat"]["id"], msg["message_id"], "✅ Tanlandi: " + esc(g["players"][target]["name"]))


def handle(update):
    if "message" in update:
        on_message(update["message"])
    elif "callback_query" in update:
        on_callback(update["callback_query"])


def get_token():
    try:
        with open(TOKEN_FILE) as f:
            return f.read().strip()
    except FileNotFoundError:
        token = input("BotFather tokenini joylang: ").strip()
        with open(TOKEN_FILE, "w") as f:
            f.write(token)
        os.chmod(TOKEN_FILE, 0o600)
        return token


def main():
    global API, BOT_USERNAME
    API = "https://api.telegram.org/bot%s/" % get_token()
    me = api("getMe")
    if not me:
        raise SystemExit("Token noto'g'ri yoki internet yo'q.\n"
                         "Tokenni almashtirish: rm ~/.mafiya_token")
    BOT_USERNAME = me["username"]
    load_db()
    api("deleteWebhook")
    api("setMyCommands", commands=[{"command": c, "description": d} for c, d in [
        ("oyin", "Yangi o'yin"), ("boshla", "Boshlash"), ("stop", "To'xtatish"),
        ("top", "Reyting"), ("mahallalar", "Faol mahallalar")]])
    print("Bot ishladi: @%s" % BOT_USERNAME)
    offset = 0
    while True:
        updates = api("getUpdates", _timeout=15, offset=offset, timeout=2,
                      allowed_updates=["message", "callback_query"])
        for u in updates or []:
            offset = u["update_id"] + 1
            try:
                handle(u)
            except Exception as e:
                print("Xato:", repr(e))
        tick()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nTo'xtatildi.")

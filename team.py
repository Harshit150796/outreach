# -*- coding: utf-8 -*-
"""Church outreach from real people's own Zoho mailboxes at coupondonation.com (founder decisions, Dec 8, 2026).

Replaces cold email through Resend (hello@outreach.coupondonation.com), Gmail and Zoho hello@, which landed in spam.
Each sender is a real person with their own existing mailbox (harshit.agrawal@, srikanth.guduru@; the founder chose
not to add mailboxes or a subdomain), who signs their own emails and answers the replies. support@ stays for the
site's own emails and is never used here.

  python3 team.py inbox --sender harshit --file msgs.json   # replies, "no thanks", bounces seen in that mailbox
  python3 team.py plan --out plan.json                       # today's emails (and reserves them as pending)
  python3 team.py batch --plan plan.json --start 0 --n 5     # the exact tools array for COMPOSIO_MULTI_EXECUTE_TOOL
  python3 team.py record --plan plan.json --results res.json
  python3 team.py reconcile --found found.json
  python3 team.py placement --sender harshit --seed a@gmail.com --where primary|promotions|updates|spam|missing
  python3 team.py status
  python3 team.py test --to you@example.com --sender harshit [--kind first|followup]

This script never sends anything itself; the weekday scheduled Claude session carries the plan to Zoho through
Composio (TEAM_RUNBOOK.md). Rules (founder, Dec 8, 2026):
  - first email: HTML, about 80 words, two links (booking, website), no images or tracking, one easy question
    (founder, Dec 11, 2026; was plain text with no links); the follow-up stays plain text
  - only churches whose address is shown on the church's own website, never emailed before by any sender
  - warm-up per mailbox: 5 a day the first week, +5 each week, at most 20 (first emails and follow-ups together);
    lower than a separate domain would allow, because these mailboxes share coupondonation.com with sign-in codes
  - each mailbox sends one copy of its day's first email to one of the founder's own Gmail inboxes (seed_inboxes)
    and the session records where it landed; spam or missing in 2 of the last 3 checks pauses that mailbox
  - one follow-up in the same thread after 4 days with no reply; weekdays only (Sunday is a church's busiest day)
  - a mailbox pauses itself at 2 bounces in a day or over 2% bounces in 14 days (once 50 are sent)
Files: config.json "team" (senders, switches), team_state.json (what happened). Shares the "already emailed"
and "asked us to stop" lists with state.json (Resend) and extra_state.json (Gmail / Zoho hello@)."""
import argparse, datetime as dt, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run  # load(), clean_name(), SPANISH, risky(), held_back(), web_verdict(), CFG

ADDR = "300 Creek View Road, Suite 209, Newark, DE 19711"
OPTOUT = re.compile(r"\b(unsubscribe|no,? thanks|no,? gracias|not interested|remove (me|us|our)|take (me|us) off|stop (emailing|sending|contacting)|do not (email|contact)|no more emails?|opt[ -]?out)\b", re.I)
BOUNCE_FROM = re.compile(r"(mailer-daemon|postmaster|mail delivery)", re.I)
BOUNCE_SUBJ = re.compile(r"(undeliver|delivery status|delivery (has )?failed|failure notice|returned mail|could not be delivered|address not found|non[- ]?delivery|not delivered)", re.I)
EMAIL_RE = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+")
FREE = run.FREE_MAIL | {"comcast.net", "sbcglobal.net", "att.net", "verizon.net", "aol.com", "msn.com", "cox.net"}

# Wording approved by the founder on Dec 11, 2026 (replaces the Dec 8 plain-text wording at his request): a hook,
# then two links, sent as HTML (Zoho mailFormat "html"). Don't change it without a new approval. It says "I started
# CouponDonation" and "Founder", so it fits only senders who are Harshit (both current mailboxes are).
FIRST_SUBJECT = "Question about {church}"
SITE_URL = "https://www.coupondonation.com"
FIRST_BODY = """<div style="font-family: Arial, Helvetica, sans-serif; font-size: 15px; line-height: 1.5; color: #222222;">
<p>{hello}</p>
<p>Families often come to churches like {church} needing help with groceries, travel or a medical bill, and even the most generous church can't meet every need. That's why I started CouponDonation.</p>
<p>A family, or someone at the church for them, starts a free fundraiser, and people help directly with store gift cards, never cash. Every gift is tracked, and 100% reaches the family.</p>
<p>Would a short call be useful? You can <a href="{book}">book a 30-minute call</a> or <a href="{site}">see how CouponDonation works</a>.</p>
<p>{full}<br>Founder, CouponDonation<br>{addr}<br>Reply "no thanks" and I won't write again.</p>
</div>"""
FOLLOWUP_BODY = """{hello}

Bringing this back up in case it got buried. Would a short overview be useful for {church}? A one-word reply is fine.

{first}"""


def tcfg():
    t = dict(run.CFG.get("team") or {})
    t.setdefault("senders", [])
    t.setdefault("warmup", {"start": 5, "step_per_week": 5, "max": 20})
    t.setdefault("seed_inboxes", [])
    t.setdefault("followup_days", 4)
    t.setdefault("bounce_pause_pct", 2.0)
    t.setdefault("bounce_pause_day", 2)
    return t


def today():
    return dt.datetime.now(dt.timezone.utc).astimezone(dt.timezone(dt.timedelta(hours=-5))).date()


def tstate():
    s = run.load("team_state.json", None) or {}
    for k, v in (("sent", {}), ("followups", {}), ("replied", {}), ("bounced", {}), ("suppressed", []),
                 ("pending", {}), ("paused", {}), ("started", {}), ("runs", []), ("last_inbox", {}), ("placement", [])):
        s.setdefault(k, v)
    return s


def save(s):
    tmp = os.path.join(HERE, "team_state.json.tmp")
    json.dump(s, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    os.replace(tmp, os.path.join(HERE, "team_state.json"))


def dom(e):
    return e.rsplit("@", 1)[-1].lower()


def sender_from(snd):
    """"Harshit Agrawal <hello@coupondonation.com>": Zoho's API keeps the name this way (a bare address shows only
    the part before the @ in Gmail)."""
    return f'{snd["name"]} <{snd["address"]}>' if snd.get("name") else snd["address"]


def greeting(q):
    sal = (q.get("salutation") or "").strip()
    return f"Hi {sal}," if sal else "Hi there,"


def first_text(q, snd):
    church = run.clean_name(q["name"])
    subj = FIRST_SUBJECT.format(church=church)
    e = run.esc
    body = FIRST_BODY.format(hello=e(greeting(q)), full=e(snd["name"]), church=e(church), addr=e(ADDR),
                             book=e(run.CFG["book_call_url"]), site=SITE_URL)
    return subj, body


def followup_text(q, snd):
    return FOLLOWUP_BODY.format(hello=greeting(q), church=run.clean_name(q["name"]), first=snd["first"])


def everyone():
    """What every sender has done: emailed addresses/ids, opt-outs, bounces, replies (Resend + Gmail/Zoho + team)."""
    rs = run.state()
    xs = run.load("extra_state.json", {}) or {}
    ts = tstate()
    ids = set(rs["sent"]) | set(xs.get("sent", {})) | set(ts["sent"])
    ids |= {k.split(":", 1)[1] for k in ts["pending"] if k.startswith("first:")}
    emailed = ({v["email"].lower() for v in rs["sent"].values()} | {v["email"].lower() for v in xs.get("sent", {}).values()}
               | {v["email"].lower() for v in ts["sent"].values()})
    sup = ({e.lower() for e in rs["suppressed"]} | {e.lower() for e in xs.get("suppressed", [])} | set(xs.get("bounced", {}))
           | {e.lower() for e in ts["suppressed"]} | set(ts["bounced"]))
    replied = set(xs.get("replied", {})) | set(ts["replied"])
    return ids, emailed, sup, replied


def blocked(email, sup, replied):
    e = email.lower()
    if e in sup or e in replied:
        return True
    return dom(e) not in FREE and any(dom(r) == dom(e) for r in replied)  # someone at that church answered


def ramp(t, ts, key, td):
    """The warm-up level for one mailbox today: start, +step for each full week since its first send, at most max."""
    w = t["warmup"]
    start = ts["started"].get(key)
    weeks = 0 if not start else max(0, (td - dt.date.fromisoformat(start)).days // 7)
    return min(int(w["max"]), int(w["start"]) + int(w["step_per_week"]) * weeks)


def hold_reason(t, ts, key, td):
    """Why a mailbox shouldn't grow today (founder, Dec 10, 2026: grow only while emails land in Primary), or None.
    The newest test copy outside Primary, or over 1% bounces in 14 days once 50 are sent, holds it back."""
    last = [p["where"] for p in ts["placement"] if p["sender"] == key][-1:]
    if last and last[0] in ("spam", "missing"):
        return f"the last test copy was {last[0]}", "start"
    if last and last[0] != "primary":
        return f"the last test copy landed in {last[0].capitalize()}, not Primary", "step"
    n, b = sender_stats(ts, key, (td - dt.timedelta(days=14)).isoformat())
    if n >= 50 and 100.0 * b / n > 1.0:
        return f"{b} bounces of {n} sent in 14 days (over 1%)", "step"
    return None


def per_day(t, ts, key, td):
    """Today's cap: the warm-up level, one step back while held, back to the start level after spam or a missing copy."""
    cap = ramp(t, ts, key, td)
    held = hold_reason(t, ts, key, td)
    if not held:
        return cap
    w = t["warmup"]
    return int(w["start"]) if held[1] == "start" else max(int(w["start"]), cap - int(w["step_per_week"]))


def placement_bad(ts, key):
    last = [p["where"] for p in ts["placement"] if p["sender"] == key][-3:]
    return sum(1 for w in last if w in ("spam", "missing")) >= 2


def sender_stats(ts, key, since):
    n = sum(1 for v in ts["sent"].values() if v["sender"] == key and v["date"] >= since)
    n += sum(1 for v in ts["followups"].values() if v["sender"] == key and v["date"] >= since)
    b = sum(1 for v in ts["bounced"].values() if v.get("sender") == key and v["date"] >= since)
    return n, b


def ready_queue(sup, replied, ids, emailed):
    """Never-emailed churches whose address is on their own website: the safer ones first, the held-back ones last."""
    checks = run.load("web_checks.json", {}) or {}
    first, later = [], []
    for q in run.load("queue.json"):
        if q["id"] in ids or q["email"].lower() in emailed or blocked(q["email"], sup, replied):
            continue
        if run.risky(q["email"]) or q.get("check") == "drop" or run.SPANISH(q):
            continue  # Spanish-language churches wait for an approved Spanish wording
        if run.web_verdict(q, checks) != "shown":
            continue
        (later if run.held_back(q) else first).append(q)
    return first + later


# ---------------------------------------------------------------- inbox
def cmd_inbox(a):
    """msgs.json: list of {from, subject, text} from that sender's Inbox and Notification folders (last ~3 days)."""
    t, ts = tcfg(), tstate()
    snd = {s["key"]: s for s in t["senders"]}.get(a.sender)
    if not snd:
        sys.exit(f"Unknown sender {a.sender}")
    msgs = json.load(open(a.file, encoding="utf-8"))
    by_email = {v["email"].lower(): qid for qid, v in ts["sent"].items()}
    domains = {dom(e) for e in by_email if dom(e) not in FREE}
    d = today().isoformat()
    out = {"replies": [], "optouts": [], "bounces": []}
    for m in msgs:
        frm = (EMAIL_RE.findall(m.get("from") or "") or [""])[0].lower()
        subj, text = m.get("subject") or "", (m.get("text") or "")[:4000]
        if frm.endswith("coupondonation.com"):
            continue
        if BOUNCE_FROM.search(m.get("from") or "") or BOUNCE_SUBJ.search(subj):
            for e in sorted({e.lower() for e in EMAIL_RE.findall(text + " " + subj) if e.lower() in by_email}):
                if e not in ts["bounced"]:
                    ts["bounced"][e] = {"date": d, "sender": ts["sent"][by_email[e]]["sender"]}
                    out["bounces"].append(e)
            continue
        if not (frm in by_email or dom(frm) in domains):
            continue
        if frm not in ts["replied"]:
            ts["replied"][frm] = d
            out["replies"].append({"from": frm, "subject": subj[:120]})
        if OPTOUT.search(subj + "\n" + text[:1500]) and frm not in ts["suppressed"]:
            ts["suppressed"].append(frm)
            out["optouts"].append(frm)
    ts["last_inbox"][a.sender] = d
    save(ts)
    print(json.dumps(out, indent=1, ensure_ascii=False))


# ---------------------------------------------------------------- plan
def ready_senders(t, ts, tds, res):
    out = []
    for s in t["senders"]:
        k = s.get("key")
        if not (s.get("address") and s.get("composio_account") and s.get("account_id")):
            res["notes"].append(f"{k}: not connected yet (address, composio_account and account_id are needed in config.json). Skipped.")
        elif s.get("paused") or ts["paused"].get(k):
            res["notes"].append(f"{k}: PAUSED ({s.get('paused') or ts['paused'][k]}). Skipped.")
        elif ts["last_inbox"].get(k) != tds:
            res["notes"].append(f"{k}: read its inbox first today (team.py inbox --sender {k}) so replies and opt-outs are honored. Skipped.")
        else:
            out.append(s)
    return out


def cmd_plan(a):
    t, ts = tcfg(), tstate()
    td = today(); tds = td.isoformat()
    res = {"date": tds, "items": [], "notes": []}
    if not t.get("enabled"):
        res["notes"].append("OFF: config.json team.enabled is not true. Nothing planned.")
    elif t.get("paused"):
        res["notes"].append(f"PAUSED: {t['paused']}. Nothing planned.")
    elif td.weekday() >= 5:
        res["notes"].append("Weekend: church emails go out on weekdays only. Nothing planned.")
    elif ts["pending"]:
        res["notes"].append(f"STOP: {len(ts['pending'])} emails from an earlier plan were never recorded. Run reconcile (runbook step 1b).")
    if res["notes"]:
        return finish(a, res, ts, write_state=False)

    since14 = (td - dt.timedelta(days=14)).isoformat()
    for s in t["senders"]:  # bounce pauses
        k = s["key"]
        n, b = sender_stats(ts, k, since14)
        today_b = sum(1 for v in ts["bounced"].values() if v.get("sender") == k and v["date"] == tds)
        if not ts["paused"].get(k):
            if today_b >= int(t["bounce_pause_day"]):
                ts["paused"][k] = f"{tds}: {today_b} bounces today"
            elif n >= 50 and 100.0 * b / n > float(t["bounce_pause_pct"]):
                ts["paused"][k] = f"{tds}: {b} bounces of {n} sent in 14 days"
            elif placement_bad(ts, k):
                ts["paused"][k] = f"{tds}: test copies landed in spam or went missing in 2 of the last 3 checks"
    senders = ready_senders(t, ts, tds, res)
    ids, emailed, sup, replied = everyone()
    qmap = {q["id"]: q for q in run.load("queue.json")}
    cutoff = (td - dt.timedelta(days=int(t["followup_days"]))).isoformat()
    room = {}
    for s in senders:
        k = s["key"]
        done = sum(1 for v in ts["sent"].values() if v["sender"] == k and v["date"] == tds)
        done += sum(1 for v in ts["followups"].values() if v["sender"] == k and v["date"] == tds)
        room[k] = max(0, per_day(t, ts, k, td) - done)
        # follow-ups first: one, in the same thread, from the same person
        for qid, v in sorted(ts["sent"].items(), key=lambda kv: kv[1]["date"]):
            if room[k] <= 0:
                break
            if v["sender"] != k or qid in ts["followups"] or v["date"] > cutoff or not v.get("message_id") or qid not in qmap:
                continue
            if blocked(v["email"], sup, replied):
                continue
            res["items"].append({"key": f"fu:{qid}", "sender": k, "to": v["email"], "tool": "ZOHO_MAIL_MESSAGES_REPLY_TO_EMAIL",
                                 "account": s["composio_account"],
                                 "args": {"accountId": s["account_id"], "region": s.get("region", "in"), "messageId": v["message_id"],
                                          "fromAddress": sender_from(s), "toAddress": v["email"], "subject": "Re: " + v["subject"],
                                          "content": followup_text(qmap[qid], s), "mailFormat": "plaintext"}})
            room[k] -= 1
    # first emails, shared out one by one so every mailbox gets its share of the safest addresses
    queue = iter(ready_queue(sup, replied, ids, emailed))
    active = [s for s in senders if room[s["key"]] > 0]
    while active:
        for s in list(active):
            q = next(queue, None)
            if q is None:
                active = []; break
            subj, body = first_text(q, s)
            res["items"].append({"key": f"first:{q['id']}", "sender": s["key"], "to": q["email"], "subject": subj,
                                 "tool": "ZOHO_MAIL_MESSAGES_SEND_EMAIL", "account": s["composio_account"],
                                 "args": {"accountId": s["account_id"], "region": s.get("region", "in"), "fromAddress": sender_from(s),
                                          "toAddress": q["email"], "subject": subj, "content": body, "mailFormat": "html"}})
            room[s["key"]] -= 1
            if room[s["key"]] <= 0:
                active.remove(s)
    # one copy of each mailbox's first email to one of the founder's own Gmail inboxes (a different one each day),
    # so the session can see where it lands (step 3b) before the next day's emails go out
    seeds = t["seed_inboxes"]
    for i, s in enumerate(senders):
        mine = [it for it in res["items"] if it["sender"] == s["key"] and it["key"].startswith("first:")]
        if mine and seeds:
            seed = seeds[(td.toordinal() + i) % len(seeds)]
            args = dict(mine[0]["args"], toAddress=seed["email"])
            res["items"].append({"key": f"seed:{s['key']}", "sender": s["key"], "to": seed["email"], "seed_account": seed["composio"],
                                 "subject": mine[0]["subject"], "tool": "ZOHO_MAIL_MESSAGES_SEND_EMAIL",
                                 "account": s["composio_account"], "args": args})
    for s in senders:
        k = s["key"]
        nf = sum(1 for it in res["items"] if it["sender"] == k and it["key"].startswith("first:"))
        nu = sum(1 for it in res["items"] if it["sender"] == k and it["key"].startswith("fu:"))
        held = hold_reason(t, ts, k, td)
        res["notes"].append(f"{k}: cap {per_day(t, ts, k, td)} today, {nf} first emails, {nu} follow-ups."
                            + (f" Held below its warm-up level ({ramp(t, ts, k, td)}) because {held[0]}." if held else ""))
    left = len(ready_queue(sup, replied, ids | {it["key"].split(':', 1)[1] for it in res["items"] if it["key"].startswith("first:")}, emailed))
    res["notes"].append(f"{left} website-confirmed churches still waiting after today.")
    for it in res["items"]:
        if not it["key"].startswith("seed:"):
            ts["pending"][it["key"]] = {"date": tds, "to": it["to"], "sender": it["sender"],
                                        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    return finish(a, res, ts, write_state=True)


def finish(a, res, ts, write_state):
    if write_state:
        save(ts)
    json.dump(res, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if write_state:  # a stopped plan never replaces the last real one: reconcile needs it
        json.dump(res, open(os.path.join(HERE, "team_last_plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(json.dumps({"items": len(res["items"]), "notes": res["notes"]}, indent=1))


def cmd_batch(a):
    plan = json.load(open(a.plan, encoding="utf-8"))
    part = plan["items"][a.start:a.start + a.n]
    print(json.dumps([{"tool_slug": it["tool"], "account": it["account"], "arguments": it["args"]} for it in part], ensure_ascii=False))
    print("KEYS (same order): " + json.dumps([it["key"] for it in part]), file=sys.stderr)


# ---------------------------------------------------------------- record
def cmd_record(a):
    """res.json: {key: {"ok": true, "message_id": "..."} | {"ok": false, "error": "..."}}"""
    plan = json.load(open(a.plan, encoding="utf-8"))
    results = json.load(open(a.results, encoding="utf-8"))
    ts = tstate()
    qmap = {q["id"]: q for q in run.load("queue.json")}
    counts = {"sent": 0, "failed": 0, "unknown": 0}
    for it in plan["items"]:
        if it["key"].startswith("seed:"):
            continue
        kind, qid = it["key"].split(":", 1)
        r = results.get(it["key"])
        if r is None:
            counts["unknown"] += 1
            continue  # stays pending: blocks the next plan until the Sent folder is checked
        ts["pending"].pop(it["key"], None)
        if not r.get("ok"):
            counts["failed"] += 1
            continue
        counts["sent"] += 1
        ts["started"].setdefault(it["sender"], plan["date"])
        if kind == "first":
            q = qmap[qid]
            ts["sent"][qid] = {"email": q["email"], "name": q["name"], "county": q["county"], "date": plan["date"],
                               "sender": it["sender"], "subject": it["subject"], "message_id": r.get("message_id")}
        else:
            ts["followups"][qid] = {"email": it["to"], "date": plan["date"], "sender": it["sender"], "message_id": r.get("message_id")}
    if not getattr(a, "reconcile", False):
        ts["runs"].append({"date": plan["date"], **counts})
    save(ts)
    print(json.dumps(counts))


def cmd_reconcile(a):
    """found.json: {"<address>": {"message_id": "..."}} for pending addresses found in the senders' Sent folders.
    Found ones are recorded as sent; the rest are released for a later plan."""
    ts = tstate()
    if not ts["pending"]:
        print(json.dumps({"pending": 0})); return
    found = {k.lower(): v for k, v in json.load(open(a.found, encoding="utf-8")).items()}
    plan = run.load("team_last_plan.json", None) or {"items": []}
    items = [it for it in plan["items"] if it["key"] in ts["pending"]]
    for k in list(ts["pending"]):
        if k not in {it["key"] for it in items}:
            ts["pending"].pop(k)  # no plan to rebuild it from: release it
    save(ts)
    results = {it["key"]: ({"ok": True, **found[it["to"].lower()]} if it["to"].lower() in found else {"ok": False, "error": "not in Sent"})
               for it in items}
    tp, tr = os.path.join(HERE, ".t_plan.json"), os.path.join(HERE, ".t_res.json")
    json.dump({**plan, "items": items}, open(tp, "w")); json.dump(results, open(tr, "w"))
    try:
        cmd_record(argparse.Namespace(plan=tp, results=tr, reconcile=True))
    finally:
        os.remove(tp); os.remove(tr)


def cmd_placement(a):
    """Where today's test copy landed in the founder's Gmail: primary, promotions, updates, spam or missing."""
    ts = tstate()
    ts["placement"].append({"date": today().isoformat(), "sender": a.sender, "seed": a.seed, "where": a.where})
    ts["placement"] = ts["placement"][-200:]
    if placement_bad(ts, a.sender) and not ts["paused"].get(a.sender):
        ts["paused"][a.sender] = f"{today().isoformat()}: test copies landed in spam or went missing in 2 of the last 3 checks"
    save(ts)
    print(json.dumps({"sender": a.sender, "last": [p["where"] for p in ts["placement"] if p["sender"] == a.sender][-5:],
                      "paused": ts["paused"].get(a.sender, "")}))


def cmd_status(a):
    t, ts = tcfg(), tstate()
    td = today()
    since14 = (td - dt.timedelta(days=14)).isoformat()
    ids, emailed, sup, replied = everyone()
    print(json.dumps({
        "enabled": bool(t.get("enabled")), "paused": t.get("paused") or "",
        "senders": {s["key"]: {"address": s.get("address"), "connected": bool(s.get("composio_account") and s.get("account_id")),
                               "cap_today": per_day(t, ts, s["key"], td), "paused": s.get("paused") or ts["paused"].get(s["key"], ""),
                               "sent_bounced_14d": sender_stats(ts, s["key"], since14)} for s in t["senders"]},
        "first_sent": len(ts["sent"]), "followups": len(ts["followups"]), "replies": len(ts["replied"]),
        "optouts": len(ts["suppressed"]), "bounces": len(ts["bounced"]), "pending": len(ts["pending"]),
        "placement_last": {s["key"]: [p["where"] for p in ts["placement"] if p["sender"] == s["key"]][-5:] for s in t["senders"]},
        "ready_churches": len(ready_queue(sup, replied, ids, emailed))}, indent=1))


def cmd_test(a):
    """One sample email to your own address, from that sender. Records nothing."""
    t = tcfg()
    s = {x["key"]: x for x in t["senders"]}[a.sender]
    q = next(q for q in run.load("queue.json") if not run.SPANISH(q) and q.get("salutation"))
    if a.kind == "first":
        subj, body = first_text(q, s)
    else:
        subj, body = "Re: " + first_text(q, s)[0], followup_text(q, s)
    print(json.dumps({"tool_slug": "ZOHO_MAIL_MESSAGES_SEND_EMAIL", "account": s.get("composio_account"),
                      "arguments": {"accountId": s.get("account_id"), "region": s.get("region", "in"), "fromAddress": sender_from(s),
                                    "toAddress": a.to, "subject": "[TEST] " + subj, "content": body, "mailFormat": "html" if a.kind == "first" else "plaintext"}},
                     ensure_ascii=False, indent=1))
    plain = re.sub(r"<[^>]+>", " ", body)
    words = len(re.findall(r"[A-Za-z0-9'’-]+", plain.split(s["name"])[0] if a.kind == "first" else body.split("\n\n" + s["name"])[0]))
    print(f"\n{words} words before the signature", file=sys.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(required=True)
    p = sub.add_parser("inbox"); p.add_argument("--sender", required=True); p.add_argument("--file", required=True); p.set_defaults(f=cmd_inbox)
    p = sub.add_parser("plan"); p.add_argument("--out", required=True); p.set_defaults(f=cmd_plan)
    p = sub.add_parser("batch"); p.add_argument("--plan", required=True); p.add_argument("--start", type=int, default=0); p.add_argument("--n", type=int, default=5); p.set_defaults(f=cmd_batch)
    p = sub.add_parser("record"); p.add_argument("--plan", required=True); p.add_argument("--results", required=True); p.set_defaults(f=cmd_record)
    p = sub.add_parser("reconcile"); p.add_argument("--found", required=True); p.set_defaults(f=cmd_reconcile)
    p = sub.add_parser("placement"); p.add_argument("--sender", required=True); p.add_argument("--seed", required=True)
    p.add_argument("--where", required=True, choices=["primary", "promotions", "updates", "social", "forums", "spam", "missing"]); p.set_defaults(f=cmd_placement)
    p = sub.add_parser("status"); p.set_defaults(f=cmd_status)
    p = sub.add_parser("test"); p.add_argument("--to", required=True); p.add_argument("--sender", required=True)
    p.add_argument("--kind", choices=["first", "followup"], default="first"); p.set_defaults(f=cmd_test)
    a = ap.parse_args(); a.f(a)

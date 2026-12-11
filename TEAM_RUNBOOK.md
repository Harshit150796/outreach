# Church emails from the team's own mailboxes (weekdays)

Founder decisions, Dec 8, 2026: cold email to churches goes only from real people's existing Zoho mailboxes at
coupondonation.com (no new mailboxes, no subdomain), never through Resend, `outreach.coupondonation.com`, Gmail or
Zoho hello@. support@ is kept for the site's own emails and is never used here.

`team.py` decides who gets what; the scheduled Claude session only carries the emails to Zoho through Composio and
writes back what happened. Never change the wording or recipients by hand: the wording in `team.py` was approved
by the founder on Dec 11, 2026, and any change needs a new approval.

- Senders (config.json → `team.senders`): harshit.agrawal@coupondonation.com (Composio `zoho_mail_pekin-benu`) and
  hello@coupondonation.com (Composio `zoho_mail_ungot-snail`, renamed in Zoho to show "Harshit Agrawal" on Dec 8,
  2026). Both are Harshit, who signs the emails and answers the replies. Emails go out as "Harshit Agrawal <address>".
  Srikanth's mailbox is not used (founder, Dec 8, 2026).
- Who: never-emailed churches whose address is shown on the church's own website (`web_checks.json` verdict
  "shown"), the safer addresses first. Spanish-language churches wait until a Spanish wording is approved.
- What: one first email, sent as HTML (founder, Dec 11, 2026; was plain text with no links): a hook, about 80
  words, two links ("book a 30-minute call" to config.json `book_call_url`, "see how CouponDonation works" to
  coupondonation.com), no images or tracking, one easy question. One plain-text follow-up in the same thread after
  4 days with no reply. The wording lives in `team.py`; any change needs the founder's approval.
- How many: per mailbox, 5 a day the first week, 5 more each week, at most 30 (founder, Dec 10, 2026; was 20),
  first emails and follow-ups together. Weekdays only. Kept low because these mailboxes share coupondonation.com with
  the site's sign-in codes.
- Grow only while it lands in Primary (founder, Dec 10, 2026): a mailbox steps up only while its newest test copy
  is in Primary. A copy in Promotions or Updates holds it one step back; spam or missing drops it to 5 a day; over 1%
  bounces in 14 days (once 50 are sent) holds it one step back. The plan's notes say when a mailbox is held and why.
- Warm-up check: each mailbox sends one copy of its first email of the day to one of the founder's own Gmail inboxes
  (`team.seed_inboxes`, a different one each day) and step 3b records where it landed. Spam or missing in 2 of the
  last 3 checks pauses that mailbox. Dec 8, 2026 test from harshit.agrawal@: 3 of 3 in Primary.
- Off switches: `team.enabled` false, `team.paused` "<reason>", or `paused` on one sender. A mailbox also pauses
  itself (team_state.json → `paused`) at 2 bounces in one day or over 2% bounces in 14 days once 50 are sent; a
  person looks at why before clearing it.
- Google Postmaster Tools (postmaster.google.com, founder's Google account) for coupondonation.com: spam rate must
  stay under 0.1%. If it goes above, set `team.paused` and tell the founder.

**Warm-up habits for the people behind the mailboxes:** keep using the mailbox normally (real emails to people who
know you), answer every reply within one working day, and never paste the same text to lists by hand. Replies are
what earn the Primary tab.

## Daily (weekdays), scheduled Claude session

### 0. Repo
```
cd /home/claude/outreach 2>/dev/null && git pull -q origin main || git clone https://github.com/Harshit150796/outreach /home/claude/outreach
cd /home/claude/outreach && git config user.name "outreach-bot" && git config user.email "outreach-bot@users.noreply.github.com"
```
`python3 team.py status`. If `enabled` is false or `paused` is set, report the reason and stop.

### 1. Read each mailbox
For each sender in config.json `team.senders`: `ZOHO_MAIL_MESSAGES_LIST_EMAILS` on its `composio_account`,
`account_id`, `region in`, `limit 100`, `sort_by date`, `sort_order false`, for the Inbox folder and the
Notification folder (ZOHO_MAIL_LIST_FOLDERS gives their ids). Keep messages from the last 3 days, write
`{"from": fromAddress, "subject": subject, "text": summary}` for each to `/tmp/t_inbox_<key>.json` (`[]` is fine), then
`python3 team.py inbox --sender <key> --file /tmp/t_inbox_<key>.json`.

### 1b. Only if status shows pending > 0
For each pending address, `ZOHO_MAIL_SEARCH_MESSAGES` on that sender's connection with `search_key "to:<address>"`.
Write hits dated on or after the pending date as `{"<address>": {"message_id": "..."}}` to `/tmp/t_found.json`, then
`python3 team.py reconcile --found /tmp/t_found.json`. If a search errors, stop and report.

### 2. Plan
`python3 team.py plan --out /tmp/t_plan.json`. If it prints `"items": 0`, report the notes and stop (commit and push
team_state.json first if step 1 changed it). Otherwise commit and push **before sending**:
`git add team_state.json team_last_plan.json && git commit -qm "Team plan $(date -u +%F)" && git pull -q --rebase origin main && git push -q`.

### 3. Send, 5 at a time
`python3 team.py batch --plan /tmp/t_plan.json --start 0 --n 5` prints the exact `tools` array (keys on stderr). Pass
it unchanged to `COMPOSIO_MULTI_EXECUTE_TOOL`. Repeat with `--start 5`, `--start 10`, … Note per key: success and
`data.data.messageId`. Stop sending on an auth, rate, limit or quota error, or more than 1 failure in a batch.

### 3b. Where the test copy landed
For each `seed:<key>` item that was sent: `GMAIL_FETCH_EMAILS` on its `seed_account`, `query "subject:\"<subject>\" newer_than:1d"`,
`include_spam_trash true`, `verbose false`, `include_payload false`, `max_results 3` (if it isn't there yet, check
once more a minute later). Labels → where: SPAM → spam; CATEGORY_PROMOTIONS → promotions; CATEGORY_UPDATES → updates;
INBOX with CATEGORY_PERSONAL (or no category) → primary; not found → missing. Then
`python3 team.py placement --sender <key> --seed <seed email> --where <where>`. If it was in spam, also move it to the
inbox (`GMAIL_ADD_LABEL_TO_EMAIL`: add INBOX, remove SPAM): these are the founder's own inboxes and he wants this mail.

### 4. Record
Write `/tmp/t_results.json` as `{"<key>": {"ok": true, "message_id": "..."}, "<key>": {"ok": false, "error": "..."}}` for
every key attempted (leave out keys never sent; seed keys need no entry).
`python3 team.py record --plan /tmp/t_plan.json --results /tmp/t_results.json`, `python3 team.py status`, then commit and
push team_state.json (pull --rebase first, retry 3 times). The push starts the call list (call-list.yml), so the
churches just emailed can be phoned the same day.

If a send is refused by a permission or safety block (not a Zoho error), don't retry or reword it: leave the emails
pending, commit and push, and put the block in the first line of the report.

### 5. Report
Push one notification: sent per mailbox (first / follow-up), failures, new replies (address and subject, for that
person to answer personally), opt-outs, bounces, any pause, and how many churches are still waiting.

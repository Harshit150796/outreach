# Church emails from the team mailboxes (weekdays)

Founder decision, Dec 8, 2026: cold email to churches goes only from real people's Zoho mailboxes on
**team.coupondonation.com**, never through Resend, `outreach.coupondonation.com`, Gmail or Zoho hello@. Those
landed in spam and weighed on coupondonation.com, the domain the site's sign-in codes and receipts come from.

`team.py` decides who gets what; the scheduled Claude session only carries the emails to Zoho through Composio and
writes back what happened. Never change the wording or recipients by hand: the wording in `team.py` was approved
by the founder on Dec 8, 2026, and any change needs a new approval.

- Senders (config.json → `team.senders`): Harshit Agrawal (harshit@team.coupondonation.com) and Srikanth Guduru
  (srikanth@team.coupondonation.com). Each signs their own emails and answers their own replies.
- Who: never-emailed churches whose address is shown on the church's own website (`web_checks.json` verdict
  "shown"), the safer addresses first. Spanish-language churches wait until a Spanish wording is approved.
- What: one plain-text email (about 60 words, no links, images or tracking, one easy question) and one follow-up in
  the same thread after 4 days with no reply. The booking link (config.json `book_call_url`) goes only into a reply
  to someone who answered.
- How many: per mailbox, 10 a day the first week, 5 more each week, at most 30 (first emails and follow-ups
  together). Weekdays only.
- Each mailbox also sends one copy of its first email of the day to the founder's test inbox (`seed_emails`), to see
  where it lands.
- Off switches: `team.enabled` false, `team.paused` "<reason>", or `paused` on one sender. A mailbox pauses itself
  (team_state.json → `paused`) at 2 bounces in one day or over 2% bounces in 14 days once 50 are sent; a person
  looks at why before clearing it.

## Setup (once)

1. **Zoho plan (founder).** Zoho Mail Admin Console › Subscription › Mail Lite. The free plan allows 5 users and one
   domain, and all 5 are used.
2. **Domain.** Zoho Mail Admin Console › Domains › Add domain: `team.coupondonation.com`. Zoho shows the records to
   add at GoDaddy (coupondonation.com's DNS): a TXT or CNAME to verify, MX (mx.zoho.in, mx2.zoho.in, mx3.zoho.in),
   SPF TXT `v=spf1 include:zoho.in ~all` on `team`, and the DKIM TXT on `<selector>._domainkey.team`. DMARC comes from
   coupondonation.com's own record (`p=quarantine`), which covers the subdomain. Verify all four in Zoho.
3. **Mailboxes.** Zoho Mail Admin Console › Users › Add: harshit@team.coupondonation.com and
   srikanth@team.coupondonation.com, display names "Harshit Agrawal" and "Srikanth Guduru". Each person signs in once,
   sets their own password, and adds the same signature-free setup (team.py writes the signature itself).
4. **Connect each mailbox in Composio** (Zoho Mail), signed in as that mailbox. Put the connection alias in
   `composio_account` and the Zoho account id (ZOHO_MAIL_LIST_ACCOUNTS on that connection) in `account_id`.
5. **Test.** `python3 team.py test --to <founder test inbox> --sender harshit` prints one email to send through
   `COMPOSIO_MULTI_EXECUTE_TOOL`; check it lands in Primary and reads right. Same for srikanth.
6. **Google Postmaster Tools** (postmaster.google.com, founder's Google account): add coupondonation.com (it may
   verify at once through the existing Search Console record) and team.coupondonation.com. Check weekly: spam rate
   must stay under 0.1%. If it goes above, set `team.paused` and tell the founder.
7. Set `team.enabled` to true and clear `team.waiting_for`. The founder schedules the weekday session.

**Warm-up habits for the people behind the mailboxes:** use the mailbox normally from day one (a few real emails a
day to people who know you), answer every reply within one working day, and never send the same text by hand to
lists. Replies are what earn the Primary tab.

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

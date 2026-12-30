# Elvin

**Elvin makes secure apps on the Fly.** Your personal agent for building, understanding and staying safe. Ask for an app, and Elvin builds it. Send a suspicious link or file, and Elvin checks it. Each job runs on its own computer, never yours.

Code written by AI and files sent by strangers have the same problem: neither should run on your own device. Elvin gives each one its own Sprite.

Built for [Fly.io Hack-mas 2026](https://fly.io/hackmas/) on Sprites 2, by one person.

- Live: `https://http--hm-hub--default--aditya-shukla-772.sprites.app` (guests need no sign-in)
- Sample apps, open to anyone: a globe of paintings, a history timeline, timesheets and payroll for a team of 30 invented people, explainer videos, medicines, policies and spending, all linked from the home page
- Numbers: see [Numbers](#numbers) below, measured on our own accounts

## What Elvin does

**Makes small apps.** Ask in one sentence, typed or spoken. Elvin writes the app, tests it, repairs what fails, and gives it its own Sprite with a deny-all or allowlisted network. A change is tried on a fork of the live app with its data, then kept or dropped. Undo puts the last version back, and "Back to last night" restores the nightly checkpoint. An app can keep records, draw charts and 3D scenes, use AI, read aloud and take spoken entries.

**Tests its own apps for leaks.** Security Test copies an app onto a Sprite of its own and runs hostile code in the copy. The code tries to send a made-up secret out, reach the other Sprites and change its own network lock, then deletes every file it can. The copy is put back from a checkpoint and thrown away. The real app is only read.

**Checks what people send you.**

| You send | What happens on a fresh Sprite |
| --- | --- |
| A link | A real browser opens it, records where it really goes and what it asks for, types nothing, takes a picture |
| A QR code | The code is decoded, and a payment code is named as one |
| A file or app | Opened with no internet at all. Archives and hidden text are inspected. App files are read, never installed |
| An email | Sender, reply address, links and attachments are checked, each the same way |
| A money offer | Plain arithmetic, no model |

Code decides the verdict from what it saw. The model only words it. The Sprite is destroyed when the answer is ready.

**Knows your papers.** Upload a policy or a bill in the chat. It is scanned on a sealed Sprite first, you see what Elvin read, and it is saved only after you approve. Then you can:

- ask about it, and get an answer with the page it came from
- have a payment message compared with it, field by field: policy number, due date, amount, phone number

The original is kept in your own Box folder. Pinecone finds the right page. Send the same trick again and it is recognised.

## Why this needs Sprites

| Sprites feature | The job it does here |
| --- | --- |
| Fork from a checkpoint | One fresh computer per check, one per app, one per proposed change, one per security test. A check starts in about 2 seconds |
| Egress policy enforced on the host | Apps and file checks cannot reach the internet. The app's permission card has a button that tries, and shows the refusal |
| Service grants by label | An app can read its owner's documents service and nothing else. Asking for another person's folder is refused by the platform, not by our code |
| Connectors | Box, Deepgram, Pinecone, AgentMail and WorkOS are reached through the gateway. No key is on any Sprite. Each connector is limited to one Sprite name prefix |
| Narrow token | The hub holds one token limited to names starting `hm-x-`. It cannot touch the hub, the builder or the records Sprite, cannot change labels, spend limits or grants |
| Checkpoint and restore | Nightly copies of every app, and the "back to last night" button |
| Automations | Mail is polled every five minutes, apps are checkpointed at 03:30, guest apps are deleted after a day |
| Spend limits | Every standing Sprite has one |
| Sleep and wake | Everything sleeps between uses. You pay for minutes, not days |

## The computers

| Sprite | Holds | May call | Internet |
| --- | --- | --- | --- |
| `hm-hub` | Sessions, the registry, screenshots, audio | Deepgram, Pinecone, AgentMail, WorkOS, the builder, records, apps | Only the Sprites API |
| `hm-builder` | No personal data | The model | None |
| `hm-records` | A text cache | Box | None |
| `hm-x-template-app-*` | The app kit | Nothing | None |
| `hm-x-app-*` | One app's code and SQLite file | Its owner's documents service, if allowed | None, or only the sites it was made with |
| `hm-x-template-check`, `-sealed` | The checker and a browser | Nothing | Open, or none |

## How it works

- `hub/`: FastAPI on the hub. Sign-in with WorkOS AuthKit using PKCE, so no secret exists on any Sprite. Voice in and out through the Deepgram connector. Checks and builds run in threads and the page polls.
- `checker/run.py`: Playwright for pages, zbar for QR codes, pyaxmlparser for app files, poppler for PDFs, the standard library for email. Every verdict is a code rule in `classify_url`, `check_file`, `check_qr`, `check_email`.
- `hub/papers.py`: compares a message with the facts in a saved paper. Plain code, no model.
- `builder/server.py`: standard library HTTP service. The only process that calls the model. Writes `app.py`, `checks.json` and `about.json` from the kit documentation.
- `kit/`: the app kit every generated app is written against. Tables, forms, totals, spoken entries, reading aloud, AI answers, and a documents reader. One SQLite file per app. In a public sample, each visitor gets a private copy of that file for two days.
- `records/server.py`: one service per person, each bound to one Box folder, plus one for the hub.
- `samples/`: an invented insurer's policy, an altered copy, and three text messages, used for testing and the guest demo.
- `ops/setup.py`: creates or updates everything from this repo. `ops/checks/`: the platform and connector checks run before building.

## Numbers

Measured on our own accounts in December 2026.

| Measure | Value |
| --- | --- |
| Fork to first HTTP answer | 7.2 s |
| Link check, request to spoken verdict | 11 s |
| Sealed file check | about 13 s |
| Pasted message, compared with your papers | about 15 s |
| Screenshot of a message, read and compared | about 33 s |
| Question about a saved paper | about 4 s |

## What it does not do

- A forwarded email loses its original routing headers, so sender authentication is only checked when the message is forwarded as an attachment.
- Elvin never calls anything safe. It says "nothing suspicious found" and lists what it checked.
- Payment QR codes are read in UPI and EMV formats. Others are shown as text.
- Sprites run in Virginia, so pages feel slower from far away.
- Generated apps are small, and reach only the sites they were made with, or none.
- Removing a paper makes Elvin forget it. The file itself stays in your Box folder.

## Run your own

1. Create a Fly.io organization on Sprites 2 and a Sprites token. Add connectors for Claude or OpenRouter, Deepgram, Pinecone, Box, AgentMail and a Custom API connector for `https://api.workos.com`, each limited to the Sprite name prefix named in `ops/setup.py`.
2. Copy `.example.env` to `.env` and fill it in.
3. `python3 ops/setup.py`
4. Add `https://<your hub url>/auth/callback` under Redirects in your WorkOS application.
5. `python3 -m unittest discover -s tests`

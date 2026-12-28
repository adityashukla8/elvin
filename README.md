# Elf on the Shelf

**My mum, my dad and I each say "Hey Elf" to the same page. Anything a stranger sends us is opened on a throwaway computer that holds nothing of ours. Any small app we ask for runs on its own computer with the internet switched off.**

Built for [Fly.io Hack-mas 2026](https://fly.io/hackmas/) on Sprites 2, by one person, for one family.

- Live: `https://http--hm-hub--default--aditya-shukla-772.sprites.app` (guests need no sign-in)
- Video: coming
- Numbers: see [Numbers](#numbers) below, measured on our own accounts

## Two things Elf does

**Hey Elf, is this legit?** Paste a link, a message, or attach a picture of a QR code, a file, or a forwarded email.

| You send | What happens on a fresh Sprite | What you hear |
| --- | --- | --- |
| A link | A real browser opens it, records where it really goes and what it asks for, types nothing, takes a picture | "This is not your bank. The site is nine days old and asks for your card PIN." |
| A QR code | The code is decoded. A payment code is named as one | "This code asks you to pay 2,500 to a stranger. You never scan a code to receive money." |
| A file | Opened on a Sprite with no internet at all. App files are read, never installed | "Do not install. It asks to read your text messages." |
| An email | Sender, reply address, links and attachments are checked, each the same way | "Says it is Amazon but was sent from another address, and its link imitates Amazon." |
| A money offer | Plain arithmetic, no model | "That is about 5.7 percent a year. The same money in a deposit at 7 would be more." |

Code decides the verdict from what it saw. The model only puts the facts into two spoken sentences, and when the model is unavailable the facts are read out as they are. The Sprite is destroyed as soon as the answer is ready.

**Hey Elf, make me an app.** "A list of where all our accounts and policies are, and who to call." Two minutes later it exists on its own Sprite, forked from a template, with the host blocking every outbound address. Changes are tried on a fork of the live app with its data, shown beside the current one, and kept only on a yes. Undo puts the last version back. "Back to last night" restores the nightly checkpoint.

## Why this needs Sprites

| Sprites feature | The job it does here |
| --- | --- |
| Fork from a checkpoint | One fresh computer per check, one per app, one per proposed change. A check starts in about 2 seconds |
| Egress policy enforced on the host | Apps and file checks cannot reach the internet. The app's permission card has a button that tries, and shows the refusal |
| Service grants by label | An app of Dad's can read Dad's documents service and nothing else. Mum's app asking for Dad's folder is refused by the platform, not by our code |
| Connectors | Box, Deepgram, Pinecone, AgentMail and WorkOS are reached through the gateway. No key is on any Sprite. Each connector is limited to one Sprite name prefix |
| Narrow token | The hub holds one token limited to names starting `hm-x-`. It cannot touch the hub, the builder or the records Sprite, cannot change labels, spend limits or grants |
| Checkpoint and restore | Nightly copies of every app, and the "back to last night" button |
| Automations | Mail is polled every five minutes, apps are checkpointed at 03:30, guest apps are deleted after a day |
| Spend limits | Every standing Sprite has one |
| Sleep and wake | Everything sleeps between uses. The family pays for minutes, not days |

## The computers

| Sprite | Holds | May call | Internet |
| --- | --- | --- | --- |
| `hm-hub` | Sessions, the registry, screenshots, audio | Deepgram, Pinecone, AgentMail, WorkOS, the builder, records, apps | Only the Sprites API |
| `hm-builder` | Nothing of the family's | The model | None |
| `hm-records` | A text cache | Box | None |
| `hm-x-template-app` and four owner forks | The app kit | Nothing | None |
| `hm-x-app-*` | One app's code and SQLite file | Its owner's documents service, if allowed | None |
| `hm-x-template-check`, `-sealed` | The checker and a browser | Nothing | Open, or none |

## How it works

- `hub/`: FastAPI on the hub. Sign-in with WorkOS AuthKit using PKCE, so no secret exists on any Sprite. Voice in and out through the Deepgram connector. Checks and builds run in threads and the page polls.
- `checker/run.py`: Playwright for pages, zbar for QR codes, pyaxmlparser for app files, poppler for PDFs, the standard library for email. Every verdict is a code rule in `classify_url`, `check_file`, `check_qr`, `check_email`.
- `builder/server.py`: standard library HTTP service. The only process that calls the model. Writes `app.py`, `checks.json` and `about.json` from the kit documentation.
- `kit/`: the app kit every generated app is written against. Tables, forms, totals, a voice entry button, and a documents reader. One SQLite file per app.
- `records/server.py`: one service per family member, each bound to one Box folder, plus one for the hub.
- `ops/setup.py`: creates or updates everything from this repo. `ops/checks/`: the platform and connector checks run before building.

## Numbers

Measured on our own accounts. Updated daily until the deadline.

| Measure | Value |
| --- | --- |
| Fork to first HTTP answer | 7.2 s |
| Link check, request to spoken verdict | 11 s |
| Sealed file check | 8 s |
| Checks that could not run | listed on the board |
| First-try app builds | pending |

## What it does not do

- A forwarded email loses its original routing headers, so sender authentication is only checked when the message is forwarded as an attachment.
- Elf never calls anything safe. It says "nothing suspicious found" and lists what it checked.
- Payment QR codes are read in UPI and EMV formats. Others are shown as text.
- Sprites run in Virginia, so pages feel slower from far away.
- Generated apps are small: one page, one or two tables, no internet.

## Run your own

1. Create a Fly.io organization on Sprites 2 and a Sprites token. Add connectors for Claude or OpenRouter, Deepgram, Pinecone, Box, AgentMail and a Custom API connector for `https://api.workos.com`, each limited to the Sprite name prefix named in `ops/setup.py`.
2. Copy `.example.env` to `.env` and fill it in.
3. `python3 ops/setup.py`
4. Add `https://<your hub url>/auth/callback` under Redirects in your WorkOS application.
5. `python3 -m unittest discover -s tests`

## License

MIT

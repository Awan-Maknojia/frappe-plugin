---
name: frappe-user-guide
description: Write a simple step-by-step guide with real screenshots for the people who use a Frappe / ERPNext site - client staff, sales, HR, store, accounts. Does the task in a real browser and makes one HTML file and a PDF, in the language the user wants. Use when the user says "user guide", "user manual", "training document", "how-to for staff", "document this feature for the client". v15 and v16.
license: MIT
---

# User guides for the people who do the work

The reader is not technical and wants to finish one task. One guide is one task of one role, at most about 12 steps. For a whole app, make several guides.

## 1. Ask

Unless already clear: who reads it (role), which task, which language, and any special names the company uses.

## 2. Use a safe site with believable data

The script really creates and submits documents, so never use a site with real data. Use a test site with the same apps, `mute_emails` on, and invented but believable names: no real customers, prices or staff in the pictures. Log in as a person with **that role**, not as Administrator, or the pictures show buttons the reader does not have. The user starts the bench; do not run `bench start`.

## 3. Learn the task

Read the DocType, its client script and permissions, and do the task once. Note what is required, what cannot be undone, what the reader can get wrong, and what happens next. Do not describe anything you have not seen on the screen.

## 4. Write the steps

Copy `examples/lab_request_guide.json`. Each step has `say`, one action, and if useful `tip`, `part` (starts a chapter) or `"picture": false`.

| Action | Meaning |
| --- | --- |
| `"list": "Sales Order", "mark": "Add Sales Order"` | Open the list, mark a button |
| `"new": "Sales Order"` | Open an empty form |
| `"open": "Sales Order"` | Open the newest one, or give `name` |
| `"fill": {"title": "..."}` | Fill in fields |
| `"row": "items", "values": {...}` | Add a table row (`index` changes an existing one) |
| `"save": true`, `"submit": true` | Save, submit |
| `"click": "Create > Delivery Note"` | A page button or menu item |
| `"look": "status"` | Show a field, or `true` for the whole screen |

How to write `say`:

- One action per step, starting with what to do. Names of buttons and fields in `**bold**`, exactly as on the screen.
- Everyday words. No "DocType", "docstatus", "child table", "submit the document to the server".
- Before anything that cannot be undone, say so.
- End with what happens next and who does it.
- `problems`: the two to five mistakes people really make, with the way out.

For another language, write all texts in it, set `lang`, `labels` (`step`, `tip`, `problems`, `contents`) and for Arabic or Urdu `"dir": "rtl"`. Switch the test user's language too, so the pictures match the words.

## 5. Make it

    nvm use 24                     # needs Node 20 or newer, also on a v15 bench
    npm i playwright-core          # in a scratch folder, never in the bench
    FRAPPE_PASSWORD=... node <this skill>/scripts/make_guide.mjs --modules <scratch>/node_modules \
      --url http://127.0.0.1:PORT --site SITE --user PERSON --guide guide.json --out FOLDER

It does every step and marks the place in red. If a step fails, no guide is written: look at `stopped.png` and fix the step. If the feature itself is broken, tell the user instead of writing around it.

## 6. Check

Look at every page of the PDF: does each picture match its sentence, is the red mark in the right place, is anything private visible, is text cut off? Then read it as somebody who has never seen the system. Fix and run again.

Give the user `guide.html` (one file, works offline, can be emailed) and `guide.pdf`, and say which version of the app it shows. Keep `guide.json` with the app: after a change of the screens, run it again for new pictures.

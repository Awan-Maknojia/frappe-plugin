---
name: frappe-documentation
description: Explain a Frappe / ERPNext app, module or DocType in plain words and make a PDF of it with the company's letterhead and footer on every page. Use when the user says "explain this module", "explain this app", "explain this DocType", "documentation", "document this module", "make a PDF of this", or needs a module description for a client. v15 and v16. For step-by-step instructions with screenshots use frappe-user-guide.
license: MIT
---

# Explain a module, as a PDF on the company's letterhead

"Explain this module" gives two things: a short explanation in the chat, and the PDF.

## 1. What and for whom

Find the app and module; ask only if several fit. The reader is the client or a manager, unless the user says developer. Language: the one the user asks for, else English.

## 2. Letterhead

Look for `~/.config/frappe-documentation/letterhead.json`. If it exists, use it and say which company it is for. If the user has several companies, there is one file for each: `letterhead-<company>.json`.

If there is none, ask once: company name, address, phone and email, footer text, logo file (optional). **Never invent** an address, phone or registration number; leave out what is missing. Copy the logo next to the JSON and save, so it is not asked again:

```json
{
  "company": "Company Name",
  "tagline": "optional",
  "logo": "logo.png",
  "address": ["Street, City", "Phone", "Email"],
  "footer": ["Company Name | website", "Confidential"],
  "color": "#1f4e79"
}
```

- A complete letterhead picture: `"header_image": "header.png"` instead of logo, tagline and address.
- Other language: `"lang"`, `"page_word"`, and `"dir": "rtl"` for Arabic or Urdu.
- The site may already have one, in the **Letter Head** DocType. Offer to take the picture and footer from there.
- Never put this file or the logo in a public repository.

## 3. Collect the facts

    python3 <this skill>/scripts/facts.py apps/APP [--module "Name"] [--doctype "Name"]

Then read the code of the important parts: controllers, client scripts, `hooks.py`, reports, scheduled jobs. Write only what the code shows. If the purpose of something is not clear, ask or leave it out; do not guess. Test and demo DocTypes: leave out and mention it in the chat.

## 4. Write

Plain words, short sentences. In this order, leaving out what does not apply:

1. **Title**, one line below: app, version, date
2. **In short**: what it is for and who uses it, 3 to 5 sentences
3. **How it works**: the way from start to end, as a flow and then in words
4. **Who does what**: table of roles and what they may do
5. **The documents**: for each, one paragraph, then a table of the fields people fill in (field, meaning, required). Not every technical field
6. **What the system does by itself**: checks, calculations, status changes, mails, nightly jobs
7. **Reports and prints**
8. **Connections** to ERPNext or other systems
9. **Good to know**: what cannot be undone, limits

For a client: no file names, function names, passwords, server names or known security problems. For a developer, add a chapter with files, hooks and overrides.

Write it as HTML without `<html>`, scripts or own colours. Escape `<` and `&` in values.

| For | Write |
| --- | --- |
| Line below the title | `<p class="sub">` |
| Flow | `<div class="flow"><div>Request<small>Ward staff</small></div><div>Collect<small>Lab</small></div></div>` |
| Table | `<table><thead><tr><th>..</th></tr></thead><tbody>..</tbody></table>` |
| Remark, warning | `<div class="note">`, `<div class="warn">` |

`examples/lab_desk.html` shows the length and tone.

## 5. Make the PDF

    nvm use 24                     # needs Node 20 or newer, also on a v15 bench
    npm i playwright-core          # in a scratch folder, never in the bench
    node <this skill>/scripts/make_pdf.mjs --modules <scratch>/node_modules --content text.html \
      --letterhead ~/.config/frappe-documentation/letterhead.json --out "FOLDER/Module name.pdf"

Default folder: the user's Desktop. Do not overwrite an existing PDF without asking; add the date to the name.

## 6. Check, then give it

Open **every page** as a picture (`pdftoppm -r 60 -png`): letterhead and footer on each page and not over the text, logo sharp, no table cut off, no heading alone at the bottom, no nearly empty last page. Compare names and roles in the text with the output of `facts.py`. Fix and make it again.

Give the user the full path, and the short explanation in the chat. Say what was left out or unclear.

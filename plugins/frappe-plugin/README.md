# Frappe Plugin

Twelve skills for Frappe / ERPNext v15 and v16 on Ubuntu or Debian.

| Skill | Say |
| --- | --- |
| install-frappe | "install frappe" |
| install-frappe-app | "install erpnext" |
| frappe-code | "make a DocType for ..." |
| frappe-test | "test this like a user" |
| frappe-load-test | "test with 1000 users" |
| frappe-backup | "backup my site" |
| frappe-update | "update bench" |
| frappe-fix | paste an error, or "site not opening" |
| frappe-user-guide | "make a user guide" |
| frappe-documentation | "explain this module" (PDF with your letterhead) |
| frappe-security | "security check" |
| frappe-speed | "this report is slow" |

## Install

In Claude Code, one line at a time, then restart it:

    /plugin marketplace add Awan-Maknojia/frappe-plugin
    /plugin install frappe-plugin@frappe-tools

To update later:

    /plugin marketplace update frappe-tools

## Good to know

- Test new features on a test site, never on a site with real data.
- Passwords are typed in your own terminal, never in the chat.
- Every backup is checked, but keep a copy on another disk as well.

## Licence

MIT, see [LICENSE](LICENSE).

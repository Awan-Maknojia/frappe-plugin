---
name: install-frappe
description: Install Frappe Framework v15 or v16 on Ubuntu or Debian - system dependencies, bench and a first site. Asks V15 or V16 first, installs only what is missing, then has the user enter the database root and Administrator passwords at hidden terminal prompts. Use when the user says "install frappe", "setup frappe", "install frappe dependencies", "install bench", or wants a machine made ready for Frappe v15 or v16.
license: MIT
---

# Install Frappe

Always do the whole job, in this order:

1. Ask the questions (step 1).
2. Install **all** dependencies and verify them (steps 2 to 5).
3. Only when every dependency is OK: create the bench and the site, then report (steps 6 to 8). **Never run `bench start`**; the user starts the bench.

Do not start the bench steps while a dependency is missing, and do not stop after the dependencies. Stop there only if the user asked for dependencies only.

## 1. Ask first

Before running any command, use AskUserQuestion: **"Which Frappe version do you want to install dependencies for?"** with the options **V15** and **V16**. Skip the question only if the user already named the version in their request. Never pick one for them.

In the same AskUserQuestion call, also ask:

- **Bench folder:** suggest `~/frappe-bench-v15` or `~/frappe-bench-v16`. It must not exist yet; if it does, ask for another name.
- **Site name:** suggest `v15.localhost` or `v16.localhost`.

Then tell the user which passwords they will be asked for:

| Password | When | Where it is typed |
|---|---|---|
| Linux (sudo) | Only if system packages are missing | Their terminal |
| MariaDB root | Set on a fresh MariaDB; the existing one otherwise | Their terminal |
| Frappe Administrator | New, chosen when the site is created | Their terminal |

**Passwords never go through chat.** Do not ask for them with AskUserQuestion, and do not put them in a command, a file or `--db-root-password` / `--admin-password`: chat transcripts, shell history and `bench.log` would keep them. If the user pastes one in chat anyway, do not repeat or use it; suggest changing it.

| | V15 | V16 |
|---|---|---|
| Python | 3.11 | 3.14 (required) |
| Node | 18 | 24 (minimum) |
| MariaDB | 10.6 or newer | 11.8 |
| Redis | 6+ | 6+ |
| Yarn | 1.22 (classic) | 1.22 (classic) |
| PDF | wkhtmltopdf 0.12.6 patched qt | the same, plus Chromium through bench |
| Branch | `version-15` | `version-16` |

In the commands below, set these at the start of every Bash call that uses them, because variables do not carry over between calls:

- V15: `PY=3.11 NODE=18`
- V16: `PY=3.14 NODE=24`

## 2. Check the machine

```bash
. /etc/os-release; echo "$PRETTY_NAME $(dpkg --print-architecture)"; id -un
export NVM_DIR="$HOME/.nvm"; [ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh" --no-use
export PATH="$HOME/.local/bin:$PATH"
dpkg-query -W -f='${Package} ${Status}\n' git curl build-essential pkg-config libmariadb-dev mariadb-server mariadb-client redis-server cron xvfb libfontconfig1 2>&1
mariadb --version; redis-server --version; wkhtmltopdf --version
apt-cache policy mariadb-server | grep Candidate
uv --version && uv python find --no-project $PY
command -v nvm && nvm version $NODE && nvm exec --silent $NODE yarn --version
bench --version
sudo -n true && echo "sudo ok" || echo "sudo needs a password"
```

- Supported: Ubuntu 24.04+ and Debian 13+. On anything else, tell the user and stop.
- Do not run as root. uv, nvm and bench belong to the normal user who will own the bench.
- Show a short table of what is installed, what is missing and what will be installed. Then continue with the missing items only. If nothing is missing, go to step 5.

**Protect what already exists:**

- MariaDB already installed: never upgrade, downgrade, reinstall or reconfigure it as part of this skill, since existing sites live in it. If its version does not match the table, explain that and let the user decide after a backup. V15 on MariaDB 10.9 or newer, including 11.8, only prints an "untested version" warning.
- Do not change the default Python or an existing nvm default. V15 and V16 can live side by side.
- Never remove existing benches, packages or databases.

## 3. System packages (sudo)

If sudo needs a password, do not try to work around it and never ask for the password in chat. Put the needed commands in one block, ask the user to run it in their own terminal, and check again when they say it is done. Leave out packages that are already installed.

```bash
sudo apt-get update
sudo apt-get install -y git curl build-essential pkg-config libmariadb-dev redis-server cron xvfb libfontconfig1
```

**MariaDB, only if no server is installed:**

- V15: use the distribution package.
- V16: use the distribution package if the apt candidate is 11.8. Otherwise add the official MariaDB repository first:

```bash
curl -fsSL https://r.mariadb.com/downloads/mariadb_repo_setup -o /tmp/mariadb_repo_setup
sudo bash /tmp/mariadb_repo_setup --mariadb-server-version=mariadb-11.8
sudo apt-get update
```

Then, for both:

```bash
sudo apt-get install -y mariadb-server mariadb-client
sudo systemctl enable --now mariadb
```

After a fresh MariaDB install, the user must run `sudo mariadb-secure-installation` in their own terminal and set a root password. `bench new-site` asks for it later. Never choose, print or store that password.

**wkhtmltopdf, only if `wkhtmltopdf --version` does not say `with patched qt`:** the distribution package lacks the patch, so print headers and footers break. Use the upstream package (`jammy` for Ubuntu, `bookworm` for Debian):

```bash
. /etc/os-release; [ "$ID" = debian ] && REL=bookworm || REL=jammy
DEB="wkhtmltox_0.12.6.1-3.${REL}_$(dpkg --print-architecture).deb"
curl -fL "https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/$DEB" -o "/tmp/$DEB"
sudo apt-get install -y "/tmp/$DEB"
```

## 4. Python, Node, Yarn and bench (no sudo)

Run only the parts that are missing.

```bash
# uv and Python
command -v uv || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv python install $PY
```

```bash
# nvm, Node and Yarn
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] || curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
. "$NVM_DIR/nvm.sh" --no-use
nvm install $NODE
nvm exec $NODE npm install -g yarn
```

```bash
# bench CLI: skip if bench already works, however it was installed
export PATH="$HOME/.local/bin:$PATH"
command -v bench || uv tool install frappe-bench
```

If a command fails, stop, show the real error and fix the cause before going on.

## 5. Verify and report

Run the check from step 2 again, plus `systemctl is-active mariadb`. A stopped `redis-server` service is fine, because each bench starts its own Redis; only the binary is needed.

Report a table of each dependency with the version found and OK or missing. Say "ready" only if every row is OK.

Then go straight on to step 6.

## 6. Create the bench

No password needed. This takes several minutes, so run it in the background. Set `BRANCH` to `version-15` or `version-16`, and `BENCH_DIR` to the chosen folder as an absolute path.

```bash
export NVM_DIR="$HOME/.nvm"; . "$NVM_DIR/nvm.sh" --no-use
export PATH="$HOME/.local/bin:$PATH"
nvm use $NODE
bench init --frappe-branch $BRANCH --python "$(uv python find --no-project $PY)" "$BENCH_DIR"
```

## 7. Create the site (asks for the passwords)

The prompts are hidden and need a real terminal, so the user runs this; do not run it yourself. Replace the placeholders with the real values, give it as one block, and ask the user to paste it into **their own terminal**:

```bash
. ~/.nvm/nvm.sh && nvm use NODE_VERSION
cd BENCH_DIR
bench new-site SITE_NAME --set-default
```

Explain the prompts before they start:

1. `Enter mysql super user [root]:` (V16 only): press Enter.
2. `MySQL root password:` the MariaDB root password.
3. `Set Administrator password:` a new password for logging in to Frappe as `Administrator`. V15 asks for it twice. **V16 asks only once, so type it carefully.**

Nothing appears on screen while typing; that is normal.

If it fails:

- `Access denied for user 'root'`: the password is wrong, or root has none. Do not reset an existing root password without the user's clear agreement, because other benches may use it.
- Redis connection error: ask the user to run `bench start` in a second terminal, then try again.
- Site already exists: never add `--force` without asking, since it wipes that site's database.
- Forgotten Administrator password: the user runs `bench --site SITE_NAME set-admin-password` with no password on the line, so that it prompts.

## 8. Finish

When the user says it is done, check with `ls BENCH_DIR/sites/SITE_NAME/site_config.json` (do not print the file, it holds the database password). Do not start the bench. Tell the user it is ready, and how to use it:

- Start it when they want: `bench start` in the bench folder, in their own terminal.
- Open `http://SITE_NAME:PORT`, using `webserver_port` from `sites/common_site_config.json`, and log in as `Administrator`.
- V16: `bench setup-chrome` downloads Chromium for PDFs.

If a command here no longer works, check https://docs.frappe.io/framework/user/en/installation and the `pyproject.toml` and `package.json` of the matching Frappe branch.

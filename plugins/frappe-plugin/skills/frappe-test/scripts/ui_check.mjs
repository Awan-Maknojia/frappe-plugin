#!/usr/bin/env node
// Use a Frappe desk like a person: log in, open pages, type into a form, click, look at the result.
// Reports script errors, failed requests, error dialogs, wrong values and sideways scrolling, and saves screenshots.
//
//   npm i playwright-core                      (in a scratch folder, not in the bench)
//   FRAPPE_PASSWORD=... node ui_check.mjs --modules <scratch>/node_modules --url http://127.0.0.1:8000 \
//        --site my.test --user someone@example.com --scenario ui.json --out <scratch>/shots
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";

const { values: args } = parseArgs({
	options: Object.fromEntries(
		["modules", "url", "site", "user", "scenario", "out"].map((name) => [name, { type: "string" }])
	),
});
for (const name of ["modules", "url", "user", "scenario", "out"]) {
	if (!args[name]) throw new Error(`--${name} is required`);
}
if (!["localhost", "127.0.0.1"].includes(new URL(args.url).hostname)) {
	throw new Error("REFUSED: this creates real documents, so only a server on this machine is allowed");
}
if (!process.env.FRAPPE_PASSWORD) throw new Error("Set FRAPPE_PASSWORD");

const { chromium } = createRequire(resolve(args.modules, "x.js"))("playwright-core");
const scenario = JSON.parse(readFileSync(args.scenario, "utf8"));
const problems = [];
let place = "login";
let expected_error = null;
const problem = (text) => problems.push(`${place}: ${text}`);

mkdirSync(args.out, { recursive: true });
const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL || "chrome" });
const context = await browser.newContext({
	viewport: { width: 1366, height: 800 },
	extraHTTPHeaders: args.site ? { "X-Frappe-Site-Name": args.site } : {},
});
const page = await context.newPage();
page.setDefaultTimeout(20000);

page.on("pageerror", (error) => problem(`script error: ${error.message}`));
page.on("response", (response) => {
	const url = new URL(response.url());
	if (response.status() < 400 || url.pathname.startsWith("/socket.io")) return;
	if (expected_error && [403, 409, 417].includes(response.status())) return; // the refusal we asked for
	problem(`HTTP ${response.status()} ${url.pathname}`);
});

const idle = () =>
	page.waitForFunction(
		() => !window.frappe?.request?.ajax_count && !document.querySelector("#freeze.in, #freeze.show"),
		null,
		{ polling: 100 }
	);

async function settle() {
	await page.waitForTimeout(400);
	await idle();
	const dialog = page.locator(".modal.show .modal-content:has(.indicator.red)").first();
	const text = (await dialog.count()) ? (await dialog.innerText()).trim().replace(/\s+/g, " ") : "";
	if (expected_error) {
		if (!text.includes(expected_error)) problem(`expected an error about "${expected_error}", got "${text}"`);
	} else if (text) {
		problem(`error dialog: ${text.slice(0, 200)}`);
	}
	expected_error = null;
	if (text) {
		// Bootstrap ignores "hide" while the dialog is still sliding in, so keep asking.
		await page.waitForFunction(
			() => {
				window.jQuery(".modal.show").modal("hide");
				return !document.querySelector(".modal.show");
			},
			null,
			{ polling: 300 }
		);
		await page.waitForTimeout(300);
	}
}

async function look(name) {
	for (const [label, width] of [["desktop", 1366], ["phone", 390]]) {
		await page.setViewportSize({ width, height: 800 });
		await page.waitForTimeout(500);
		const extra = await page.evaluate(
			() => document.documentElement.scrollWidth - document.documentElement.clientWidth
		);
		if (extra > 2) problem(`${label}: page is ${extra}px wider than the screen`);
		await page.screenshot({ path: join(args.out, `${name}-${label}.png`) });
	}
	await page.setViewportSize({ width: 1366, height: 800 });
	await page.waitForTimeout(300);
}

const route = (path) => page.evaluate((parts) => window.frappe.set_route(parts), path);
const form = () => page.locator(".page-container:visible .form-layout").first();
const field = (name) => form().locator(`.frappe-control[data-fieldname="${name}"]:visible`).first();

async function type(control, value, leave = (input) => input.press("Tab")) {
	const input = control.locator("input:visible, textarea:visible, select:visible, .ql-editor:visible").first();
	await input.waitFor();
	if ((await input.evaluate((node) => node.tagName)) === "SELECT") return input.selectOption(value);
	await input.fill(value);
	if (await input.evaluate((node) => Boolean(node.closest(".awesomplete")))) {
		await control.locator(".awesomplete li").first().waitFor();
		await page.waitForTimeout(300);
	}
	await leave(input);
}

const head_button = (text) => page.locator(".page-container:visible .page-head button:visible", { hasText: text });
// Newer v16 releases draw the menu outside the page head
const menu_item = (text) => page.locator(".dropdown-menu a:visible, [role=menuitem]:visible", { hasText: text });

const actions = {
	async fill(step) {
		await type(field(step.fill), step.value);
	},
	async row(step) {
		const grid = form().locator(`.frappe-control[data-fieldname="${step.row}"]`).first();
		const rows = grid.locator(".grid-body .rows > .grid-row");
		// A new document may start with one empty row: use it before adding another.
		const used = await page.evaluate(
			([table, names]) =>
				(window.cur_frm.doc[table] || []).filter((row) => names.some((name) => row[name] && row.__edited)).length,
			[step.row, Object.keys(step.values)]
		);
		if ((await rows.count()) <= used) await grid.locator(".grid-add-row").click();
		const row = rows.nth(used);
		for (const [name, value] of Object.entries(step.values)) {
			const cell = row.locator(`.grid-static-col[data-fieldname="${name}"]`);
			await cell.click();
			// Tab in the last cell would add one more empty row
			await type(cell, value, (input) => input.blur());
		}
		await page.evaluate(
			([table, index]) => (window.cur_frm.doc[table][index].__edited = 1),
			[step.row, used]
		);
	},
	// Open an existing document: {"open": "Lab Request", "latest": true} or {"open": "Lab Request", "name": "LAB-1"}
	async open(step) {
		const name = step.name || (await page.evaluate(
			async (doctype) =>
				(await window.frappe.db.get_list(doctype, { order_by: "creation desc", limit: 1 }))[0]?.name,
			step.open
		));
		if (!name) throw new Error(`no ${step.open} that this person can see`);
		await route(["Form", step.open, name]);
		await page.waitForFunction(
			([doctype, docname]) => window.cur_frm?.doctype === doctype && window.cur_frm.docname === docname,
			[step.open, name]
		);
		// The desk may show its cached copy; the live update needs the socketio process, so reload like a person would.
		await idle();
		await page.evaluate(() => window.cur_frm.reload_doc());
	},
	// The "+" next to a DocType under Connections
	async plus(step) {
		await form().locator(`.document-link[data-doctype="${step.plus}"] .btn-new:visible`).first().click();
	},
	// Change a value in a row that is already there: {"cell": "items", "index": 0, "values": {"qty": "1"}}
	async cell(step) {
		const row = form()
			.locator(`.frappe-control[data-fieldname="${step.cell}"] .grid-body .rows > .grid-row`)
			.nth(step.index || 0);
		for (const [name, value] of Object.entries(step.values)) {
			const cell = row.locator(`.grid-static-col[data-fieldname="${name}"]`);
			await cell.click();
			await type(cell, value, (input) => input.blur());
		}
	},
	async save() {
		await page.keyboard.press("Escape");
		await page.keyboard.press("Control+s");
	},
	async submit() {
		await page.locator(".page-container:visible .primary-action:visible", { hasText: "Submit" }).click();
		await page.locator(".modal.show .btn-modal-primary, .modal.show .btn-primary").first().click();
	},
	async click(step) {
		const [group, item] = step.click.split(" > ");
		await head_button(group).first().click();
		if (item) await menu_item(item).first().click();
	},
	// A button this person must not have. "Create > Sales Invoice" looks inside the Create menu.
	async absent(step) {
		const [group, item] = step.absent.split(" > ");
		if (!(await head_button(group).count())) return;
		if (!item) return problem(`button "${group}" should not be there`);
		await head_button(group).first().click();
		if (await menu_item(item).count()) problem(`button "${step.absent}" should not be there`);
		await page.keyboard.press("Escape");
	},
	async expect(step) {
		const doc = await page.evaluate(() => window.cur_frm.doc);
		for (const [name, value] of Object.entries(step.expect)) {
			// "items.0.qty" is the qty of the first row
			const found = name.split(".").reduce((part, key) => part?.[key], doc);
			if (found !== value) problem(`${name} is ${JSON.stringify(found)}, expected ${JSON.stringify(value)}`);
		}
	},
	async shot(step) {
		await look(step.shot);
	},
};

try {
	await page.goto(`${args.url}/login`);
	await page.fill("#login_email", args.user);
	await page.fill("#login_password", process.env.FRAPPE_PASSWORD);
	await page.press("#login_password", "Enter");
	await page.waitForURL((url) => !url.pathname.startsWith("/login"));
	await page.goto(`${args.url}/app`);
	await page.waitForFunction(() => window.frappe?.boot && window.frappe.router?.current_route);
	await settle();

	for (const path of scenario.pages || []) {
		place = path;
		await route(path.split("/"));
		await page.waitForTimeout(800);
		await settle();
		await look(path.replace(/\W+/g, "-").toLowerCase());
	}

	if (scenario.steps) {
		if (scenario.form) {
			place = `new ${scenario.form}`;
			await page.evaluate((doctype) => window.frappe.new_doc(doctype), scenario.form);
			await page.waitForFunction((doctype) => window.cur_frm?.doctype === doctype, scenario.form);
			await settle();
		}
		for (const [index, step] of scenario.steps.entries()) {
			const action = Object.keys(actions).find((name) => name in step);
			if (!action) throw new Error(`step ${index + 1}: unknown step ${JSON.stringify(step)}`);
			place = `step ${index + 1} (${action})`;
			expected_error = step.expect_error || null;
			await actions[action](step);
			await settle();
		}
		await look("form-end");
	}
} catch (error) {
	problem(`stopped: ${error.message.split("\n").slice(0, 4).join(" ")}`);
	await page.screenshot({ path: join(args.out, "stopped.png") }).catch(() => {});
} finally {
	await browser.close();
}

console.log(`screenshots: ${args.out}`);
if (problems.length) {
	console.log(`FAIL: ${problems.length} problems`);
	for (const text of new Set(problems)) console.log(`  ${text}`);
	process.exit(1);
}
console.log("PASS: no problems");

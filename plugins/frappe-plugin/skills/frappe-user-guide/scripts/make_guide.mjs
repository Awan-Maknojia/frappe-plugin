#!/usr/bin/env node
// Write a user guide by doing the task in a real browser: every step becomes a sentence and a screenshot with the
// right place marked. If a step does not work, the guide is not written.
//
//   npm i playwright-core                      (in a scratch folder, not in the bench)
//   FRAPPE_PASSWORD=... node make_guide.mjs --modules <scratch>/node_modules --url http://127.0.0.1:8000 \
//        --site my.test --user someone@example.com --guide guide.json --out <folder>
//
// Makes <folder>/guide.html (one file, pictures inside) and <folder>/guide.pdf.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";

const { values: args } = parseArgs({
	options: Object.fromEntries(["modules", "url", "site", "user", "guide", "out"].map((name) => [name, { type: "string" }])),
});
for (const name of ["modules", "url", "user", "guide", "out"]) if (!args[name]) throw new Error(`--${name} is required`);
if (!["localhost", "127.0.0.1"].includes(new URL(args.url).hostname)) {
	throw new Error("REFUSED: this creates real documents, so only a server on this machine is allowed");
}
if (!process.env.FRAPPE_PASSWORD) throw new Error("Set FRAPPE_PASSWORD");

const { chromium } = createRequire(resolve(args.modules, "x.js"))("playwright-core");
const guide = JSON.parse(readFileSync(args.guide, "utf8"));
const labels = { step: "Step", tip: "Tip", problems: "If something goes wrong", contents: "In this guide", ...guide.labels };
mkdirSync(args.out, { recursive: true });
const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL || "chrome" });
const context = await browser.newContext({
	viewport: { width: 1280, height: 760 },
	extraHTTPHeaders: args.site ? { "X-Frappe-Site-Name": args.site } : {},
});
const page = await context.newPage();
page.setDefaultTimeout(15000);

const visible_page = ".page-container:visible";
const form = () => page.locator(`${visible_page} .form-layout`).first();
const field = (name) => form().locator(`.frappe-control[data-fieldname="${name}"]:visible`).first();
const button = (text) => page.locator(`${visible_page} .page-head button:visible`, { hasText: text }).first();
const menu_item = (text) => page.locator(".dropdown-menu a:visible, [role=menuitem]:visible", { hasText: text }).first();

async function settle() {
	await page.waitForTimeout(500);
	await page.waitForFunction(() => !window.frappe?.request?.ajax_count && !document.querySelector("#freeze.in, #freeze.show"));
	const error = page.locator(".modal.show .modal-content:has(.indicator.red)").first();
	if (await error.count()) throw new Error(`the desk shows an error: ${(await error.innerText()).replace(/\s+/g, " ").slice(0, 200)}`);
}

async function picture(target) {
	let box = null;
	if (target) {
		await target.scrollIntoViewIfNeeded();
		await page.waitForTimeout(150);
		box = await target.boundingBox();
	}
	// "Saved" messages from the step before would hide part of the form
	await page.evaluate((box) => {
		document.querySelectorAll("#alert-container, .es-toast-container").forEach((e) => (e.style.visibility = "hidden"));
		if (!box) return;
		const mark = document.createElement("div");
		mark.id = "guide-mark";
		mark.style.cssText = `position:fixed;z-index:99999;pointer-events:none;border:3px solid #e03131;border-radius:8px;
			left:${box.x - 5}px;top:${box.y - 5}px;width:${box.width + 10}px;height:${box.height + 10}px`;
		document.body.append(mark);
	}, box);
	const image = await page.screenshot({ type: "jpeg", quality: 82 });
	await page.evaluate(() => {
		document.getElementById("guide-mark")?.remove();
		document.querySelectorAll("#alert-container, .es-toast-container").forEach((e) => (e.style.visibility = ""));
	});
	return image.toString("base64");
}

async function type(control, value) {
	const input = control.locator("input:visible, textarea:visible, select:visible, .ql-editor:visible").first();
	await input.waitFor();
	if ((await input.evaluate((node) => node.tagName)) === "SELECT") return input.selectOption(value);
	await input.fill(value);
	if (await input.evaluate((node) => Boolean(node.closest(".awesomplete")))) {
		await control.locator(".awesomplete li").first().waitFor();
		await page.waitForTimeout(300);
		return input.press("Tab");
	}
	await input.blur();
}

// Each action does the step and returns the picture for it.
const actions = {
	async list(step) {
		await page.evaluate((doctype) => window.frappe.set_route("List", doctype), step.list);
		await page.waitForTimeout(900);
		await settle();
		return picture(step.mark ? button(step.mark) : null);
	},
	async new(step) {
		await page.evaluate((doctype) => window.frappe.new_doc(doctype), step.new);
		await page.waitForFunction((doctype) => window.cur_frm?.doctype === doctype, step.new);
		await settle();
		return picture();
	},
	async open(step) {
		const name =
			step.name ||
			(await page.evaluate(
				async (doctype) => (await window.frappe.db.get_list(doctype, { order_by: "creation desc", limit: 1 }))[0]?.name,
				step.open
			));
		if (!name) throw new Error(`${args.user} sees no ${step.open}`);
		await page.evaluate((path) => window.frappe.set_route(path), ["Form", step.open, name]);
		await page.waitForFunction((name) => window.cur_frm?.docname === name, name);
		await settle();
		await page.evaluate(() => window.cur_frm.reload_doc());
		await settle();
		return picture();
	},
	async fill(step) {
		for (const [name, value] of Object.entries(step.fill)) await type(field(name), value);
		await settle();
		const names = Object.keys(step.fill);
		return picture(names.length === 1 ? field(names[0]) : null);
	},
	async row(step) {
		const grid = form().locator(`.frappe-control[data-fieldname="${step.row}"]`).first();
		const rows = grid.locator(".grid-body .rows > .grid-row");
		let index = step.index;
		if (index === undefined) {
			index = await page.evaluate((table) => (window.cur_frm.doc[table] || []).filter((row) => row.__guide).length, step.row);
			if ((await rows.count()) <= index) await grid.locator(".grid-add-row").click();
		}
		for (const [name, value] of Object.entries(step.values)) {
			const cell = rows.nth(index).locator(`.grid-static-col[data-fieldname="${name}"]`);
			await cell.click();
			await type(cell, value);
		}
		await page.evaluate(([table, index]) => {
			window.cur_frm.doc[table][index].__guide = 1;
			// Show the finished row, not the half-open editor
			window.cur_frm.fields_dict[table].grid.grid_rows[index].toggle_editable_row(false);
		}, [step.row, index]);
		await settle();
		return picture(rows.nth(index));
	},
	async save() {
		await page.keyboard.press("Escape");
		const image = await picture(button("Save"));
		await page.keyboard.press("Control+s");
		await settle();
		if (await page.evaluate(() => window.cur_frm.is_dirty())) throw new Error("the document was not saved");
		return image;
	},
	async submit() {
		const image = await picture(button("Submit"));
		await button("Submit").click();
		await page.locator(".modal.show .btn-modal-primary, .modal.show .btn-primary").first().click();
		await settle();
		if ((await page.evaluate(() => window.cur_frm.doc.docstatus)) !== 1) throw new Error("the document was not submitted");
		return image;
	},
	async click(step) {
		const [group, item] = step.click.split(" > ");
		let image;
		if (item) {
			await button(group).click();
			image = await picture(menu_item(item));
			await menu_item(item).click();
		} else {
			image = await picture(button(group));
			await button(group).click();
		}
		await settle();
		return image;
	},
	async look(step) {
		return picture(step.look === true ? null : field(step.look));
	},
};

const escape = (text) => String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const rich = (text) => escape(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
const steps = [];
let place = "login";
try {
	await page.goto(`${args.url}/login`);
	await page.fill("#login_email", args.user);
	await page.fill("#login_password", process.env.FRAPPE_PASSWORD);
	await page.press("#login_password", "Enter");
	await page.waitForURL((url) => !url.pathname.startsWith("/login"));
	await page.goto(`${args.url}/app`);
	await page.waitForFunction(() => window.frappe?.boot && window.frappe.router?.current_route);
	await settle();
	for (const [index, step] of guide.steps.entries()) {
		place = `step ${index + 1} "${step.say}"`;
		const action = Object.keys(actions).find((name) => name in step);
		if (!action || !step.say) throw new Error('needs "say" and one known action');
		const image = await actions[action](step);
		steps.push({ ...step, image: step.picture === false ? null : image });
	}
	place = "writing the guide";
	const list = (guide.steps.length > 6 && steps.some((s) => s.part)) ? steps.filter((s) => s.part) : [];
	const html = `<!doctype html><html lang="${guide.lang || "en"}" dir="${guide.dir || "ltr"}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>${escape(guide.title)}</title><style>
body{font:17px/1.6 system-ui,"Segoe UI",sans-serif;color:#1f2328;background:#fff;max-width:860px;margin:0 auto;padding:32px 20px}
h1{font-size:32px;line-height:1.2;margin:0 0 8px}h2{font-size:23px;margin:44px 0 8px;break-after:avoid}
.step{margin:26px 0;break-inside:avoid}.step p{margin:0 0 10px}.n{font-weight:700;color:#0b63ce;margin-inline-end:6px}
img{display:block;width:100%;border:1px solid #d0d7de;border-radius:8px}
.tip{background:#eef6ff;border-radius:8px;padding:10px 14px;margin:10px 0 0!important}
dt{font-weight:700;margin-top:14px}dd{margin:0}@page{margin:14mm}@media print{body{max-width:none;padding:0;font-size:12.5pt}}
</style><h1>${escape(guide.title)}</h1><p>${rich(guide.intro || "")}</p>
${list.length ? `<h2>${escape(labels.contents)}</h2><ul>${list.map((s) => `<li>${escape(s.part)}</li>`).join("")}</ul>` : ""}
${steps
	.map(
		(s, i) => `${s.part ? `<h2>${escape(s.part)}</h2>` : ""}<div class="step"><p><span class="n">${escape(labels.step)} ${i + 1}.</span>${rich(s.say)}</p>
${s.image ? `<img alt="${escape(labels.step)} ${i + 1}" src="data:image/jpeg;base64,${s.image}">` : ""}${s.tip ? `<p class="tip"><b>${escape(labels.tip)}:</b> ${rich(s.tip)}</p>` : ""}</div>`
	)
	.join("\n")}
${guide.problems?.length ? `<h2>${escape(labels.problems)}</h2><dl>${guide.problems.map(([q, a]) => `<dt>${rich(q)}</dt><dd>${rich(a)}</dd>`).join("")}</dl>` : ""}</html>`;
	writeFileSync(join(args.out, "guide.html"), html);
	const print = await browser.newPage();
	await print.setContent(html, { waitUntil: "load" });
	await print.pdf({ path: join(args.out, "guide.pdf"), format: "A4", preferCSSPageSize: true, printBackground: true });
	console.log(`OK ${steps.length} steps: ${join(args.out, "guide.html")} and guide.pdf`);
} catch (error) {
	await page.screenshot({ path: join(args.out, "stopped.png") }).catch(() => {});
	console.log(`FAIL at ${place}: ${error.message.split("\n").slice(0, 3).join(" ")}\nSee ${join(args.out, "stopped.png")}`);
	process.exitCode = 1;
} finally {
	await browser.close();
}

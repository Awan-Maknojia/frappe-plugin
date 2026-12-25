#!/usr/bin/env node
// Turn an HTML text into an A4 PDF with the company's letterhead on top and footer at the bottom of every page.
//
//   npm i playwright-core                      (in a scratch folder)
//   node make_pdf.mjs --modules <scratch>/node_modules --content text.html --letterhead letterhead.json --out file.pdf
//
// text.html holds only the body: <h1>, <h2>, <p>, <ul>, <table>, and the classes in the SKILL.md. No scripts.
import { existsSync, readFileSync, statSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, extname, isAbsolute, join, resolve } from "node:path";
import { parseArgs } from "node:util";

const { values: args } = parseArgs({
	options: Object.fromEntries(["modules", "content", "letterhead", "out"].map((name) => [name, { type: "string" }])),
});
for (const name of ["modules", "content", "letterhead", "out"]) if (!args[name]) throw new Error(`--${name} is required`);
const { chromium } = createRequire(resolve(args.modules, "x.js"))("playwright-core");
const head = JSON.parse(readFileSync(args.letterhead, "utf8"));
if (!head.company) throw new Error('the letterhead needs at least "company"');
const color = head.color || "#1f4e79";
if (!/^#[0-9a-f]{6}$/i.test(color)) throw new Error('"color" must look like #1f4e79');
const escape = (text) => String(text ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

function picture(file, height) {
	if (!file) return "";
	const path = isAbsolute(file) ? file : join(dirname(resolve(args.letterhead)), file);
	const type = { ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".svg": "svg+xml", ".webp": "webp" }[extname(path).toLowerCase()];
	if (!type || !existsSync(path)) throw new Error(`picture not found or not png, jpg, svg, webp: ${path}`);
	if (statSync(path).size > 3e6) throw new Error(`picture is larger than 3 MB: ${path}`);
	return `<img src="data:image/${type};base64,${readFileSync(path).toString("base64")}" style="${height}">`;
}

const font = `font-family:'Noto Sans','Segoe UI',Arial,sans-serif;-webkit-print-color-adjust:exact`;
const lines = (list) => (list || []).map((line) => `<div>${escape(line)}</div>`).join("");
// A ready-made letterhead picture replaces the logo, name and address.
const header = head.header_image
	? `<div style="width:100%;margin:-4mm 0 0;padding:0 16mm;text-align:center">${picture(head.header_image, "max-width:178mm;max-height:27mm")}</div>`
	: `<div dir="${escape(head.dir || "ltr")}" style="${font};width:100%;margin:0 16mm;padding:0 0 2.5mm;display:flex;align-items:center;gap:4mm;border-bottom:.6mm solid ${color}">
		${picture(head.logo, "height:15mm;max-width:45mm;object-fit:contain")}
		<div style="flex:1"><div style="font-size:14pt;font-weight:700;color:${color}">${escape(head.company)}</div>
		<div style="font-size:8pt;color:#555">${escape(head.tagline)}</div></div>
		<div style="font-size:7.5pt;line-height:1.4;color:#444;text-align:end">${lines(head.address)}</div></div>`;
const footer = `<div dir="${escape(head.dir || "ltr")}" style="${font};width:100%;margin:0 16mm;padding:2mm 0 0;border-top:.3mm solid ${color};font-size:7.5pt;color:#555;display:flex;justify-content:space-between;gap:6mm">
	<div>${lines(head.footer)}</div><div style="white-space:nowrap">${escape(head.page_word || "Page")} <span class="pageNumber"></span> / <span class="totalPages"></span></div></div>`;

const css = `*{box-sizing:border-box}body{font:10.5pt/1.55 'Noto Sans','Segoe UI',Arial,sans-serif;color:#222;margin:0;print-color-adjust:exact;-webkit-print-color-adjust:exact}
h1{font-size:20pt;line-height:1.2;color:${color};margin:0 0 2mm}h2{font-size:14pt;color:${color};margin:6mm 0 1.5mm}h3{font-size:11.5pt;margin:5mm 0 1mm}
h1,h2,h3{break-after:avoid}p:has(+table),p:has(+.flow){break-after:avoid}p{margin:0 0 2.5mm}ul,ol{margin:0 0 3mm;padding-inline-start:6mm}li{margin:0 0 1mm}
p,li{orphans:3;widows:3}.sub{color:#666;margin-bottom:6mm}
table{width:100%;border-collapse:collapse;margin:2mm 0 4mm;font-size:9.5pt}thead{display:table-header-group}tr{break-inside:avoid}
th{background:${color};color:#fff;text-align:start;padding:1.8mm 2.5mm}td{border-bottom:.2mm solid #d5d9de;padding:1.6mm 2.5mm;vertical-align:top;overflow-wrap:anywhere}
tbody tr:nth-child(even) td{background:#f6f8fa}.note,.warn{padding:2.5mm 4mm;border-radius:1.5mm;margin:3mm 0;break-inside:avoid;background:#eef4fb}.warn{background:#fff4e0}
.flow{display:flex;flex-wrap:wrap;gap:2.5mm 7mm;margin:3mm 0 5mm;break-inside:avoid}.flow>div{position:relative;border:.4mm solid ${color};border-radius:2mm;padding:2mm 3.5mm;font-weight:600;font-size:9.5pt;max-width:44mm}
.flow>div small{display:block;font-weight:400;color:#555}.flow>div:not(:last-child)::after{content:"";position:absolute;inset-inline-end:-5.4mm;top:50%;margin-top:-1.4mm;border:1.4mm solid transparent;border-inline-start:2.6mm solid ${color}}
[dir=rtl] .flow>div:not(:last-child)::after{border-inline-start-color:transparent;border-right-color:${color};border-right-width:2.6mm}
img{max-width:100%}code{font-size:9pt;background:#f0f2f4;padding:0 1mm;border-radius:1mm}`;
const body = readFileSync(args.content, "utf8");
if (/<script|<iframe|\son\w+=/i.test(body)) throw new Error("the text must not contain scripts");

const title = (body.match(/<h1[^>]*>([\s\S]*?)<\/h1>/i)?.[1] || head.company).replace(/<[^>]*>/g, "").trim();

const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL || "chrome" });
try {
	const page = await browser.newPage({ javaScriptEnabled: true });
	const lang = head.lang || "en";
	const dir = head.dir || "ltr";
	await page.setContent(`<!doctype html><html lang="${escape(lang)}" dir="${escape(dir)}"><meta charset="utf-8"><title>${title}</title><style>${css}</style><body>${body}</body></html>`, { waitUntil: "load" });
	await page.setViewportSize({ width: 673, height: 1000 }); // 178 mm, the width of the text
	const wide = await page.evaluate(() => [...document.querySelectorAll("body *")].filter((e) => e.getBoundingClientRect().right > innerWidth + 2).length);
	if (wide) console.log(`WARN ${wide} parts are wider than the page and may be cut off`);
	await page.pdf({
		path: args.out,
		format: "A4",
		printBackground: true,
		displayHeaderFooter: true,
		headerTemplate: header,
		footerTemplate: footer,
		margin: { top: "32mm", bottom: `${20 + 4 * Math.max(0, (head.footer || []).length - 1)}mm`, left: "16mm", right: "16mm" },
	});
	console.log(`OK ${resolve(args.out)}`);
} finally {
	await browser.close();
}

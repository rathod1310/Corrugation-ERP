frappe.ui.form.on("Box Specification", {
	setup(frm) {
		frm.set_query("paper_item", "layers", () => ({ filters: { corr_gsm: [">", 0], disabled: 0 } }));
		frm.set_query("box_style", () => ({ filters: { is_active: 1 } }));
	},
	ply(frm) {
		draw_preview(frm);
		const names = { 3: ["Top Liner", "Flute 1", "Bottom Liner"], 5: ["Top Liner", "Flute 1", "Middle Liner", "Flute 2", "Bottom Liner"] };
		const n = cint(frm.doc.ply);
		if (!n || (frm.doc.layers || []).some((d) => d.paper_item)) return;
		frm.clear_table("layers");
		for (let i = 0; i < n; i++) {
			const position = (names[n] || [])[i] || (i % 2 ? `Flute ${(i + 1) / 2}` : `Liner ${i / 2 + 1}`);
			frm.add_child("layers", { position });
		}
		frm.refresh_field("layers");
		draw_preview(frm);
	},
	refresh(frm) {
		draw_preview(frm);
		if (frm.is_new()) return;
		frm.add_custom_button(__("What-if Costing"), () => what_if(frm));
		if (frm.doc.docstatus !== 1) return;
		if (window.corr_next_step && !frm.doc.bom) return; // next_step.js shows this button
		if (!frm.doc.bom) {
			frm.add_custom_button(__("Create Item and BOM"), () =>
				frm.call({ doc: frm.doc, method: "make_item_and_bom", freeze: true }).then(() => frm.reload_doc())
			).addClass("btn-primary");
		} else {
			if (!window.corr_next_step) frm.add_custom_button(__("Quotation"), () =>
				frappe.model.open_mapped_doc({ method: "corrugation_erp.corrugation.doctype.box_specification.box_specification.make_quotation", frm }), __("Create"));
			frm.add_custom_button(__("Sample Request"), () =>
				frappe.new_doc("Sample Request", { customer: frm.doc.customer, box_specification: frm.doc.name }), __("Create"));
		}
	},
});

function what_if(frm) {
	const fields = frm.doc.layers.map((d) => ({
		fieldname: `p${d.idx}`, label: d.position, fieldtype: "Link", options: "Item", default: d.paper_item,
		get_query: () => ({ filters: { corr_gsm: [">", 0], corr_deckle_mm: frm.doc.deckle_mm } }),
	}));
	fields.push({ fieldname: "margin", label: __("Margin %"), fieldtype: "Percent", default: frm.doc.margin_percent });
	fields.push({ fieldname: "result", fieldtype: "HTML" });
	const d = new frappe.ui.Dialog({
		title: __("What-if Costing (not saved)"), fields, primary_action_label: __("Calculate"),
		primary_action(v) {
			const papers = {};
			frm.doc.layers.forEach((l) => (papers[l.idx] = v[`p${l.idx}`]));
			frm.call({ doc: frm.doc, method: "what_if", args: { papers, margin_percent: v.margin } }).then(({ message: m }) => {
				const labels = { gross_weight: __("Gross Paper (Kg)"), bursting_strength: __("BS (Kg/sqcm)"), paper_cost: __("Paper Cost"), total_cost: __("Total Cost"), selling_price: __("Selling Price") };
				d.fields_dict.result.$wrapper.html(`<table class="table table-bordered"><tr><th></th><th>${__("Current")}</th><th>${__("What-if")}</th></tr>${Object.keys(labels)
					.map((k) => `<tr><td>${labels[k]}</td><td>${flt(m.current[k], 3)}</td><td>${flt(m.what_if[k], 3)}</td></tr>`).join("")}</table>`);
			});
		},
	});
	d.show();
}

// ---- Box Preview: redrawn from the form while the user types, nothing is saved ----
const PREVIEW_FIELDS = ["box_style", "joint_type", "length_mm", "width_mm", "height_mm", "print_colours", "print_area_percent", "pieces_per_bundle", "deckle_mm"];
frappe.ui.form.on("Box Specification", Object.fromEntries(PREVIEW_FIELDS.map((f) => [f, (frm) => draw_preview(frm)])));
frappe.ui.form.on("Box Specification Layer", Object.fromEntries(["paper_item", "flute", "position", "layers_add", "layers_remove", "layers_move"].map((f) => [f, (frm) => draw_preview(frm)])));

const PREVIEW_CSS = `<style>
.cbox{--k1:#d3a873;--k2:#b98a52;--k3:#e8cba3;--ln:#74502a;--i1:#257de0;--i2:#f47230;--i3:#2f9e58;--i4:#7a5cc4;--ink:var(--text-color,#191919);--soft:var(--text-muted,#5f6368)}
[data-theme=dark] .cbox{--k1:#b98c58;--k2:#94693a;--k3:#cfa977;--ln:#f0d9ba}
.cbox-sum{color:var(--ink);font-weight:600;margin-bottom:12px}
.cbox-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:20px 28px;align-items:start}
.cbox h5{margin:0;font-size:13px;font-weight:600;color:var(--ink)}.cbox p{margin:2px 0 6px;font-size:12px;color:var(--soft)}
.cbox svg{display:block;width:100%;max-height:340px}.cbox svg text{fill:var(--ink);font-family:inherit}.cbox svg .s{fill:var(--soft)}
</style>`;
const preview_cache = {};
const num = (v, d = 0) => flt(v, d).toLocaleString("en-IN", { maximumFractionDigits: d });
const safe = (v) => frappe.utils.escape_html(String(v ?? ""));

// Reads each master once. Without read access the box is still drawn from the form.
function master(doctype, name) {
	if (!name || !frappe.model.can_read(doctype)) return Promise.resolve({});
	const key = `${doctype}/${name}`;
	return (preview_cache[key] ||= Promise.resolve(frappe.db.get_doc(doctype, name)).catch(() => { delete preview_cache[key]; return {}; }));
}

// Same rule as the server: numbers, L W H J A T, + - * / and brackets only
function size_formula(formula, v) {
	const text = (formula || "").replace(/[LWHJAT]/g, (c) => `(${flt(v[c])})`);
	if (!text || !/^[\d\s.+\-*/()]+$/.test(text)) return 0;
	try { return flt(Function(`return ${text}`)(), 2) || 0; } catch { return 0; }
}

async function preview_data(frm) {
	const doc = frm.doc, rows = doc.layers || [];
	const [style, settings, papers, flutes] = await Promise.all([
		master("Box Style", doc.box_style), master("Corrugation Settings", "Corrugation Settings"),
		Promise.all(rows.map((r) => master("Item", r.paper_item))), Promise.all(rows.map((r) => master("Flute Type", r.flute))),
	]);
	const b = {
		style: doc.box_style || "", joint: doc.joint_type, L: flt(doc.length_mm), W: flt(doc.width_mm), H: flt(doc.height_mm), ply: cint(doc.ply), deckle: flt(doc.deckle_mm),
		colours: Math.min(4, cint(doc.print_colours)), area: flt(doc.print_area_percent) || 20, bundle: cint(doc.pieces_per_bundle), grade: papers[0]?.corr_paper_grade || "",
		layers: rows.map((r, i) => ({ position: r.position, flute: r.flute, paper: r.paper_item, gsm: papers[i].corr_gsm || r.gsm, bf: papers[i].corr_bf || r.bf, height: flt(flutes[i].height_mm) })),
	};
	if (!frm.is_dirty() && flt(doc.blank_length_mm)) {
		Object.assign(b, { BL: flt(doc.blank_length_mm), BW: flt(doc.blank_width_mm), BL2: flt(doc.second_length_mm), BW2: flt(doc.second_width_mm) });
	} else {
		const v = { L: b.L, W: b.W, H: b.H, J: settings.joint_flap_mm ?? 30, A: settings.allowance_mm ?? 10, T: b.layers.reduce((t, l) => t + l.height, 0) };
		Object.assign(b, { BL: size_formula(style.blank_length_formula, v), BW: size_formula(style.blank_width_formula, v), BL2: size_formula(style.second_length_formula, v), BW2: size_formula(style.second_width_formula, v) });
	}
	const widest = Math.max(b.BW, b.BW2 || 0);
	b.ups = widest && b.deckle ? Math.max(0, Math.floor((b.deckle - flt(settings.trim_mm ?? 20)) / widest)) : 0;
	return b;
}

async function draw_preview(frm) {
	const wrapper = frm.fields_dict.box_preview?.$wrapper;
	if (!wrapper) return;
	const turn = (frm._preview_turn = (frm._preview_turn || 0) + 1);
	const b = await preview_data(frm);
	if (turn !== frm._preview_turn) return; // a newer change is already being drawn
	const flat = /pad|sheet/i.test(b.style);
	if (!b.style || !b.L || !b.W || !(b.H || flat)) {
		wrapper.html(`${PREVIEW_CSS}<div class="cbox"><p>${__("Select Box Style and enter Length, Width and Height to see the box.")}</p></div>`);
		return;
	}
	const flute = b.layers.map((l) => l.flute).filter(Boolean).join("");
	const summary = [
		b.style, `${[b.L, b.W, ...(flat && !b.H ? [] : [b.H])].map((x) => num(x, 1)).join(" x ")} mm`, b.ply && __("{0} ply", [b.ply]), flute && __("{0} flute", [flute]), !flat && b.joint && __(b.joint),
		b.colours ? __("{0} colour print", [b.colours]) : __("Plain"), b.bundle && __("{0} per bundle", [b.bundle]),
	].filter(Boolean).map(safe).join(" &middot; ");
	let sheet_note = __("Dashed lines are folds.");
	if (b.deckle && b.BW) sheet_note = b.ups ? `${__("{0} across a {1} mm reel, {2}% trimmed off.", [b.ups, num(b.deckle), num(100 * (1 - (b.ups * b.BW) / b.deckle), 1)])} ${sheet_note}` : __("Too wide for a {0} mm reel.", [num(b.deckle)]);
	const sheet = b.BL && b.BW ? draw_sheet(b) : `<p>${__("Save to see the flat sheet.")}</p>`;
	wrapper.html(`${PREVIEW_CSS}<div class="cbox"><div class="cbox-sum">${summary}</div><div class="cbox-grid">
		<div><h5>${__("Box")}</h5><p>${__("Internal size in mm")}</p>${draw_box(b, flat)}</div>
		<div><h5>${__("Flat sheet")}</h5><p>${sheet_note}</p>${sheet}</div>
		<div><h5>${__("Board")}</h5><p>${__("Outside at the top")}</p>${b.layers.length ? draw_board(b) : `<p>${__("Select Ply to add the layers.")}</p>`}</div>
	</div></div>`);
}

function draw_box(b, flat) {
	const open = /half|tray$/i.test(b.style), { L, W } = b, H = Math.max(b.H, (L + W) * 0.012);
	const k = Math.min(262 / ((L + W) * 0.866), 225 / ((L + W) * 0.5 + H)), c = 0.866 * k, s = 0.5 * k;
	const ox = 190 - ((L - W) * c) / 2, oy = 24 + H * k;
	const P = (x, y, z) => [+(ox + (x - y) * c).toFixed(1), +(oy + (x + y) * s - z * k).toFixed(1)];
	const face = (points, fill, extra = 'stroke="var(--ln)"') => `<polygon points="${points.map((p) => p.join(",")).join(" ")}" fill="${fill}" stroke-linejoin="round" ${extra}/>`;
	// the outside takes the colour of the top liner paper
	const [front, side, top] = /white/i.test(b.grade) ? ["#ece7dd", "#d3ccbe", "#f8f5ee"] : /golden/i.test(b.grade) ? ["#d9a04a", "#b87f2e", "#ecc27c"] : ["var(--k1)", "var(--k2)", "var(--k3)"];
	let g = "";
	if (open) g += face([P(0, 0, 0), P(L, 0, 0), P(L, 0, H), P(0, 0, H)], "var(--k2)") + face([P(0, 0, 0), P(0, W, 0), P(0, W, H), P(0, 0, H)], "var(--k1)") + face([P(0, 0, 0), P(L, 0, 0), P(L, W, 0), P(0, W, 0)], "var(--k3)");
	g += face([P(0, W, 0), P(L, W, 0), P(L, W, H), P(0, W, H)], front) + face([P(L, 0, 0), P(L, W, 0), P(L, W, H), P(L, 0, H)], side);
	if (!open) {
		g += face([P(0, 0, H), P(L, 0, H), P(L, W, H), P(0, W, H)], top);
		if (/rsc|regular|five/i.test(b.style)) g += `<path d="M${P(0, W / 2, H)}L${P(L, W / 2, H)}" stroke="var(--ln)" stroke-width="2"/>`;
		if (/overlap/i.test(b.style)) g += `<path d="M${P(0, W * 0.97, H)}L${P(L, W * 0.97, H)}" stroke="var(--ln)" stroke-width="1.5"/>`;
	}
	if (b.colours && !flat) {
		// one band per colour; together they cover the printed area
		const r = Math.min(0.94, Math.sqrt(b.area / 100)), u = (1 - r) / 2, h = r / b.colours;
		for (let i = 0; i < b.colours; i++) {
			const v = 1 - u - i * h, w = v - h * 0.86;
			g += face([P(L * u, W, H * v), P(L * (1 - u), W, H * v), P(L * (1 - u), W, H * w), P(L * u, W, H * w)], `var(--i${i + 1})`, "");
		}
	}
	const strip = (y, z1, z2, color, width, dash = "") => `<path d="M${P(L, y, z1)}L${P(L, y, z2)}" stroke="${color}" stroke-width="${width}" ${dash && `stroke-dasharray="${dash}"`}/>`;
	if (!flat && b.joint === "Stitched") {
		const pins = Math.max(2, Math.min(9, Math.ceil(H / 70) + 1));
		for (let i = 0; i < pins; i++) { const z = H * (0.1 + (0.8 * i) / (pins - 1)); g += `<path d="M${P(L, W * 0.94, z)}L${P(L, W * 0.84, z)}" stroke="var(--ln)" stroke-width="2.5"/>`; }
	} else if (!flat && b.joint === "Glued") g += strip(W * 0.88, 0, H, "var(--ln)", 1.2, "5 4");
	else if (!flat && b.joint === "Taped") g += strip(W * 0.94, 0, H, "#efe6cf", 7);
	const mid = (p, q) => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
	const label = (m, dx, dy, anchor, t) => `<text x="${m[0] + dx}" y="${m[1] + dy}" text-anchor="${anchor}" font-size="14">${t}</text>`;
	return `<svg viewBox="0 0 380 290" role="img" aria-label="${safe(b.style)} ${num(L)} x ${num(W)} x ${num(b.H)} mm">${g}${label(mid(P(0, W, 0), P(L, W, 0)), -8, 20, "end", `L ${num(L, 1)}`)}${label(mid(P(L, 0, 0), P(L, W, 0)), 8, 20, "start", `W ${num(W, 1)}`)}${b.H ? label(mid(P(L, 0, 0), P(L, 0, H)), 8, 4, "start", `H ${num(b.H, 1)}`) : ""}</svg>`;
}

function draw_sheet(b) {
	const kind = /^rsc|regular|half|overlap/i.test(b.style) ? "slot" : /tray/i.test(b.style) ? "tray" : "plain";
	const two = b.BL2 > 0 && b.BW2 > 0, total = b.BL + (two ? b.BL2 * 1.08 : 0), k = Math.min(400 / total, 230 / Math.max(b.BW, two ? b.BW2 : 0)), y0 = 26;
	const { L, W, H } = b;
	const one = (x0, bl, bw) => {
		const rect = (x, y, w, h, stroke = 'stroke="var(--ln)"') => `<rect x="${x0 + x * k}" y="${y0 + y * k}" width="${Math.max(0, w * k)}" height="${Math.max(0, h * k)}" fill="var(--k1)" ${stroke}/>`;
		const line = (x1, y1, x2, y2, dash = 'stroke-dasharray="6 4"') => `<line x1="${x0 + x1 * k}" y1="${y0 + y1 * k}" x2="${x0 + x2 * k}" y2="${y0 + y2 * k}" stroke="var(--ln)" ${dash}/>`;
		let g = "";
		if (kind === "slot") {
			const half = /half/i.test(b.style), flap = (bw - H) / (half ? 1 : 2), top = half ? 0 : flap, J = Math.max(0, bl - 2 * (L + W)), xs = [J, J + L, J + L + W, J + 2 * L + W], ws = [L, W, L, W], gap = Math.min(8, W * 0.03);
			g += `<polygon points="${[[J, top], [0, top + H * 0.06], [0, top + H * 0.94], [J, top + H]].map((p) => `${x0 + p[0] * k},${y0 + p[1] * k}`).join(" ")}" fill="var(--k2)" stroke="var(--ln)"/>`;
			xs.forEach((x, i) => {
				const a = i ? gap / 2 : 0, e = i < 3 ? gap / 2 : 0;
				if (top) g += rect(x + a, 0, ws[i] - a - e, top);
				g += rect(x + a, top + H, ws[i] - a - e, flap) + rect(x, top, ws[i], H, "") + `<text x="${x0 + (x + ws[i] / 2) * k}" y="${y0 + (top + H / 2) * k + 4}" text-anchor="middle" font-size="12" style="fill:#2b1c0c">${i % 2 ? "W" : "L"}</text>`;
			});
			g += line(J, top, bl, top, top ? undefined : "") + line(J, top + H, bl, top + H) + xs.map((x) => line(x, top, x, top + H)).join("") + line(bl, top, bl, top + H, "");
		} else {
			g += rect(0, 0, bl, bw);
			if (kind === "tray") { const d = (bl - L) / 2, e = (bw - W) / 2; g += line(d, 0, d, bw) + line(bl - d, 0, bl - d, bw) + line(0, e, bl, e) + line(0, bw - e, bl, bw - e); }
		}
		return `${g}<text x="${x0 + (bl * k) / 2}" y="${y0 + bw * k + 18}" text-anchor="middle" font-size="13">${num(bl, 1)} mm</text><text x="${x0 + (bl * k) / 2}" y="${y0 - 8}" text-anchor="middle" font-size="12" class="s">${num(bw, 1)} mm wide</text>`;
	};
	const x0 = (420 - total * k) / 2, height = Math.max(b.BW, two ? b.BW2 : 0) * k + 54;
	return `<svg viewBox="0 0 420 ${Math.ceil(height)}" role="img" aria-label="Flat sheet ${num(b.BL)} x ${num(b.BW)} mm">${one(x0, b.BL, b.BW)}${two ? one(x0 + b.BL * k + b.BL2 * 0.08 * k, b.BL2, b.BW2) : ""}</svg>${kind === "plain" && !/pad|sheet/i.test(b.style) ? `<p>${__("Outer size only. Fold lines come from the die drawing.")}</p>` : ""}`;
}

function draw_board(b) {
	let y = 8, g = "", t = "";
	const id = `cbox-${frappe.utils.get_random(6)}`;
	b.layers.forEach((l, i) => {
		const h = i % 2 ? 42 : 26, cy = y + h / 2;
		if (i % 2) {
			const p = Math.max(16, (l.height || 3) * 9), a = l.height ? 10 + l.height * 5 : 20;
			let d = `M8 ${cy}`;
			for (let x = 0; x < 190; x += p) d += `q${p / 4} ${-a} ${p / 2} 0t${p / 2} 0`;
			g += `<path d="${d}" clip-path="url(#${id})" stroke="var(--ln)" stroke-width="3" fill="none" ${l.flute ? "" : 'opacity=".35"'}/>`;
		} else g += `<rect x="8" y="${cy - 5}" width="180" height="10" rx="1" fill="${i ? "var(--k1)" : "var(--k3)"}" stroke="var(--ln)"/>`;
		const paper = l.gsm ? `${num(l.gsm)} GSM, ${num(l.bf)} BF` : l.paper ? l.paper : __("Select paper");
		t += `<text x="202" y="${cy - 1}" font-size="13" font-weight="600">${safe(l.position)}${l.flute ? `, ${safe(l.flute)}` : ""}</text><text x="202" y="${cy + 14}" font-size="12" class="s">${safe(paper)}</text>`;
		y += h + 6;
	});
	return `<svg viewBox="0 0 360 ${y + 4}" role="img" aria-label="Board layers"><clipPath id="${id}"><rect x="8" y="0" width="180" height="${y}"/></clipPath>${g}${t}</svg>`;
}

"""Web Page records kept as source files in this app.

The Factory View lives in Website > Web Page (route /factory-view). Its markup, CSS and JS are kept here so the
page can be rebuilt on another site. Publish or refresh it with:

	bench --site <site> execute corrugation_erp.web_pages.publish_factory_view

Running it again overwrites the record's HTML, CSS and JavaScript with these files, so make lasting edits here.
"""

import os

import frappe

HERE = os.path.dirname(__file__)


def read(*parts):
	with open(os.path.join(HERE, *parts), encoding="utf-8") as f:
		return f.read()


def publish_factory_view():
	name = frappe.db.get_value("Web Page", {"route": "factory-view"}) or "factory-view"
	doc = frappe.get_doc("Web Page", name) if frappe.db.exists("Web Page", name) else frappe.new_doc("Web Page")
	doc.update({
		"title": "Factory View", "route": "factory-view", "published": 1, "content_type": "HTML", "dynamic_template": 0,
		"full_width": 1, "show_title": 0, "insert_style": 1, "text_align": "Left",
		"main_section_html": read("factory_view", "factory_view.html"),
		"css": read("factory_view", "factory_view.css"),
		"javascript": read("factory_view", "factory_view.js"),
		"meta_title": "Factory View",
		"meta_description": "Live view of the corrugated box factory: machines, reels, orders, gate and dispatch.",
	})
	if doc.is_new():
		doc.name = "factory-view"
		doc.insert(set_name="factory-view")
	else:
		doc.save()
	frappe.db.commit()
	return doc.name

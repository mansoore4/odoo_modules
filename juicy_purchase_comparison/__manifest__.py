# -*- coding: utf-8 -*-
{
    "name": "Bangalore Juicy - Purchase Price Comparison",
    "version": "19.0.1.0.4",
    "category": "Inventory/Purchase",
    "summary": "Per-outlet purchase entry with automatic cross-branch "
               "purchase price comparison per item.",
    "description": """
Purchase Price Comparison
==========================
Each outlet (branch) logs its own purchases - item, quantity purchased (in
Kg) and total amount paid. The Price per Kg is calculated automatically.

A companion report then compares every outlet's Price per Kg for the same
item side by side, highlighting the highest and lowest price paid across
all branches, to help spot price differences and improve purchasing
decisions. A Product Comparison screen lets you pick a single Item and see
its cost broken down by Outlet and by Vendor, with the highest and lowest
cost in each table highlighted.

Reuses the outlet (res.company) and security groups (Accountant / Admin
Management / Partner) already set up in Outlet Management.
""",
    "author": "Developer 2",
    "license": "LGPL-3",
    "depends": ["base", "mail", "product", "juicy_outlet_management"],
    "data": [
        "security/juicy_purchase_security.xml",
        "security/ir.model.access.csv",
        "views/juicy_purchase_entry_views.xml",
        "views/juicy_purchase_price_comparison_views.xml",
        "report/juicy_purchase_price_comparison_report.xml",
        "report/juicy_purchase_product_comparison_report.xml",
        "views/juicy_purchase_product_comparison_views.xml",
        "views/juicy_purchase_menus.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}

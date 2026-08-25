# -*- coding: utf-8 -*-
{
    "name": "Bangalore Juicy - Daily Outlet Management",
    "version": "19.0.1.0.3",
    "category": "Accounting/Operations",
    "summary": "Daily outlet summary entry, food cost, sales analysis, "
               "monthly settlement, partner profit distribution "
               "and salary management for multi-outlet (multi-company) "
               "operations.",
    "description": """
Daily Outlet Management System
===============================
Custom module built for Bangalore Juicy per the "Daily Outlet Management
System" functional & technical specification (Odoo 19 Community).

Covers:
  * Daily Data Entry (master document) with approval workflow
  * Monthly Settlement per outlet (Kolkatha Roll worker royalty %,
    roll worker expenses, sales deductions, pending direct/indirect
    expenses incl. monthly salary) feeding the Monthly Branch-wise P&L
  * Food Cost Analysis (daily & monthly)
  * Monthly Sales Analysis (channel-wise: dine-in/juicy, roll, Swiggy,
    Zomato)
  * Outlet-wise dashboard
  * Kolkatha Roll royalty Profit & Loss
  * Monthly branch-wise P&L
  * Partner profit distribution (per-outlet, per-partner share %)
  * Salary & salary advance management

NOTE: This is a scaffold-stage build - all models, security and basic
list/form/search views are in place; computed business logic, the OWL
dashboard and the pivot/graph reports are being layered on next.
""",
    "author": "Developer 2",
    "license": "LGPL-3",
    "depends": ["base", "mail", "hr"],
    "data": [
        "security/juicy_security.xml",
        "security/ir.model.access.csv",
        "views/juicy_expense_category_views.xml",
        "report/juicy_daily_entry_report.xml",
        "views/juicy_daily_entry_views.xml",
        "views/juicy_employee_salary_views.xml",
        "views/juicy_salary_advance_views.xml",
        "views/juicy_monthly_settlement_pl_templates.xml",
        "views/juicy_monthly_settlement_views.xml",
        "report/juicy_monthly_settlement_pl_statement_report.xml",
        "views/juicy_monthly_settlement_pl_statement_views.xml",
        "views/juicy_partner_profit_distribution_views.xml",
        "views/juicy_branch_pl_report_views.xml",
        "views/juicy_kolkatha_roll_report_views.xml",
        "report/juicy_kolkatha_roll_monthly_statement_report.xml",
        "views/juicy_kolkatha_roll_monthly_statement_views.xml",
        "views/juicy_food_cost_report_views.xml",
        "views/juicy_sales_analysis_report_views.xml",
        "views/juicy_admin_outlet_dashboard_views.xml",
        "views/juicy_outlet_cash_bank_ledger_views.xml",
        "views/res_company_views.xml",
        "views/res_partner_views.xml",
        "views/juicy_dashboard_actions.xml",
        "views/juicy_menus.xml",
        "data/juicy_expense_category_data.xml",
        "report/juicy_branch_pl_report_report.xml",
        "report/juicy_partner_profit_distribution_report.xml",
        "report/juicy_food_cost_report_report.xml",
        "report/juicy_sales_analysis_report_report.xml",
        "report/juicy_monthly_settlement_sales_analysis_report.xml",
        "report/juicy_kolkatha_roll_pl_report_report.xml",
        "report/juicy_employee_salary_report.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "juicy_outlet_management/static/src/**/*",
        ],
    },
    "installable": True,
    "application": True,
    "auto_install": False,
}

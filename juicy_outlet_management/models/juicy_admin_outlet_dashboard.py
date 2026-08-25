# -*- coding: utf-8 -*-
from odoo import fields, models, tools


class JuicyAdminOutletDashboard(models.Model):
    """Outlet-wise Admin Panel view (remark #11), matching the client's
    'Admin panal view' sheet: one row per outlet, ordered by the
    outlet's configured display sequence, showing Yesterday Sale, This
    Month Total Sale and Monthly Average Food Cost %. Admin/Management
    only, per the sheet's own note that this is a consolidated
    management view.

    Kept as a plain list view rather than a custom OWL dashboard - the
    sheet also asks for "a simple, mobile-friendly design", and Odoo's
    standard list view is already responsive in the mobile app without
    extra front-end work, consistent with the original spec's Community
    Edition (no Studio/custom widgets) constraint.
    """
    _name = "juicy.admin.outlet.dashboard"
    _description = "Admin Panel - Outlet-wise Dashboard (Computed View)"
    _auto = False
    _order = "outlet_sequence, company_id"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    outlet_sequence = fields.Integer(string="Display Order")
    yesterday_sale = fields.Monetary(string="Yesterday Sale")
    this_month_sale = fields.Monetary(string="This Month Total Sale")
    monthly_avg_food_cost_percent = fields.Float(
        string="Monthly Average Food Cost (%)",
        digits=(16, 2),
        help="This month's Total Direct Expenses divided by this month's "
             "Juicy / Dine-in Sale (excluding Kolkatha Roll), matching the "
             "Food Cost % formula on the Daily Outlet Summary report.",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH yesterday AS (
                    SELECT
                        company_id,
                        SUM(sales_amount) AS yesterday_sale
                    FROM juicy_daily_entry
                    WHERE entry_date = (CURRENT_DATE - INTERVAL '1 day')::date
                    GROUP BY company_id
                ),
                this_month AS (
                    SELECT
                        de.company_id AS company_id,
                        SUM(de.sales_amount) AS month_sale,
                        SUM(de.juicy_sale_amount) AS month_juicy_sale,
                        SUM(COALESCE(de.total_direct_expenses, 0)) AS month_direct_expenses
                    FROM juicy_daily_entry de
                    WHERE date_trunc('month', de.entry_date) = date_trunc('month', CURRENT_DATE)
                    GROUP BY de.company_id
                )
                SELECT
                    rc.id AS id,
                    rc.id AS company_id,
                    rc.juicy_outlet_sequence AS outlet_sequence,
                    COALESCE(y.yesterday_sale, 0) AS yesterday_sale,
                    COALESCE(tm.month_sale, 0) AS this_month_sale,
                    CASE WHEN COALESCE(tm.month_juicy_sale, 0) != 0
                        THEN tm.month_direct_expenses / tm.month_juicy_sale * 100.0
                        ELSE 0
                    END AS monthly_avg_food_cost_percent,
                    rc.currency_id AS currency_id
                FROM res_company rc
                LEFT JOIN yesterday y ON y.company_id = rc.id
                LEFT JOIN this_month tm ON tm.company_id = rc.id
            )
        """ % self._table)

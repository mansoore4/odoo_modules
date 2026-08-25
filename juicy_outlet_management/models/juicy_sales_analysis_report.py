# -*- coding: utf-8 -*-
from odoo import fields, models, tools


class JuicySalesAnalysisReport(models.Model):
    """Monthly Sales Analysis report (remark #6 / docx Section 9),
    matching the client's 'Monthly Sales Analysis Report' sheet columns:
    Date, EXP, Swiggy, Zomato, Juicy sale, Roll sale, Total sale, Daily
    food cost %. One row per Daily Entry; group by Month in the search
    view for the monthly rollup.

    Daily Food Cost % = Total Direct Expenses (EXP) / Juicy Sale
    (excluding Kolkatha Roll) x 100 - same formula as
    juicy.food.cost.daily.report and juicy.daily.entry.food_cost_percentage,
    confirmed against the client's own sheet (e.g. 1-Jul: 28454 / 56823 =
    50%). Total Sale (Juicy + Roll) is a different, larger figure and is
    NOT the denominator here.
    """
    _name = "juicy.sales.analysis.report"
    _description = "Monthly Sales Analysis Report (Computed View)"
    _auto = False
    _order = "entry_date desc"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    entry_date = fields.Date(string="Date")
    total_direct_expenses = fields.Monetary(string="EXP")
    swiggy_sale_amount = fields.Monetary(string="Swiggy")
    zomato_sale_amount = fields.Monetary(string="Zomato")
    juicy_sale_amount = fields.Monetary(string="Juicy Sale")
    roll_sale_amount = fields.Monetary(string="Roll Sale")
    total_sale = fields.Monetary(
        string="Total Sale",
        help="Juicy + Roll - matches the Total Sales tile on the Daily "
             "Entry. Swiggy/Zomato are payment channels, not additional "
             "sales - see the Swiggy/Zomato columns for that breakdown.",
    )
    daily_food_cost_percent = fields.Float(string="Daily Food Cost %", aggregator="avg")
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )

    def get_totals(self):
        """Totals row for the Sales Analysis report - Daily Food Cost %
        is recomputed from the totals rather than averaged day to day,
        matching this model's own per-row formula.
        """
        currency = self.currency_id[:1] or self.env.company.currency_id
        total_direct_expenses = sum(self.mapped("total_direct_expenses"))
        total_juicy_sale = sum(self.mapped("juicy_sale_amount"))
        return {
            "total_direct_expenses": currency.format(total_direct_expenses),
            "swiggy_sale_amount": currency.format(sum(self.mapped("swiggy_sale_amount"))),
            "zomato_sale_amount": currency.format(sum(self.mapped("zomato_sale_amount"))),
            "juicy_sale_amount": currency.format(total_juicy_sale),
            "roll_sale_amount": currency.format(sum(self.mapped("roll_sale_amount"))),
            "total_sale": currency.format(sum(self.mapped("total_sale"))),
            "daily_food_cost_percent": "%.2f" % (
                (total_direct_expenses / total_juicy_sale * 100.0)
                if total_juicy_sale else 0.0
            ),
        }

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                SELECT
                    de.id AS id,
                    de.company_id AS company_id,
                    de.entry_date AS entry_date,
                    COALESCE(de.total_direct_expenses, 0) AS total_direct_expenses,
                    de.swiggy_sale_amount AS swiggy_sale_amount,
                    de.zomato_sale_amount AS zomato_sale_amount,
                    de.juicy_sale_amount AS juicy_sale_amount,
                    de.roll_sale_amount AS roll_sale_amount,
                    de.sales_amount AS total_sale,
                    CASE WHEN de.juicy_sale_amount != 0
                        THEN COALESCE(de.total_direct_expenses, 0) / de.juicy_sale_amount * 100.0
                        ELSE 0
                    END AS daily_food_cost_percent,
                    de.currency_id AS currency_id
                FROM juicy_daily_entry de
            )
        """ % self._table)

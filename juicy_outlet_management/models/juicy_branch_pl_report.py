# -*- coding: utf-8 -*-
from odoo import api, fields, models, tools


class JuicyBranchPlReport(models.Model):
    """Monthly branch-wise P&L snapshot (Section 12). Implemented as a
    non-stored SQL view aggregating Daily Entries per outlet per
    calendar month, per the developer note in Section 4.

    Branch Ranking is computed in Python (not in the SQL view) since it
    requires comparing across sibling records for the same month.
    """
    _name = "juicy.branch.pl.report"
    _description = "Monthly Branch-wise P&L (Computed View)"
    _auto = False
    _order = "month_year desc, total_sales desc"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet (Branch)")
    month_year = fields.Date(string="Month/Year")
    total_sales = fields.Monetary(
        string="Total Sales",
        help="Juicy + Roll for the month. Swiggy/Zomato/Other Online are "
             "not additional sales - they're payment channels (see the "
             "Swiggy/Zomato columns and Total Online Received below).",
    )
    total_juicy_sales = fields.Monetary(string="Juicy/Dine-in Sales")
    total_roll_sales = fields.Monetary(string="Kolkatha Roll Sales")
    total_swiggy_sales = fields.Monetary(string="Swiggy Received")
    total_zomato_sales = fields.Monetary(string="Zomato Received")
    total_online_sales = fields.Monetary(
        string="Total Online Platforms Received",
        help="Swiggy + Zomato + Other Online Platforms received for the "
             "month - a payment-channel breakdown, already included "
             "within Total Sales collection, not an addition to it.",
    )
    total_direct_expenses = fields.Monetary(string="Total Direct Expenses")
    total_indirect_expenses = fields.Monetary(string="Total Indirect Expenses")
    total_salary_cost = fields.Monetary(string="Total Salary & Advance Cost")
    total_revenue_from_roll = fields.Monetary(
        string="Revenue from Kolkatha Roll Royalty",
        help="Royalty Due + Roll Worker Expenses for this month - see "
             "juicy.kolkatha.roll.pl.report. Added into Net Profit as "
             "additional revenue, on top of the Roll sale already "
             "counted in Total Sales.",
    )
    settlement_sales_deductions = fields.Monetary(
        string="Monthly Settlement Sales Deductions",
        help="Sum of this month's Monthly Settlement Sales Deduction "
             "lines (positive = extra received, negative = shortfall).",
    )
    settlement_direct_expenses = fields.Monetary(
        string="Monthly Settlement Direct Expenses",
        help="Pending Direct Expenses added via this month's Monthly "
             "Settlement.",
    )
    settlement_indirect_expenses = fields.Monetary(
        string="Monthly Settlement Indirect Expenses",
        help="Pending Indirect Expenses (incl. Monthly Salary) added "
             "via this month's Monthly Settlement.",
    )
    net_profit = fields.Monetary(string="Net Profit")
    net_margin_percent = fields.Float(
        string="Net Margin %",
        compute="_compute_net_margin_percent",
    )
    branch_ranking = fields.Integer(
        string="Branch Ranking",
        compute="_compute_branch_ranking",
        help="Rank vs other outlets for the same month, by Net Profit "
             "(1 = highest).",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )

    @api.depends("net_profit", "total_sales")
    def _compute_net_margin_percent(self):
        for rec in self:
            rec.net_margin_percent = (
                (rec.net_profit / rec.total_sales * 100.0)
                if rec.total_sales else 0.0
            )

    def _compute_branch_ranking(self):
        # Group the current recordset by month_year and rank within
        # each month by net_profit descending.
        by_month = {}
        for rec in self:
            by_month.setdefault(rec.month_year, []).append(rec)
        for month, recs in by_month.items():
            ordered = sorted(recs, key=lambda r: r.net_profit, reverse=True)
            for idx, rec in enumerate(ordered, start=1):
                rec.branch_ranking = idx

    def init(self):
        # NOTE: the Kolkatha Roll royalty CTE below is intentionally
        # duplicated from juicy.kolkatha.roll.pl.report's own init()
        # rather than joined against that view's table, since Odoo does
        # not guarantee _auto=False model init() order across models -
        # inlining keeps this view self-contained and safe to (re)create
        # in any order.
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH daily_agg AS (
                    SELECT
                        de.company_id AS company_id,
                        date_trunc('month', de.entry_date)::date AS month_year,
                        SUM(de.sales_amount) AS total_sales,
                        SUM(de.juicy_sale_amount) AS total_juicy_sales,
                        SUM(de.roll_sale_amount) AS total_roll_sales,
                        SUM(de.swiggy_sale_amount) AS total_swiggy_sales,
                        SUM(de.zomato_sale_amount) AS total_zomato_sales,
                        SUM(de.swiggy_sale_amount + de.zomato_sale_amount + de.other_online_sale_amount) AS total_online_sales,
                        SUM(de.total_direct_expenses) AS total_direct_expenses,
                        SUM(de.total_indirect_expenses) AS total_indirect_expenses,
                        SUM(de.total_salary_advance) AS total_salary_cost,
                        SUM(de.net_day_result) AS net_day_result_sum,
                        MAX(de.currency_id) AS currency_id
                    FROM juicy_daily_entry de
                    GROUP BY de.company_id, date_trunc('month', de.entry_date)
                ),
                roll_config AS (
                    SELECT
                        ms.company_id AS company_id,
                        date_trunc('month', ms.month_year)::date AS month_year,
                        ms.roll_royalty_percent AS royalty_percent,
                        COALESCE(SUM(rl.amount), 0) AS total_roll_worker_expenses
                    FROM juicy_monthly_settlement ms
                    LEFT JOIN juicy_monthly_settlement_roll_expense_line rl
                        ON rl.settlement_id = ms.id
                    GROUP BY ms.company_id, date_trunc('month', ms.month_year), ms.roll_royalty_percent
                ),
                settlement_agg AS (
                    SELECT
                        ms.company_id AS company_id,
                        date_trunc('month', ms.month_year)::date AS month_year,
                        COALESCE(sd.total_sales_deductions, 0) AS total_sales_deductions,
                        COALESCE(de.total_settlement_direct_expenses, 0) AS total_settlement_direct_expenses,
                        COALESCE(ie.total_settlement_indirect_expenses, 0) AS total_settlement_indirect_expenses
                    FROM juicy_monthly_settlement ms
                    LEFT JOIN (
                        SELECT settlement_id, SUM(amount) AS total_sales_deductions
                        FROM juicy_monthly_settlement_sales_deduction_line
                        GROUP BY settlement_id
                    ) sd ON sd.settlement_id = ms.id
                    LEFT JOIN (
                        SELECT settlement_id, SUM(amount) AS total_settlement_direct_expenses
                        FROM juicy_monthly_settlement_direct_expense_line
                        GROUP BY settlement_id
                    ) de ON de.settlement_id = ms.id
                    LEFT JOIN (
                        SELECT settlement_id, SUM(amount) AS total_settlement_indirect_expenses
                        FROM juicy_monthly_settlement_indirect_expense_line
                        GROUP BY settlement_id
                    ) ie ON ie.settlement_id = ms.id
                ),
                roll_revenue AS (
                    SELECT
                        d.company_id,
                        d.month_year,
                        (
                            (d.total_roll_sales * COALESCE(c.royalty_percent, 0) / 100.0)
                            + COALESCE(c.total_roll_worker_expenses, 0)
                        ) AS total_revenue_from_roll,
                        COALESCE(s.total_sales_deductions, 0) AS total_sales_deductions,
                        COALESCE(s.total_settlement_direct_expenses, 0) AS total_settlement_direct_expenses,
                        COALESCE(s.total_settlement_indirect_expenses, 0) AS total_settlement_indirect_expenses
                    FROM daily_agg d
                    LEFT JOIN roll_config c
                        ON c.company_id = d.company_id AND c.month_year = d.month_year
                    LEFT JOIN settlement_agg s
                        ON s.company_id = d.company_id AND s.month_year = d.month_year
                )
                SELECT
                    row_number() OVER () AS id,
                    d.company_id AS company_id,
                    d.month_year AS month_year,
                    d.total_sales AS total_sales,
                    d.total_juicy_sales AS total_juicy_sales,
                    d.total_roll_sales AS total_roll_sales,
                    d.total_swiggy_sales AS total_swiggy_sales,
                    d.total_zomato_sales AS total_zomato_sales,
                    d.total_online_sales AS total_online_sales,
                    d.total_direct_expenses AS total_direct_expenses,
                    d.total_indirect_expenses AS total_indirect_expenses,
                    d.total_salary_cost AS total_salary_cost,
                    r.total_revenue_from_roll AS total_revenue_from_roll,
                    r.total_sales_deductions AS settlement_sales_deductions,
                    r.total_settlement_direct_expenses AS settlement_direct_expenses,
                    r.total_settlement_indirect_expenses AS settlement_indirect_expenses,
                    (
                        d.net_day_result_sum + r.total_revenue_from_roll
                        + r.total_sales_deductions
                        - r.total_settlement_direct_expenses
                        - r.total_settlement_indirect_expenses
                    ) AS net_profit,
                    d.currency_id AS currency_id
                FROM daily_agg d
                LEFT JOIN roll_revenue r
                    ON r.company_id = d.company_id AND r.month_year = d.month_year
            )
        """ % self._table)

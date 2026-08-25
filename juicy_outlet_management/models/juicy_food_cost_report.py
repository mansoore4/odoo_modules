# -*- coding: utf-8 -*-
from odoo import api, fields, models, tools


class JuicyFoodCostDailyReport(models.Model):
    """Daily Food Cost Analysis (remark #5 / docx Section 8.1). Confirmed
    gap - no such screen existed; food cost had to be read off manually.
    Food Cost % = Total Direct Expenses / Juicy Sale (excluding Kolkatha
    Roll) x 100, same formula as juicy.daily.entry.food_cost_percentage
    and the Admin Panel dashboard, compared against the outlet's
    configured target (res.company.juicy_target_food_cost_percent).
    """
    _name = "juicy.food.cost.daily.report"
    _description = "Daily Food Cost Analysis (Computed View)"
    _auto = False
    _order = "entry_date desc"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    entry_date = fields.Date(string="Date")
    total_direct_expenses = fields.Monetary(string="Total Direct Expenses")
    sales_amount = fields.Monetary(string="Total Sales")
    food_cost_percent = fields.Float(
        string="Food Cost %",
        help="Total Direct Expenses / Juicy Sale (excluding Kolkatha "
             "Roll) x 100.",
    )
    target_food_cost_percent = fields.Float(string="Target Food Cost %")
    variance_percent = fields.Float(
        string="Variance",
        help="Food Cost % - Target Food Cost %.",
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
                SELECT
                    de.id AS id,
                    de.company_id AS company_id,
                    de.entry_date AS entry_date,
                    COALESCE(de.total_direct_expenses, 0) AS total_direct_expenses,
                    de.sales_amount AS sales_amount,
                    CASE WHEN de.juicy_sale_amount != 0
                        THEN COALESCE(de.total_direct_expenses, 0) / de.juicy_sale_amount * 100.0
                        ELSE 0
                    END AS food_cost_percent,
                    rc.juicy_target_food_cost_percent AS target_food_cost_percent,
                    (
                        CASE WHEN de.juicy_sale_amount != 0
                            THEN COALESCE(de.total_direct_expenses, 0) / de.juicy_sale_amount * 100.0
                            ELSE 0
                        END - rc.juicy_target_food_cost_percent
                    ) AS variance_percent,
                    de.currency_id AS currency_id
                FROM juicy_daily_entry de
                JOIN res_company rc ON rc.id = de.company_id
            )
        """ % self._table)


class JuicyFoodCostMonthlyReport(models.Model):
    """Monthly Food Cost Analysis (docx Section 8.2), aggregated by
    calendar month per outlet, with a trend column vs. the previous
    month (via LAG()).
    """
    _name = "juicy.food.cost.monthly.report"
    _description = "Monthly Food Cost Analysis (Computed View)"
    _auto = False
    _order = "month_year desc"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    month_year = fields.Date(string="Month/Year")
    total_direct_expenses = fields.Monetary(string="Total Direct Expenses")
    sales_amount = fields.Monetary(string="Total Sales")
    food_cost_percent = fields.Float(string="Food Cost %")
    target_food_cost_percent = fields.Float(string="Target Food Cost %")
    variance_percent = fields.Float(
        string="Variance",
        help="Food Cost % - Target Food Cost %.",
    )
    previous_month_food_cost_percent = fields.Float(
        string="Previous Month Food Cost %",
    )
    trend_percent = fields.Float(
        string="Trend vs Previous Month",
        help="Food Cost % - Previous Month Food Cost %. Negative means "
             "food cost improved (went down).",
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
                WITH monthly AS (
                    SELECT
                        de.company_id AS company_id,
                        date_trunc('month', de.entry_date)::date AS month_year,
                        SUM(COALESCE(de.total_direct_expenses, 0)) AS total_direct_expenses,
                        SUM(de.sales_amount) AS sales_amount,
                        SUM(de.juicy_sale_amount) AS juicy_sale_amount,
                        MAX(rc.juicy_target_food_cost_percent) AS target_food_cost_percent,
                        MAX(de.currency_id) AS currency_id
                    FROM juicy_daily_entry de
                    JOIN res_company rc ON rc.id = de.company_id
                    GROUP BY de.company_id, date_trunc('month', de.entry_date)
                ),
                with_pct AS (
                    SELECT
                        m.*,
                        CASE WHEN m.juicy_sale_amount != 0
                            THEN m.total_direct_expenses / m.juicy_sale_amount * 100.0
                            ELSE 0
                        END AS food_cost_percent
                    FROM monthly m
                )
                SELECT
                    row_number() OVER () AS id,
                    w.company_id AS company_id,
                    w.month_year AS month_year,
                    w.total_direct_expenses AS total_direct_expenses,
                    w.sales_amount AS sales_amount,
                    w.food_cost_percent AS food_cost_percent,
                    w.target_food_cost_percent AS target_food_cost_percent,
                    (w.food_cost_percent - w.target_food_cost_percent) AS variance_percent,
                    LAG(w.food_cost_percent) OVER (
                        PARTITION BY w.company_id ORDER BY w.month_year
                    ) AS previous_month_food_cost_percent,
                    (
                        w.food_cost_percent - LAG(w.food_cost_percent) OVER (
                            PARTITION BY w.company_id ORDER BY w.month_year
                        )
                    ) AS trend_percent,
                    w.currency_id AS currency_id
                FROM with_pct w
            )
        """ % self._table)

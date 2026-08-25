# -*- coding: utf-8 -*-
from odoo import api, fields, models, tools


class JuicyKolkathaRollPlReport(models.Model):
    """Monthly Kolkatha Roll royalty P&L (remarks #2 'roll separate P/L'
    and #12 'Kolkatha role royalty management'). Sourced from
    juicy.monthly.settlement, where the Roll Royalty % and Roll Worker
    Expenses (categorized via juicy.expense.category, type = Roll
    Vendor Expense) are entered manually each month - replacing the old
    static juicy.outsourced.product.outlet.config, which was never
    actually used.

    Per the client's 'Monthly P&L and Partners Profit' sheet: the
    royalty (% of monthly Roll sale) + the Roll Worker Expenses is
    treated as REVENUE flowing to the branch/HQ book (Total Revenue
    from Kolkatha Roll = royalty_due + roll_worker_expenses). This
    total is added into the Monthly Branch-wise P&L (see
    juicy.branch.pl.report) as an additional revenue line, on top of -
    not instead of - the Roll sale amount already counted in Total
    Sales.
    """
    _name = "juicy.kolkatha.roll.pl.report"
    _description = "Kolkatha Roll Monthly Royalty P&L (Computed View)"
    _auto = False
    _order = "month_year desc, company_id"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    month_year = fields.Date(string="Month/Year")
    total_roll_sale = fields.Monetary(string="Total Roll Sale (Month)")
    total_roll_paid = fields.Monetary(string="Total Paid to Roll (Month)")
    roll_balance = fields.Monetary(string="Balance")
    royalty_percent = fields.Float(string="Royalty %")
    monthly_roll_worker_expenses = fields.Monetary(
        string="Roll Worker Expenses",
        help="Sum of this month's Roll Worker Expenses (food bill, room "
             "rent, etc.) entered on the Monthly Settlement.",
    )
    royalty_due = fields.Monetary(
        string="Royalty Due",
        help="Total Roll Sale x Royalty %.",
    )
    total_revenue_from_roll = fields.Monetary(
        string="Total Revenue from Kolkatha Roll",
        help="Royalty Due + Roll Worker Expenses. Added as revenue "
             "into the Monthly Branch-wise P&L for this outlet/month.",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )

    def get_totals(self):
        """Totals row for the Kolkatha Roll - Monthly Royalty P&L report."""
        currency = self.currency_id[:1] or self.env.company.currency_id
        return {
            "total_roll_sale": currency.format(sum(self.mapped("total_roll_sale"))),
            "total_roll_paid": currency.format(sum(self.mapped("total_roll_paid"))),
            "roll_balance": currency.format(sum(self.mapped("roll_balance"))),
            "royalty_due": currency.format(sum(self.mapped("royalty_due"))),
            "monthly_roll_worker_expenses": currency.format(
                sum(self.mapped("monthly_roll_worker_expenses"))
            ),
            "total_revenue_from_roll": currency.format(
                sum(self.mapped("total_revenue_from_roll"))
            ),
        }

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH roll_agg AS (
                    SELECT
                        de.company_id AS company_id,
                        date_trunc('month', de.entry_date)::date AS month_year,
                        COALESCE(SUM(de.roll_sale_amount), 0) AS total_roll_sale,
                        COALESCE(SUM(rp.amount), 0) AS total_roll_paid
                    FROM juicy_daily_entry de
                    LEFT JOIN juicy_daily_entry_roll_payment_line rp ON rp.daily_entry_id = de.id
                    GROUP BY de.company_id, date_trunc('month', de.entry_date)
                ),
                roll_config AS (
                    SELECT
                        ms.company_id AS company_id,
                        date_trunc('month', ms.month_year)::date AS month_year,
                        ms.roll_royalty_percent AS royalty_percent,
                        COALESCE(SUM(rl.amount), 0) AS monthly_roll_worker_expenses
                    FROM juicy_monthly_settlement ms
                    LEFT JOIN juicy_monthly_settlement_roll_expense_line rl
                        ON rl.settlement_id = ms.id
                    GROUP BY ms.company_id, date_trunc('month', ms.month_year), ms.roll_royalty_percent
                )
                SELECT
                    row_number() OVER () AS id,
                    r.company_id AS company_id,
                    r.month_year AS month_year,
                    r.total_roll_sale AS total_roll_sale,
                    r.total_roll_paid AS total_roll_paid,
                    (r.total_roll_sale - r.total_roll_paid) AS roll_balance,
                    COALESCE(c.royalty_percent, 0) AS royalty_percent,
                    COALESCE(c.monthly_roll_worker_expenses, 0) AS monthly_roll_worker_expenses,
                    (r.total_roll_sale * COALESCE(c.royalty_percent, 0) / 100.0)
                        AS royalty_due,
                    (
                        (r.total_roll_sale * COALESCE(c.royalty_percent, 0) / 100.0)
                        + COALESCE(c.monthly_roll_worker_expenses, 0)
                    ) AS total_revenue_from_roll,
                    (
                        SELECT MAX(de2.currency_id)
                        FROM juicy_daily_entry de2
                        WHERE de2.company_id = r.company_id
                    ) AS currency_id
                FROM roll_agg r
                LEFT JOIN roll_config c
                    ON c.company_id = r.company_id AND c.month_year = r.month_year
            )
        """ % self._table)

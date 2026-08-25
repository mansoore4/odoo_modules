# -*- coding: utf-8 -*-
from odoo import api, fields, models, tools


class JuicyKolkathaRollDailyReport(models.Model):
    """Dedicated Kolkatha Roll daily Sale/Paid/Balance ledger (remark #1:
    'Kolkatha roll separate section like the sheets'). Non-stored SQL
    view, one row per Daily Entry, mirroring the client's
    'Kolkatha Roll ac. P&L' sheet exactly: Date | Sale | Paid | Balance.

    Balance is a straight per-day Sale - Paid (confirmed against the
    client's own sheet arithmetic, e.g. 9954 - 4910 = 5044) - it is not
    a running/cumulative balance carried across days.
    """
    _name = "juicy.kolkatha.roll.daily.report"
    _description = "Kolkatha Roll Daily Sale/Paid/Balance (Computed View)"
    _auto = False
    _order = "entry_date desc"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    entry_date = fields.Date(string="Date")
    roll_sale_amount = fields.Monetary(string="Sale")
    roll_paid_amount = fields.Monetary(string="Paid")
    roll_balance = fields.Monetary(
        string="Balance",
        help="Sale - Paid for the day.",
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
                    COALESCE(de.roll_sale_amount, 0) AS roll_sale_amount,
                    COALESCE(rp.roll_paid_amount, 0) AS roll_paid_amount,
                    (COALESCE(de.roll_sale_amount, 0) - COALESCE(rp.roll_paid_amount, 0)) AS roll_balance,
                    de.currency_id AS currency_id
                FROM juicy_daily_entry de
                LEFT JOIN (
                    SELECT daily_entry_id, SUM(amount) AS roll_paid_amount
                    FROM juicy_daily_entry_roll_payment_line
                    GROUP BY daily_entry_id
                ) rp ON rp.daily_entry_id = de.id
            )
        """ % self._table)

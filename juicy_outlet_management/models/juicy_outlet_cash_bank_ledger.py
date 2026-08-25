# -*- coding: utf-8 -*-
from odoo import fields, models, tools


class JuicyOutletCashBankLedger(models.Model):
    """Running Cash-on-Hand / Bank-Balance ledger per outlet, one row per
    Daily Entry date (remark: 'Current Bank Balance' / 'Cash on
    Hand' tiles on the client's Day-wise Financial Dashboard sheet).

    Balance = Opening Balance (res.company.juicy_opening_cash/bank_balance,
    set once per outlet) + cumulative money-in - cumulative money-out, up
    to and including that date:
      - Cash: in = till cash collected (cash_amount); out = cash-mode
        direct/indirect expenses + cash-mode salary advances + cash-mode
        Kolkatha Roll payments.
      - Bank: in = bank_amount + card_amount (card settlements land in
        the bank account); out = bank/card-mode direct/indirect expenses
        + bank-mode salary advances + bank/card-mode Kolkatha Roll
        payments.
    """
    _name = "juicy.outlet.cash.bank.ledger"
    _description = "Outlet Cash/Bank Running Balance (Computed View)"
    _auto = False
    _order = "entry_date desc"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    entry_date = fields.Date(string="Date")
    cash_balance = fields.Monetary(string="Cash on Hand")
    bank_balance = fields.Monetary(string="Current Bank Balance")
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH exp AS (
                    SELECT
                        daily_entry_id,
                        SUM(CASE WHEN payment_mode = 'cash' THEN amount ELSE 0 END) AS cash_out,
                        SUM(CASE WHEN payment_mode IN ('bank', 'card') THEN amount ELSE 0 END) AS bank_out
                    FROM juicy_daily_entry_expense_line
                    GROUP BY daily_entry_id
                ),
                sal AS (
                    SELECT
                        daily_entry_id,
                        SUM(CASE WHEN payment_mode = 'cash' THEN advance_amount ELSE 0 END) AS cash_out,
                        SUM(CASE WHEN payment_mode = 'bank' THEN advance_amount ELSE 0 END) AS bank_out
                    FROM juicy_daily_entry_salary_line
                    GROUP BY daily_entry_id
                ),
                roll AS (
                    SELECT
                        daily_entry_id,
                        SUM(CASE WHEN payment_mode = 'cash' THEN amount ELSE 0 END) AS cash_out,
                        SUM(CASE WHEN payment_mode IN ('bank', 'card') THEN amount ELSE 0 END) AS bank_out
                    FROM juicy_daily_entry_roll_payment_line
                    GROUP BY daily_entry_id
                ),
                daily_moves AS (
                    SELECT
                        de.id AS id,
                        de.company_id AS company_id,
                        de.entry_date AS entry_date,
                        (
                            COALESCE(de.cash_amount, 0)
                            - COALESCE(exp.cash_out, 0)
                            - COALESCE(sal.cash_out, 0)
                            - COALESCE(roll.cash_out, 0)
                        ) AS net_cash_move,
                        (
                            (COALESCE(de.bank_amount, 0) + COALESCE(de.card_amount, 0))
                            - COALESCE(exp.bank_out, 0)
                            - COALESCE(sal.bank_out, 0)
                            - COALESCE(roll.bank_out, 0)
                        ) AS net_bank_move
                    FROM juicy_daily_entry de
                    LEFT JOIN exp ON exp.daily_entry_id = de.id
                    LEFT JOIN sal ON sal.daily_entry_id = de.id
                    LEFT JOIN roll ON roll.daily_entry_id = de.id
                )
                SELECT
                    dm.id AS id,
                    dm.company_id AS company_id,
                    dm.entry_date AS entry_date,
                    (
                        COALESCE(rc.juicy_opening_cash_balance, 0)
                        + SUM(dm.net_cash_move) OVER (
                            PARTITION BY dm.company_id ORDER BY dm.entry_date
                        )
                    ) AS cash_balance,
                    (
                        COALESCE(rc.juicy_opening_bank_balance, 0)
                        + SUM(dm.net_bank_move) OVER (
                            PARTITION BY dm.company_id ORDER BY dm.entry_date
                        )
                    ) AS bank_balance,
                    rc.currency_id AS currency_id
                FROM daily_moves dm
                JOIN res_company rc ON rc.id = dm.company_id
            )
        """ % self._table)


class JuicyOutletCurrentBalance(models.Model):
    """Latest running Cash/Bank balance per outlet - one row per company,
    used by both dashboards so they don't have to reason about window
    functions client-side.
    """
    _name = "juicy.outlet.current.balance"
    _description = "Outlet Current Cash/Bank Balance (Computed View)"
    _auto = False
    _order = "company_id"

    company_id = fields.Many2one(comodel_name="res.company", string="Outlet")
    as_of_date = fields.Date(string="As Of")
    cash_balance = fields.Monetary(string="Cash on Hand")
    bank_balance = fields.Monetary(string="Current Bank Balance")
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        default=lambda self: self.env.company.currency_id,
    )

    def init(self):
        # Self-contained (doesn't query juicy_outlet_cash_bank_ledger's
        # table directly) since Odoo doesn't guarantee _auto=False model
        # init() order across models - see the note on
        # juicy.branch.pl.report for the same pattern.
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH exp AS (
                    SELECT
                        daily_entry_id,
                        SUM(CASE WHEN payment_mode = 'cash' THEN amount ELSE 0 END) AS cash_out,
                        SUM(CASE WHEN payment_mode IN ('bank', 'card') THEN amount ELSE 0 END) AS bank_out
                    FROM juicy_daily_entry_expense_line
                    GROUP BY daily_entry_id
                ),
                sal AS (
                    SELECT
                        daily_entry_id,
                        SUM(CASE WHEN payment_mode = 'cash' THEN advance_amount ELSE 0 END) AS cash_out,
                        SUM(CASE WHEN payment_mode = 'bank' THEN advance_amount ELSE 0 END) AS bank_out
                    FROM juicy_daily_entry_salary_line
                    GROUP BY daily_entry_id
                ),
                roll AS (
                    SELECT
                        daily_entry_id,
                        SUM(CASE WHEN payment_mode = 'cash' THEN amount ELSE 0 END) AS cash_out,
                        SUM(CASE WHEN payment_mode IN ('bank', 'card') THEN amount ELSE 0 END) AS bank_out
                    FROM juicy_daily_entry_roll_payment_line
                    GROUP BY daily_entry_id
                ),
                daily_moves AS (
                    SELECT
                        de.company_id AS company_id,
                        de.entry_date AS entry_date,
                        (
                            COALESCE(de.cash_amount, 0)
                            - COALESCE(exp.cash_out, 0)
                            - COALESCE(sal.cash_out, 0)
                            - COALESCE(roll.cash_out, 0)
                        ) AS net_cash_move,
                        (
                            (COALESCE(de.bank_amount, 0) + COALESCE(de.card_amount, 0))
                            - COALESCE(exp.bank_out, 0)
                            - COALESCE(sal.bank_out, 0)
                            - COALESCE(roll.bank_out, 0)
                        ) AS net_bank_move
                    FROM juicy_daily_entry de
                    LEFT JOIN exp ON exp.daily_entry_id = de.id
                    LEFT JOIN sal ON sal.daily_entry_id = de.id
                    LEFT JOIN roll ON roll.daily_entry_id = de.id
                ),
                running AS (
                    SELECT
                        dm.company_id AS company_id,
                        dm.entry_date AS entry_date,
                        (
                            COALESCE(rc.juicy_opening_cash_balance, 0)
                            + SUM(dm.net_cash_move) OVER (
                                PARTITION BY dm.company_id ORDER BY dm.entry_date
                            )
                        ) AS cash_balance,
                        (
                            COALESCE(rc.juicy_opening_bank_balance, 0)
                            + SUM(dm.net_bank_move) OVER (
                                PARTITION BY dm.company_id ORDER BY dm.entry_date
                            )
                        ) AS bank_balance,
                        rc.currency_id AS currency_id
                    FROM daily_moves dm
                    JOIN res_company rc ON rc.id = dm.company_id
                )
                SELECT DISTINCT ON (r.company_id)
                    r.company_id AS id,
                    r.company_id AS company_id,
                    r.entry_date AS as_of_date,
                    r.cash_balance AS cash_balance,
                    r.bank_balance AS bank_balance,
                    r.currency_id AS currency_id
                FROM running r
                ORDER BY r.company_id, r.entry_date DESC
            )
        """ % self._table)

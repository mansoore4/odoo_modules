# -*- coding: utf-8 -*-
from odoo import fields, models


class JuicyDailyEntryRollPaymentLine(models.Model):
    """Kolkatha Roll Payments tab inside the Daily Entry - since Kolkatha
    Roll is an outsourced product, cash/bank/card amounts remitted to the
    Roll expense team are logged here (possibly several payments per
    day). Feeds the Kolkatha Roll daily Sale/Paid/Balance ledger
    (Reports > Kolkatha Roll) and the Cash/Bank ledger.
    """
    _name = "juicy.daily.entry.roll.payment.line"
    _description = "Daily Kolkatha Roll Payment Line"

    daily_entry_id = fields.Many2one(
        comodel_name="juicy.daily.entry",
        string="Daily Entry",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        related="daily_entry_id.company_id", store=True, string="Outlet",
    )
    entry_date = fields.Date(
        related="daily_entry_id.entry_date", store=True, string="Date",
    )
    amount = fields.Monetary(string="Payment Amount", required=True)
    payment_mode = fields.Selection(
        selection=[
            ("cash", "Cash"),
            ("bank", "Bank"),
            ("card", "Card"),
        ],
        default="cash",
        required=True,
    )
    remarks = fields.Char(string="Remarks")
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="daily_entry_id.currency_id",
        store=True,
    )

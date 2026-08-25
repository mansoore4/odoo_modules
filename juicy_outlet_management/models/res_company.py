# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    """Each retail outlet is represented as a separate res.company record
    (existing multi-company setup, already configured per the spec).
    This adds outlet-level defaults used across the daily entry / food
    cost reports.
    """
    _inherit = "res.company"

    juicy_target_food_cost_percent = fields.Float(
        string="Target Food Cost %",
        default=30.0,
        help="Configurable benchmark food cost percentage for this outlet, "
             "used to flag variance in the Food Cost Analysis report.",
    )
    juicy_outlet_sequence = fields.Integer(
        string="Outlet Display Order",
        default=10,
        help="Controls outlet ordering on the Admin Panel / dashboard "
             "(e.g. Valanchery, Pattambi, Cheruthuruthi, ...).",
    )
    juicy_opening_cash_balance = fields.Monetary(
        string="Opening Cash Balance",
        currency_field="currency_id",
        help="Cash-in-hand balance at the point this outlet went live on "
             "this system. The dashboard's running 'Cash on Hand' figure "
             "starts from this and moves with every Daily Entry's "
             "cash-mode collections/payments.",
    )
    juicy_opening_bank_balance = fields.Monetary(
        string="Opening Bank Balance",
        currency_field="currency_id",
        help="Bank balance at the point this outlet went live on this "
             "system. The dashboard's running 'Current Bank Balance' "
             "figure starts from this and moves with every Daily "
             "Entry's bank-mode collections/payments.",
    )
    juicy_franchise_royalty_percent = fields.Float(
        string="Franchise Royalty %",
        default=0.0,
        help="% of this outlet's Shop Profit payable as franchise "
             "royalty, used to default the Partner Profit Distribution "
             "waterfall for this outlet each month.",
    )
    juicy_royalty_tax_percent = fields.Float(
        string="Royalty Tax %",
        default=0.0,
        help="% of the Franchise Royalty amount (not of Shop Profit) "
             "payable as tax on the royalty.",
    )
    juicy_working_partner_percent = fields.Float(
        string="Working Partner & Management %",
        default=0.0,
        help="% of Balance Profit (Shop Profit less Franchise Royalty "
             "and Royalty Tax) retained for the working partner and "
             "management, before splitting the remainder among "
             "investors.",
    )

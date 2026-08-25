# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class JuicyPurchaseEntry(models.Model):
    """Single purchase entry document per outlet per day (mirrors
    juicy.daily.entry's header/line pattern) - Outlet and Day are picked
    once here, then every item purchased that day is added as a line
    below (juicy.purchase.entry.line), each pulling its Unit of Measure
    from the Item (Product) automatically.
    """
    _name = "juicy.purchase.entry"
    _description = "Purchase Entry"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "purchase_date desc, company_id"
    _rec_name = "display_name"

    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Outlet",
        required=True,
        default=lambda self: self.env.company,
        tracking=True,
        help="Defaults to the user's current company; restricted per "
             "accountant via standard multi-company access if needed.",
    )
    purchase_date = fields.Date(
        string="Day",
        required=True,
        default=fields.Date.context_today,
        tracking=True,
    )
    vendor_id = fields.Many2one(
        comodel_name="res.partner",
        string="Vendor",
        required=True,
        tracking=True,
    )
    display_name = fields.Char(compute="_compute_display_name", store=True)
    line_ids = fields.One2many(
        comodel_name="juicy.purchase.entry.line",
        inverse_name="entry_id",
        string="Purchased Items",
    )
    total_amount = fields.Monetary(
        string="Total Purchase Amount",
        compute="_compute_total_amount",
        store=True,
    )
    entered_by = fields.Many2one(
        comodel_name="res.users",
        string="Entered By",
        default=lambda self: self.env.user,
        readonly=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="company_id.currency_id",
        store=True,
    )

    @api.depends("company_id", "purchase_date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = "%s - %s" % (
                rec.company_id.display_name or _("Outlet"),
                rec.purchase_date or "",
            )

    @api.depends("line_ids.total_amount")
    def _compute_total_amount(self):
        for rec in self:
            rec.total_amount = sum(rec.line_ids.mapped("total_amount"))

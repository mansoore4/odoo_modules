# -*- coding: utf-8 -*-
from odoo import fields, models


class ResPartner(models.Model):
    """Partner (owner/investor) users are restricted to viewing only the
    outlet(s) assigned to them. This many2many drives both the record
    rules (Section 17) and the Partner Profit Distribution configuration
    (Section 13).
    """
    _inherit = "res.partner"

    juicy_assigned_outlet_ids = fields.Many2many(
        comodel_name="res.company",
        relation="juicy_partner_outlet_rel",
        column1="partner_id",
        column2="company_id",
        string="Assigned Outlets",
        help="Outlets this partner/investor is allowed to see reports and "
             "dashboards for. Also used as the default outlet list when "
             "configuring their Profit Distribution shares.",
    )
    juicy_is_outlet_partner = fields.Boolean(
        string="Is Outlet Investor/Partner",
        help="Marks this contact as an investor/partner for the Daily "
             "Outlet Management module, so they show up in the partner "
             "selection lists in Section 13.",
    )

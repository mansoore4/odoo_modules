# -*- coding: utf-8 -*-
from odoo import _, api, models
from odoo.exceptions import UserError


class JuicyMonthlySettlementLineLockMixin(models.AbstractModel):
    """Shared guard for the four Monthly Settlement line models: blocks
    create/write once the parent settlement is Confirmed, mirroring the
    lock on juicy.monthly.settlement itself so a confirmed month's
    figures can't change via its line tabs either.
    """
    _name = "juicy.monthly.settlement.line.lock.mixin"
    _description = "Monthly Settlement Line Lock Mixin"

    @api.model_create_multi
    def create(self, vals_list):
        Settlement = self.env["juicy.monthly.settlement"]
        for vals in vals_list:
            settlement_id = vals.get("settlement_id")
            if settlement_id and Settlement.browse(settlement_id).state == "confirmed":
                raise UserError(_(
                    "This Monthly Settlement is confirmed and locked. "
                    "Reset it to Draft first if you need to add lines."
                ))
        return super().create(vals_list)

    def write(self, vals):
        for line in self:
            if line.settlement_id.state == "confirmed":
                raise UserError(_(
                    "This Monthly Settlement is confirmed and locked. "
                    "Reset it to Draft first if you need to make changes."
                ))
        return super().write(vals)

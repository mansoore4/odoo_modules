# -*- coding: utf-8 -*-
from odoo import _, fields, models


class JuicyPartnerProfitDistributionGenerate(models.TransientModel):
    """One-click generation of the monthly Partner Profit Distribution:
    for every outlet with at least one configured Partner Outlet Share,
    get-or-create its distribution record for the chosen period, refresh
    its royalty/tax/working-partner % from the outlet config, and fill in
    one line per partner holding a share in that outlet - pulling the
    profit figure from the Branch P&L. An outlet/period is only included
    once its Monthly Settlement has been Confirmed, since that's the
    signal the month's figures are final; unconfirmed/missing settlements
    are skipped and reported back so nothing gets paid out against
    unfinished data. Distributions already marked Paid are left untouched.
    """
    _name = "juicy.partner.profit.distribution.generate"
    _description = "Generate Monthly Partner Profit Distribution"

    period = fields.Date(
        string="Period (Month/Year)",
        required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
        help="Any date within the month to generate - normalized to the "
             "1st.",
    )

    def action_generate(self):
        self.ensure_one()
        period = self.period.replace(day=1)

        Share = self.env["juicy.partner.outlet.share"]
        Settlement = self.env["juicy.monthly.settlement"]
        Distribution = self.env["juicy.partner.profit.distribution"]
        Line = self.env["juicy.partner.profit.distribution.line"]

        confirmed_outlets = set(Settlement.search([
            ("month_year", "=", period),
            ("state", "=", "confirmed"),
        ]).mapped("company_id").ids)

        shares = Share.search([])
        outlets = shares.mapped("company_id")

        created, updated, skipped_paid = 0, 0, 0
        skipped_unconfirmed = set()

        for outlet in outlets:
            if outlet.id not in confirmed_outlets:
                skipped_unconfirmed.add(outlet.display_name)
                continue

            distribution = Distribution.search([
                ("company_id", "=", outlet.id),
                ("month_year", "=", period),
            ], limit=1)
            if distribution and distribution.payment_status == "paid":
                skipped_paid += 1
                continue
            if not distribution:
                distribution = Distribution.create({
                    "company_id": outlet.id,
                    "month_year": period,
                })
                created += 1
            else:
                updated += 1

            distribution.franchise_royalty_percent = outlet.juicy_franchise_royalty_percent
            distribution.royalty_tax_percent = outlet.juicy_royalty_tax_percent
            distribution.working_partner_percent = outlet.juicy_working_partner_percent
            distribution._compute_shop_profit()

            existing_partners = distribution.partner_line_ids.mapped("partner_id")
            for share in shares.filtered(lambda s, o=outlet: s.company_id == o):
                if share.partner_id in existing_partners:
                    line = distribution.partner_line_ids.filtered(
                        lambda l, p=share.partner_id: l.partner_id == p
                    )
                    line.share_percent = share.share_percent
                else:
                    Line.create({
                        "distribution_id": distribution.id,
                        "partner_id": share.partner_id.id,
                        "share_percent": share.share_percent,
                    })
            distribution.partner_line_ids._compute_partner_share_amount()

        message_parts = [_("%d distribution(s) created, %d updated.") % (created, updated)]
        if skipped_paid:
            message_parts.append(_(
                "%d already-Paid distribution(s) were left untouched."
            ) % skipped_paid)
        if skipped_unconfirmed:
            message_parts.append(_(
                "Skipped outlet(s) with no Confirmed Monthly Settlement "
                "for this period: %s."
            ) % ", ".join(sorted(skipped_unconfirmed)))

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Distribution Generated"),
                "message": " ".join(str(p) for p in message_parts),
                "sticky": True,
                "next": {
                    "type": "ir.actions.act_window",
                    "name": _("Partner Profit Distribution - %s") % period.strftime("%B %Y"),
                    "res_model": "juicy.partner.profit.distribution",
                    "view_mode": "list,form",
                    "domain": [("month_year", "=", period)],
                    "context": {"search_default_group_company": 1},
                },
            },
        }

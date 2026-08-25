# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class JuicyPartnerOutletShare(models.Model):
    """Configuration: how much of a given outlet's profit a partner is
    entitled to. A partner can hold a stake in more than one outlet, at
    different percentages. The sum of all partners' shares configured
    for a given outlet must not exceed 100%.
    """
    _name = "juicy.partner.outlet.share"
    _description = "Partner Outlet Profit Share Configuration"
    _rec_name = "partner_id"

    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Partner",
        required=True,
        domain=[("juicy_is_outlet_partner", "=", True)],
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Outlet",
        required=True,
    )
    share_percent = fields.Float(string="Profit Share %", required=True)

    _partner_outlet_uniq = models.Constraint(
        "unique(partner_id, company_id)",
        "This partner already has a profit share configured for this outlet.",
    )

    @api.constrains("company_id", "share_percent")
    def _check_total_share(self):
        for rec in self:
            others = self.search([
                ("company_id", "=", rec.company_id.id),
                ("id", "!=", rec.id),
            ])
            total = sum(others.mapped("share_percent")) + rec.share_percent
            if total > 100:
                raise ValidationError(
                    "Total profit share configured for outlet %s would be "
                    "%.2f%%, exceeding 100%%. Please adjust the shares."
                    % (rec.company_id.display_name, total)
                )


class JuicyPartnerProfitDistribution(models.Model):
    """Computed profit-distribution waterfall for a given outlet/branch and
    month (Section 13): Shop Profit, less Franchise Royalty, less Royalty
    Tax, Balance Profit, less Working Partner & Management, Net Profit
    Distribution to Investors - then split across the branch's partners
    per their configured Outlet Share.
    """
    _name = "juicy.partner.profit.distribution"
    _description = "Partner Profit Distribution"
    _order = "month_year desc, company_id"
    _rec_name = "display_name"

    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Outlet (Branch)",
        required=True,
        default=lambda self: self.env.company,
    )
    month_year = fields.Date(
        string="Month",
        required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
        help="Any date within the month - normalized to the 1st on change.",
    )
    display_name = fields.Char(compute="_compute_display_name", store=True)

    shop_profit = fields.Monetary(
        string="Shop Profit",
        compute="_compute_shop_profit",
        store=True,
        help="Pulled from the Monthly Branch-wise P&L (Section 12).",
    )
    franchise_royalty_percent = fields.Float(
        string="Franchise Royalty %",
        help="Defaulted from the outlet's configured Franchise Royalty %, "
             "editable per month.",
    )
    franchise_royalty_amount = fields.Monetary(
        string="Less: Franchise Royalty",
        compute="_compute_franchise_royalty_amount",
        store=True,
    )
    royalty_tax_percent = fields.Float(
        string="Royalty Tax %",
        help="% of the Franchise Royalty amount (not of Shop Profit). "
             "Defaulted from the outlet's configured Royalty Tax %.",
    )
    royalty_tax_amount = fields.Monetary(
        string="Less: Royalty Tax",
        compute="_compute_royalty_tax_amount",
        store=True,
    )
    balance_profit = fields.Monetary(
        string="Balance Profit",
        compute="_compute_balance_profit",
        store=True,
    )
    working_partner_percent = fields.Float(
        string="Working Partner & Management %",
        help="% of Balance Profit. Defaulted from the outlet's configured "
             "Working Partner & Management %.",
    )
    working_partner_amount = fields.Monetary(
        string="Less: Working Partner & Management",
        compute="_compute_working_partner_amount",
        store=True,
    )
    net_profit_distribution = fields.Monetary(
        string="Net Profit Distribution to Investors",
        compute="_compute_net_profit_distribution",
        store=True,
    )

    partner_line_ids = fields.One2many(
        comodel_name="juicy.partner.profit.distribution.line",
        inverse_name="distribution_id",
        string="Partner Distribution Lines",
    )
    total_partner_share_amount = fields.Monetary(
        string="Total Share Across All Partners",
        compute="_compute_total_partner_share_amount",
        store=True,
    )
    payment_status = fields.Selection(
        selection=[
            ("pending", "Pending"),
            ("paid", "Paid"),
        ],
        default="pending",
    )
    payment_date = fields.Date(string="Payment Date", copy=False)
    payment_mode = fields.Selection(
        selection=[
            ("cash", "Cash"),
            ("bank", "Bank"),
        ],
        string="Paid Via",
        copy=False,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="company_id.currency_id",
        store=True,
    )

    _company_month_uniq = models.Constraint(
        "unique(company_id, month_year)",
        "A Profit Distribution already exists for this outlet and month.",
    )

    @api.onchange("month_year")
    def _onchange_month_year(self):
        for rec in self:
            if rec.month_year and rec.month_year.day != 1:
                rec.month_year = rec.month_year.replace(day=1)

    @api.depends("company_id", "month_year")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = "%s - %s" % (
                rec.company_id.display_name or _("Outlet"),
                rec.month_year.strftime("%B %Y") if rec.month_year else "",
            )

    @api.depends("company_id", "month_year")
    def _compute_shop_profit(self):
        PL = self.env["juicy.branch.pl.report"]
        for rec in self:
            if not (rec.company_id and rec.month_year):
                rec.shop_profit = 0.0
                continue
            report = PL.search([
                ("company_id", "=", rec.company_id.id),
                ("month_year", "=", rec.month_year.replace(day=1)),
            ], limit=1)
            rec.shop_profit = report.net_profit if report else 0.0

    @api.depends("shop_profit", "franchise_royalty_percent")
    def _compute_franchise_royalty_amount(self):
        for rec in self:
            rec.franchise_royalty_amount = (
                rec.shop_profit * rec.franchise_royalty_percent / 100.0
            )

    @api.depends("franchise_royalty_amount", "royalty_tax_percent")
    def _compute_royalty_tax_amount(self):
        for rec in self:
            rec.royalty_tax_amount = (
                rec.franchise_royalty_amount * rec.royalty_tax_percent / 100.0
            )

    @api.depends("shop_profit", "franchise_royalty_amount", "royalty_tax_amount")
    def _compute_balance_profit(self):
        for rec in self:
            rec.balance_profit = (
                rec.shop_profit - rec.franchise_royalty_amount - rec.royalty_tax_amount
            )

    @api.depends("balance_profit", "working_partner_percent")
    def _compute_working_partner_amount(self):
        for rec in self:
            rec.working_partner_amount = (
                rec.balance_profit * rec.working_partner_percent / 100.0
            )

    @api.depends("balance_profit", "working_partner_amount")
    def _compute_net_profit_distribution(self):
        for rec in self:
            rec.net_profit_distribution = rec.balance_profit - rec.working_partner_amount

    @api.depends("partner_line_ids.partner_share_amount")
    def _compute_total_partner_share_amount(self):
        for rec in self:
            rec.total_partner_share_amount = sum(
                rec.partner_line_ids.mapped("partner_share_amount")
            )

    def write(self, vals):
        if "payment_status" not in vals:
            for rec in self:
                if rec.payment_status == "paid":
                    raise UserError(_(
                        "This Profit Distribution is marked Paid and is "
                        "locked. Reset it to Pending first if you need to "
                        "make changes."
                    ))
        return super().write(vals)

    def action_reset_to_pending(self):
        self.write({"payment_status": "pending", "payment_date": False, "payment_mode": False})

    def action_populate_partners(self):
        """Convenience action: pull this outlet's configured royalty/tax/
        working-partner % and Shop Profit, then fill in one line per
        partner the outlet has a configured profit share for
        (juicy.partner.outlet.share is the single source of truth for
        this - not res.partner.juicy_assigned_outlet_ids, which only
        drives visibility/security scope).
        """
        Share = self.env["juicy.partner.outlet.share"]
        Line = self.env["juicy.partner.profit.distribution.line"]
        for rec in self:
            rec.franchise_royalty_percent = rec.company_id.juicy_franchise_royalty_percent
            rec.royalty_tax_percent = rec.company_id.juicy_royalty_tax_percent
            rec.working_partner_percent = rec.company_id.juicy_working_partner_percent
            rec._compute_shop_profit()

            existing_partners = rec.partner_line_ids.mapped("partner_id")
            shares = Share.search([("company_id", "=", rec.company_id.id)])
            for share in shares:
                if share.partner_id in existing_partners:
                    continue
                Line.create({
                    "distribution_id": rec.id,
                    "partner_id": share.partner_id.id,
                    "share_percent": share.share_percent,
                })
            rec.partner_line_ids._compute_partner_share_amount()

    def action_recompute_lines(self):
        """Force-refresh shop_profit (and everything derived from it) from
        the current Branch P&L. Needed because juicy.branch.pl.report is a
        non-stored SQL view, so the stored compute on this record can't
        auto-recompute when the underlying Daily Entries/Monthly
        Settlement change after the record was first populated.
        """
        for rec in self:
            if rec.payment_status == "paid":
                raise UserError(_(
                    "This Profit Distribution is marked Paid and is "
                    "locked. Reset it to Pending first if you need to "
                    "recompute it."
                ))
            rec._compute_shop_profit()
            rec.partner_line_ids._compute_partner_share_amount()


class JuicyPartnerProfitDistributionLine(models.Model):
    """Per-partner line within a branch's profit distribution for a given
    month.
    """
    _name = "juicy.partner.profit.distribution.line"
    _description = "Partner Profit Distribution Line"

    distribution_id = fields.Many2one(
        comodel_name="juicy.partner.profit.distribution",
        string="Distribution",
        required=True,
        ondelete="cascade",
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Partner",
        required=True,
        domain=[("juicy_is_outlet_partner", "=", True)],
    )
    share_percent = fields.Float(string="Ownership %")
    partner_share_amount = fields.Monetary(
        string="Partner's Share Amount",
        compute="_compute_partner_share_amount",
        store=True,
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Currency",
        related="distribution_id.currency_id",
        store=True,
    )

    _distribution_partner_uniq = models.Constraint(
        "unique(distribution_id, partner_id)",
        "This partner already has a line on this Profit Distribution.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        Distribution = self.env["juicy.partner.profit.distribution"]
        for vals in vals_list:
            distribution_id = vals.get("distribution_id")
            if distribution_id and Distribution.browse(distribution_id).payment_status == "paid":
                raise UserError(_(
                    "This Profit Distribution is marked Paid and is "
                    "locked. Reset it to Pending first if you need to "
                    "add lines."
                ))
        return super().create(vals_list)

    def write(self, vals):
        for line in self:
            if line.distribution_id.payment_status == "paid":
                raise UserError(_(
                    "This Profit Distribution is marked Paid and is "
                    "locked. Reset it to Pending first if you need to "
                    "make changes."
                ))
        return super().write(vals)

    @api.depends("share_percent", "distribution_id.net_profit_distribution")
    def _compute_partner_share_amount(self):
        for line in self:
            line.partner_share_amount = (
                line.distribution_id.net_profit_distribution * line.share_percent / 100.0
            )

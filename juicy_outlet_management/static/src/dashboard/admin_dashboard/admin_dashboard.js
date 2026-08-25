import { Component, useState, onWillStart } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { formatCurrency } from "@web/core/currency";

export class JuicyAdminDashboard extends Component {
    static template = "juicy_outlet_management.AdminDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.state = useState({
            outlets: [],
            loading: true,
        });

        onWillStart(async () => {
            await this.loadDashboardData();
        });
    }

    formatAmount(value, currencyId) {
        return formatCurrency(value || 0, currencyId);
    }

    foodCostClass(pct) {
        if (pct === null || pct === undefined) {
            return "o_juicy_tile_muted";
        }
        if (pct > 40) {
            return "o_juicy_tile_danger";
        }
        if (pct >= 35) {
            return "o_juicy_tile_warning";
        }
        return "o_juicy_tile_success";
    }

    async loadDashboardData() {
        this.state.loading = true;
        const outlets = await this.orm.searchRead(
            "juicy.admin.outlet.dashboard",
            [],
            [
                "company_id",
                "yesterday_sale",
                "this_month_sale",
                "monthly_avg_food_cost_percent",
            ],
            { order: "outlet_sequence" }
        );
        const companies = await this.orm.searchRead(
            "res.company",
            [["id", "in", outlets.map((o) => o.company_id[0])]],
            ["id", "currency_id"]
        );
        const currencyByCompany = Object.fromEntries(
            companies.map((c) => [c.id, c.currency_id?.[0]])
        );
        this.state.outlets = outlets.map((o) => ({
            ...o,
            currencyId: currencyByCompany[o.company_id[0]],
        }));
        this.state.loading = false;
    }

    async openOutlet(companyId) {
        await this.actionService.doAction("juicy_outlet_management.action_juicy_day_dashboard", {
            additionalContext: { default_company_id: companyId },
        });
    }
}

registry.category("actions").add("juicy_admin_dashboard", JuicyAdminDashboard);

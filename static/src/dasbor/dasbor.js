/** Dasbor Stayloka (client action "stayloka_dasbor"). Data dari stayloka.dasbor.ambil_data. */
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class StaylokaDasbor extends Component {
    static template = "stayloka.Dasbor";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, memuat: false });
        onWillStart(() => this.muat());
    }

    async muat() {
        this.state.memuat = true;
        try {
            this.state.data = await this.orm.call("stayloka.dasbor", "ambil_data", []);
        } finally {
            this.state.memuat = false;
        }
    }

    buka(aksi) {
        if (aksi) {
            this.action.doAction(aksi);
        }
    }

    kelasKartu(kartu) {
        return "card h-100 stayloka-kartu stayloka-nada-" + kartu.nada + (kartu.aksi ? " stayloka-bisa-klik" : "");
    }
}

registry.category("actions").add("stayloka_dasbor", StaylokaDasbor);

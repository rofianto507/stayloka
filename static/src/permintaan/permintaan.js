/**
 * Permintaan tamu baru dari TV: bunyi, pemberitahuan dengan tombol Lihat, dan layar yang sedang
 * terbuka (Permintaan Tamu, Status Kamar, Dasbor) menyegarkan sendiri.
 *
 * Pesannya dikirim server hanya ke staf dan owner properti bersangkutan (models/layanan.py).
 */
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useBus } from "@web/core/utils/hooks";
import { kanbanView } from "@web/views/kanban/kanban_view";
import { listView } from "@web/views/list/list_view";

export const PERMINTAAN_BARU = "STAYLOKA:PERMINTAAN_BARU";

let audio = null;

/** Dua nada seperti bel, dibuat langsung oleh peramban (tanpa berkas suara). */
export async function bunyikanBel() {
    const Konteks = window.AudioContext || window.webkitAudioContext;
    if (!Konteks) {
        return;
    }
    audio ||= new Konteks();
    // Peramban menahan suara sampai halaman pernah diklik; resume() gagal diam-diam sebelum itu
    await audio.resume();
    if (audio.state !== "running") {
        return;
    }
    const mulai = audio.currentTime;
    // Diulang dua kali supaya terdengar di meja resepsionis yang ramai
    for (const [jeda, frekuensi] of [[0, 988], [0.22, 784], [0.9, 988], [1.12, 784]]) {
        const nada = audio.createOscillator();
        const keras = audio.createGain();
        nada.type = "sine";
        nada.frequency.value = frekuensi;
        keras.gain.setValueAtTime(0.0001, mulai + jeda);
        keras.gain.exponentialRampToValueAtTime(0.5, mulai + jeda + 0.02);
        keras.gain.exponentialRampToValueAtTime(0.0001, mulai + jeda + 0.6);
        nada.connect(keras).connect(audio.destination);
        nada.start(mulai + jeda);
        nada.stop(mulai + jeda + 0.65);
    }
}

export const permintaanService = {
    dependencies: ["action", "bus_service", "notification"],
    start(env, { action, bus_service, notification }) {
        bus_service.subscribe("stayloka_permintaan", ({ kamar, nama }) => {
            bunyikanBel().catch(() => {});
            const tutup = notification.add(_t("Kamar %s: %s", kamar, nama), {
                title: _t("Permintaan Tamu"),
                type: "warning",
                sticky: true,
                buttons: [
                    {
                        name: _t("Lihat"),
                        primary: true,
                        onClick: () => {
                            tutup();
                            action.doAction("stayloka.action_stayloka_permintaan", { clearBreadcrumbs: true });
                        },
                    },
                ],
            });
            env.bus.trigger(PERMINTAAN_BARU);
        });
        bus_service.start();
    },
};

registry.category("services").add("stayloka_permintaan", permintaanService);

/** Daftar dan kanban yang memuat ulang datanya saat ada permintaan baru. */
function segarSendiri(tampilan) {
    return {
        ...tampilan,
        Controller: class extends tampilan.Controller {
            setup() {
                super.setup();
                useBus(this.env.bus, PERMINTAAN_BARU, () => this.model.load());
            }
        },
    };
}

registry.category("views").add("stayloka_list_segar", segarSendiri(listView));
registry.category("views").add("stayloka_kanban_segar", segarSendiri(kanbanView));

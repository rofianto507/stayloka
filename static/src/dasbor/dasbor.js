import {
    Component,
    onMounted,
    onPatched,
    onWillStart,
    onWillUnmount,
    useExternalListener,
    useRef,
    useState,
} from "@odoo/owl";
import { loadCSS, loadJS } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { PERMINTAAN_BARU } from "../permintaan/permintaan";

// Pustaka grafik dan kalender dimuat hanya saat dasbor dibuka (lihat static/lib/VERSI.txt).
const PUSTAKA_JS = ["/stayloka/static/lib/echarts/echarts.min.js", "/stayloka/static/lib/flatpickr/flatpickr.min.js"];
const PUSTAKA_CSS = ["/stayloka/static/lib/flatpickr/flatpickr.min.css"];

// Warna seri sudah divalidasi (skill dataviz); warna status hanya dipakai bila warnanya bermakna status.
const WARNA = {
    seri1: "#2f4fb3",
    seri2: "#FF6B4A",
    baik: "#0aac23",
    waspada: "#fbb315",
    serius: "#f18a59",
    bahaya: "#dc3c3d",
    netral: "#9a9fb0",
    berhenti: "#4A5272", // abu tua: dibedakan dari draf (netral) yang abu muda
};
const TINTA = { utama: "#191919", kedua: "#666666", grid: "#e7e7e7", sumbu: "#c2c2c2", permukaan: "#ffffff" };
const HURUF = 'system-ui, -apple-system, "Segoe UI", sans-serif';

const LOKAL_ID = {
    weekdays: {
        shorthand: ["Min", "Sen", "Sel", "Rab", "Kam", "Jum", "Sab"],
        longhand: ["Minggu", "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"],
    },
    months: {
        shorthand: ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"],
        longhand: ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
            "Oktober", "November", "Desember"],
    },
    firstDayOfWeek: 1,
    rangeSeparator: " - ",
    ordinal: () => "",
    time_24hr: true,
};

const PRESET = [
    { kode: "7", label: "7 hari" },
    { kode: "30", label: "30 hari" },
    { kode: "90", label: "90 hari" },
    { kode: "bulan", label: "Bulan ini" },
];

const angka = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 1 });

function iso(tanggal) {
    const dua = (n) => String(n).padStart(2, "0");
    return tanggal.getFullYear() + "-" + dua(tanggal.getMonth() + 1) + "-" + dua(tanggal.getDate());
}

function ringkas(nilai) {
    const mutlak = Math.abs(nilai);
    if (mutlak >= 1e9) {
        return angka.format(nilai / 1e9) + " M";
    }
    if (mutlak >= 1e6) {
        return angka.format(nilai / 1e6) + " jt";
    }
    if (mutlak >= 1e4) {
        return angka.format(nilai / 1e3) + " rb";
    }
    return angka.format(nilai);
}

export function formatNilai(nilai, satuan, padat = false) {
    if (nilai === null || nilai === undefined) {
        return "–";
    }
    if (satuan === "persen") {
        return angka.format(nilai) + "%";
    }
    if (satuan === "rupiah") {
        return "Rp " + (padat ? ringkas(nilai) : new Intl.NumberFormat("id-ID").format(Math.round(nilai)));
    }
    return padat ? ringkas(nilai) : angka.format(nilai);
}

/** Menyusun opsi ECharts dari data netral server (models/dasbor.py, _grafik). */
export function opsiGrafik(g) {
    if (g.jenis === "donat") {
        return opsiDonat(g);
    }
    const mendatar = g.jenis === "batang";
    const legenda = g.seri.length >= 2;
    const sumbuKategori = {
        type: "category",
        data: g.kategori,
        inverse: mendatar,
        axisLine: { lineStyle: { color: TINTA.sumbu } },
        axisTick: { show: false },
        axisLabel: { color: TINTA.kedua, hideOverlap: true },
    };
    const sumbuNilai = {
        type: "value",
        min: 0,
        max: g.satuan === "persen" ? 100 : null,
        minInterval: g.satuan === "jumlah" ? 1 : null,
        splitLine: { lineStyle: { color: TINTA.grid, width: 1, type: "solid" } },
        axisLabel: { color: TINTA.kedua, formatter: (v) => formatNilai(v, g.satuan, true) },
    };
    const terakhir = g.seri.length - 1;
    const seri = g.seri.map((s, i) => {
        const warna = WARNA[s.warna] || WARNA.seri1;
        if (g.jenis === "garis") {
            return {
                name: s.nama,
                type: "line",
                data: s.data,
                showSymbol: g.kategori.length <= 14,
                symbol: "circle",
                symbolSize: 8,
                lineStyle: { width: 2, color: warna, cap: "round", join: "round" },
                itemStyle: { color: warna, borderColor: TINTA.permukaan, borderWidth: 2 },
                areaStyle: { color: warna, opacity: 0.1 },
                emphasis: { focus: "none" },
            };
        }
        // Batang: ujung data membulat 4px, pangkal di garis dasar tetap persegi.
        const ujung = !g.tumpuk || i === terakhir ? 4 : 0;
        const radius = mendatar ? [0, ujung, ujung, 0] : [ujung, ujung, 0, 0];
        const satuSeri = g.seri.length === 1;
        return {
            name: s.nama,
            type: "bar",
            stack: g.tumpuk ? "total" : null,
            barMaxWidth: 24,
            barGap: "12%",
            data: g.warna_item
                ? s.data.map((v, j) => ({ value: v, itemStyle: { color: WARNA[g.warna_item[j]] || warna } }))
                : s.data,
            itemStyle: {
                color: warna,
                borderRadius: radius,
                borderColor: g.tumpuk ? TINTA.permukaan : null,
                borderWidth: g.tumpuk ? 1 : 0,
            },
            // Angka di ujung batang hanya untuk batang mendatar satu seri (kategorinya sedikit).
            label: {
                show: mendatar && satuSeri,
                position: "right",
                color: TINTA.utama,
                formatter: (p) => formatNilai(p.value, g.satuan, true),
            },
        };
    });
    return {
        animationDuration: 300,
        textStyle: { fontFamily: HURUF, color: TINTA.kedua },
        grid: { left: 8, right: mendatar ? 40 : 16, top: legenda ? 36 : 12, bottom: 4, containLabel: true },
        legend: legenda
            ? {
                  top: 0,
                  left: 0,
                  icon: "roundRect",
                  itemWidth: 12,
                  itemHeight: 12,
                  textStyle: { color: TINTA.kedua },
              }
            : { show: false },
        tooltip: {
            trigger: "axis",
            axisPointer: { type: g.jenis === "garis" ? "line" : "shadow" },
            valueFormatter: (v) => formatNilai(v, g.satuan),
            textStyle: { color: TINTA.utama },
        },
        xAxis: mendatar ? sumbuNilai : sumbuKategori,
        yAxis: mendatar ? sumbuKategori : sumbuNilai,
        series: seri,
    };
}

/** Donat: bagian dari satu keseluruhan (maks. 5 irisan); warna irisan = warna status. */
function opsiDonat(g) {
    const seri = g.seri[0];
    const total = seri.data.reduce((a, v) => a + (v || 0), 0);
    // Irisan bernilai 0 tidak digambar (tetap ada di tampilan tabel).
    const data = g.kategori
        .map((nama, i) => ({
            name: nama,
            value: seri.data[i],
            itemStyle: { color: WARNA[g.warna_item ? g.warna_item[i] : seri.warna] },
        }))
        .filter((d) => d.value);
    return {
        animationDuration: 300,
        textStyle: { fontFamily: HURUF, color: TINTA.kedua },
        legend: { bottom: 0, left: "center", icon: "roundRect", itemWidth: 12, itemHeight: 12,
            textStyle: { color: TINTA.kedua } },
        tooltip: { trigger: "item", textStyle: { color: TINTA.utama },
            formatter: (p) => p.name + ": <b>" + formatNilai(p.value, g.satuan) + "</b> (" + angka.format(p.percent) + "%)" },
        title: { text: angka.format(total), subtext: "total", left: "center", top: "34%",
            textStyle: { color: TINTA.utama, fontSize: 28, fontWeight: 700, fontFamily: HURUF },
            subtextStyle: { color: TINTA.kedua, fontSize: 12 } },
        series: [{
            type: "pie",
            name: seri.nama,
            radius: ["52%", "76%"],
            center: ["50%", "44%"],
            avoidLabelOverlap: true,
            label: { show: false },
            labelLine: { show: false },
            itemStyle: { borderColor: TINTA.permukaan, borderWidth: 2, borderRadius: 4 },
            data,
        }],
    };
}

export class StaylokaDasbor extends Component {
    static template = "stayloka.Dasbor";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.root = useRef("root");
        this.inputTanggal = useRef("tanggal");
        this.preset = PRESET;
        this.state = useState({ data: null, memuat: false, preset: "30", tabel: {}, properti: false });
        this.grafik = new Map(); // id -> { chart, data }
        this.kalender = null;
        // Kartu Permintaan Tamu ikut berubah tanpa memuat ulang halaman
        useBus(this.env.bus, PERMINTAAN_BARU, () => this.muatUlang());

        onWillStart(async () => {
            await Promise.all([
                ...PUSTAKA_CSS.map((url) => loadCSS(url)),
                ...PUSTAKA_JS.map((url) => loadJS(url)),
                this.muat(),
            ]);
        });
        onMounted(() => {
            this.pasangKalender();
            this.gambar();
        });
        onPatched(() => {
            this.pasangKalender();
            this.gambar();
        });
        onWillUnmount(() => {
            for (const { chart } of this.grafik.values()) {
                chart.dispose();
            }
            this.grafik.clear();
            if (this.kalender) {
                this.kalender.destroy();
            }
        });
        useExternalListener(window, "resize", () => {
            for (const { chart } of this.grafik.values()) {
                chart.resize();
            }
        });
    }

    async muat(mulai, akhir) {
        this.state.memuat = true;
        try {
            const kw = mulai ? { mulai, akhir } : {};
            kw.properti_id = this.state.properti || false;
            this.state.data = await this.orm.call("stayloka.dasbor", "ambil_data", [], kw);
            // Server menentukan pilihan awal: mitra = propertinya sendiri, pengelola = semua mitra.
            this.state.properti = this.state.data.mitra.terpilih;
            if (this.kalender) {
                this.kalender.setDate([this.state.data.periode.mulai, this.state.data.periode.akhir], false);
            }
        } finally {
            this.state.memuat = false;
        }
    }

    muatUlang() {
        const p = this.state.data && this.state.data.periode;
        return p ? this.muat(p.mulai, p.akhir) : this.muat();
    }

    ubahMitra(ev) {
        this.state.properti = Number(ev.target.value) || false;
        return this.muatUlang();
    }

    pilihPreset(kode) {
        const akhir = new Date();
        let mulai;
        if (kode === "bulan") {
            mulai = new Date(akhir.getFullYear(), akhir.getMonth(), 1);
        } else {
            mulai = new Date(akhir);
            mulai.setDate(akhir.getDate() - Number(kode) + 1);
        }
        this.state.preset = kode;
        return this.muat(iso(mulai), iso(akhir));
    }

    pasangKalender() {
        const el = this.inputTanggal.el;
        if (this.kalender || !el || !window.flatpickr || !this.state.data) {
            return;
        }
        const periode = this.state.data.periode;
        this.kalender = window.flatpickr(el, {
            mode: "range",
            dateFormat: "Y-m-d",
            altInput: true,
            altFormat: "j M Y",
            locale: LOKAL_ID,
            maxDate: "today",
            defaultDate: [periode.mulai, periode.akhir],
            onClose: (dipilih) => {
                if (dipilih.length !== 2) {
                    // Rentang belum lengkap: kembalikan ke periode yang sedang tampil.
                    const p = this.state.data.periode;
                    this.kalender.setDate([p.mulai, p.akhir], false);
                    return;
                }
                const [mulai, akhir] = dipilih.map(iso);
                const p = this.state.data.periode;
                if (mulai !== p.mulai || akhir !== p.akhir) {
                    this.state.preset = null;
                    this.muat(mulai, akhir);
                }
            },
        });
    }

    gambar() {
        if (!this.state.data || !window.echarts || !this.root.el) {
            return;
        }
        const tampil = new Set();
        for (const g of this.state.data.grafik) {
            const el = this.root.el.querySelector('[data-grafik="' + g.id + '"]');
            const lama = this.grafik.get(g.id);
            if (lama && (!el || lama.chart.getDom() !== el)) {
                lama.chart.dispose();
                this.grafik.delete(g.id);
            }
            if (!el) {
                continue;
            }
            tampil.add(g.id);
            const ada = this.grafik.get(g.id);
            if (ada && ada.data === g) {
                continue;
            }
            const chart = ada ? ada.chart : window.echarts.init(el, null, { renderer: "svg" });
            chart.setOption(opsiGrafik(g), true);
            this.grafik.set(g.id, { chart, data: g });
        }
        for (const [id, { chart }] of this.grafik) {
            if (!tampil.has(id)) {
                chart.dispose();
                this.grafik.delete(id);
            }
        }
    }

    /** Semua kartu angka dalam satu deret (urutan bagian dari server dipertahankan). */
    get kartuSemua() {
        return this.state.data.bagian.flatMap((b) => b.kartu);
    }

    get namaMitra() {
        const m = this.state.data.mitra;
        const dipilih = m.opsi.find((o) => o.id === m.terpilih);
        return dipilih ? dipilih.nama : "Semua mitra";
    }

    get teksPeriode() {
        const p = this.state.data.periode;
        return this.tglPanjang(p.mulai) + " → " + this.tglPanjang(p.akhir);
    }

    tglPanjang(teks) {
        const [th, bl, tg] = teks.split("-").map(Number);
        return tg + " " + LOKAL_ID.months.shorthand[bl - 1] + " " + th;
    }

    /** Kepala kolom pertama pada tampilan tabel grafik. */
    judulKategori(g) {
        return { status: "Status", tv_properti: "Properti", pendapatan: "Bulan" }[g.id] || "Tanggal";
    }

    /** Angka dan sisa waktu rata kanan, nama ditebalkan. */
    kelasSel(jenis) {
        return { angka: "text-end", sisa: "text-end text-nowrap", nama: "stayloka-daftar-nama", teks: "text-nowrap", status: "text-nowrap" }[jenis];
    }

    teksSisa(hari) {
        if (hari < 0) {
            return `Lewat ${-hari} hari`;
        }
        return hari ? `${hari} hari lagi` : "Hari ini";
    }

    /** Lebar kolom grafik berselang-seling 7/5 dan 5/7; grafik ganjil terakhir selebar penuh. */
    kelasGrafik(indeks) {
        const jumlah = this.state.data.grafik.length;
        let lebar = [7, 5, 5, 7][indeks % 4];
        if (indeks === jumlah - 1 && indeks % 2 === 0) {
            lebar = 12;
        }
        return "col-12 col-xl-" + lebar;
    }

    tampilTabel(g) {
        return Boolean(this.state.tabel[g.id]);
    }

    gantiTampilan(g, tabel) {
        this.state.tabel[g.id] = tabel;
    }

    nilai(v, satuan) {
        return formatNilai(v, satuan);
    }

    buka(aksi) {
        if (aksi) {
            this.action.doAction(aksi);
        }
    }

    kelasKartu(kartu) {
        return "card h-100 stayloka-kartu stayloka-nada-" + kartu.nada + (kartu.aksi ? " stayloka-bisa-klik" : "") +
            (kartu.sorot ? " stayloka-sorot" : "");
    }
}

registry.category("actions").add("stayloka_dasbor", StaylokaDasbor);

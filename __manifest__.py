{
    'name': 'Stayloka',
    'version': '19.0.1.0.0',
    'summary': 'CMS TV kamar hotel: properti mitra, konten, perangkat TV, dan sambutan tamu',
    'description': """
Stayloka - layanan TV kamar untuk hotel dan penginapan.

Pengelola Stayloka mengaktifkan properti mitra (paket, kuota TV, masa aktif).
Mitra mengelola kamar, konten, kanal, dan TV-nya sendiri; staf front desk mencatat check-in dan check-out.
TV kamar (aplikasi Android/Flutter) mengikuti konten yang dipublikasikan.

Tahap A: paket, properti, peran, cakupan akses per properti, dan pembuatan akun mitra.
Tahap B: riwayat langganan, perpanjangan, masa tenggang, penangguhan otomatis, dan pengingat jatuh tempo.
Tahap C1: branding properti, tipe kamar, kamar, dan owner mengelola akun staf.
Tahap C2: kanal TV, konten info, dan terbit ke TV (snapshot berversi).
Tahap D: perangkat TV, pemasangan lewat kode di layar TV, kuota TV, dan status online.
Tahap E: front desk (status kamar, check-in, check-out), perintah ke TV, dan tanda "Perlu dicek".
Tahap F: API konfigurasi dan media untuk aplikasi TV, muat ulang TV (docs/API_TV.md).
Tahap G: dasbor pengelola dan dasbor owner/staf, dengan grafik dan filter tanggal.
Tahap H: data demo (properti, kamar, akun, kanal, konten, TV, dan tamu).
""",
    'category': 'Services',
    'author': 'Cv Sel Studio',
    'website': 'https://selstudio.id',
    'depends': ['base', 'web', 'mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'security/rules.xml',
        'data/stayloka_data.xml',
        'data/stayloka_upgrade.xml',
        'views/paket_views.xml',
        'views/properti_views.xml',
        'views/langganan_views.xml',
        'views/perpanjang_views.xml',
        'views/uji_coba_views.xml',
        'views/branding_views.xml',
        'views/kamar_views.xml',
        'views/kanal_views.xml',
        'views/konten_views.xml',
        'views/tv_views.xml',
        'views/inap_views.xml',
        'views/pesan_views.xml',
        'views/layanan_views.xml',
        'views/dasbor_views.xml',
        'views/buat_akun_views.xml',
        'views/res_users_views.xml',
        'views/menu.xml',
    ],
    'demo': [
        'demo/stayloka_demo.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'stayloka/static/src/scss/stayloka.scss',
            'stayloka/static/src/dasbor/dasbor.scss',
            'stayloka/static/src/dasbor/dasbor.js',
            'stayloka/static/src/dasbor/dasbor.xml',
            'stayloka/static/src/permintaan/permintaan.js',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}

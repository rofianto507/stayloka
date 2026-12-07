"""Data demo Stayloka (tahap H): 3 paket, 7 properti dengan semua status, kamar, akun, kanal, konten, TV, dan tamu.

Dipanggil dari demo/stayloka_demo.xml (hanya bila database dibuat dengan data demo) dan aman diulang:
setiap bagian dilewati bila datanya sudah ada, jadi database yang sudah berisi data tidak diganda.

Aturan:
- Dijalankan lewat akun admin dan staf (bukan sudo) supaya alur, hak akses, dan kuota sama dengan pemakaian nyata.
- Semua nama, alamat, telepon, dan kanal **fiktif**; email memakai domain `demo.test`.
- Kata sandi akun dibuat acak dan tidak disimpan di mana pun: atur lewat Users -> Change Password.
- Tidak ada berkas gambar foto di modul. Logo kanal berupa lencana inisial yang dibuat saat dimuat.
  Foto konten dan gambar latar branding diunggah sendiri lewat CMS.
"""
import base64
import io
import logging
import secrets
from datetime import timedelta

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

PAKET = [
    ('Villa', 10, 12, 6000000, 'Untuk properti kecil. CMS dan konten TV, template Villa, Powered by Stayloka. Harga contoh.'),
    ('Hotel', 50, 12, 24000000, 'Untuk banyak kamar. Semua fitur Villa, multi-user dan role, pantau status TV. Harga contoh.'),
    ('Premium', 200, 12, 60000000, 'Untuk grup atau mitra khusus. Multi-properti, tanpa Powered by, APK ikon sendiri. Harga contoh.'),
]

# kode, nama, jenis, kota, paket, mulai/berakhir (hari dari sekarang), aksi, branding, tipe kamar, kamar (nomor, lantai, tipe), akun
PROPERTI = [
    dict(kode='HTL-SAMUDRA', name='Samudra Kirana Resort & Villas', jenis='hotel', kota='Badung, Bali',
         alamat='Jl. Pantai Kirana No. 8, Kuta Selatan', kontak_nama='Made Wirawan', telepon='0361-700800',
         paket='Hotel', mulai=-530, berakhir=-166, aksi='perpanjang',
         branding=('#0D2330', '#E8B04B', 'Selamat datang, {nama_tamu}'),
         tipe=['Deluxe Ocean', 'Suite', 'Pool Villa'],
         kamar=[('101', '1', 0), ('102', '1', 0), ('103', '1', 0), ('201', '2', 0), ('202', '2', 1),
                ('203', '2', 1), ('V01', 'Villa', 2), ('V02', 'Villa', 2)],
         akun=[('samudra', 'Made Wirawan', 'group_admin_properti'), ('samudra', 'Ayu Lestari', 'group_staf'),
               ('samudra', 'Komang Putra', 'group_staf')]),
    dict(kode='VLA-UBUD', name='Villa Lembah Ubud', jenis='villa', kota='Gianyar, Bali',
         paket='Villa', mulai=-344, berakhir=20, aksi='aktifkan',
         branding=('#24402E', '#D9A441', 'Om Swastiastu, {nama_tamu}'),
         tipe=['Garden Villa', 'Jungle Villa'],
         kamar=[('Kamboja', '', 0), ('Cempaka', '', 0), ('Jepun', '', 1), ('Teratai', '', 1)],
         akun=[('ubud', 'Nyoman Sari', 'group_admin_properti'), ('ubud', 'Wayan Adi', 'group_staf')]),
    dict(kode='GH-MALIOBORO', name='Griya Malioboro Guesthouse', jenis='guesthouse', kota='Yogyakarta',
         paket='Villa', mulai=-359, berakhir=5, aksi='aktifkan',
         branding=('#5B2A1D', '#F2B544', 'Sugeng rawuh, {nama_tamu}'),
         tipe=['Standard', 'Family'],
         kamar=[('1', '1', 0), ('2', '1', 0), ('3', '1', 0), ('4', '2', 1), ('5', '2', 1)],
         akun=[('malioboro', 'Sri Rahayu', 'group_admin_properti')]),
    dict(kode='HTL-BRAGA', name='Hotel Braga Heritage', jenis='hotel', kota='Bandung',
         paket='Hotel', mulai=-367, berakhir=-3, aksi='aktifkan',
         branding=None, tipe=['Superior', 'Deluxe'],
         kamar=[('301', '3', 0), ('302', '3', 0), ('303', '3', 1)],
         akun=[('braga', 'Asep Hidayat', 'group_admin_properti')]),
    dict(kode='APT-SUDIRMAN', name='Sudirman Suites', jenis='apartemen', kota='Jakarta Selatan',
         paket='Hotel', mulai=-384, berakhir=-20, aksi='aktifkan',
         branding=None, tipe=['Studio'], kamar=[('12A', '12', 0), ('12B', '12', 0)],
         akun=[('sudirman', 'Rina Kusuma', 'group_admin_properti')]),
    dict(kode='HTL-TOBA', name='Hotel Danau Toba', jenis='hotel', kota='Samosir',
         paket='Hotel', mulai=7, berakhir=None, aksi=None,
         survei=dict(survei_jumlah_tv=24, survei_tv='Android TV 43" (Coocaa, Xiaomi)',
                     survei_jaringan='Wi-Fi mesh tiap lantai, 100 Mbps', survei_siaran='Antena digital + IPTV lokal'),
         branding=None, tipe=[], kamar=[], akun=[]),
    dict(kode='VLA-SENGGIGI', name='Villa Senggigi Indah', jenis='villa', kota='Lombok Barat',
         paket='Villa', mulai=-200, berakhir=165, aksi='berhenti',
         branding=None, tipe=['Villa'], kamar=[('A1', '', 0)],
         akun=[('senggigi', 'Lalu Fikri', 'group_admin_properti')]),
]

KANAL_UMUM = [
    (1, 'Info Hotel', 'aplikasi', 'id.stayloka.info', 'IH', '#17224D'),
    (2, 'Nusantara Berita', 'iptv', 'udp://239.10.0.2:5000', 'NB', '#B93A1F'),
    (3, 'Layar Keluarga', 'iptv', 'udp://239.10.0.3:5000', 'LK', '#2E7D5B'),
    (4, 'Sinema Kita', 'iptv', 'https://stream.contoh.test/sinema/index.m3u8', 'SK', '#6A3FA0'),
    (5, 'Olahraga Satu', 'tuner', 'LCN 27', 'O1', '#E0662F'),
    (6, 'Anak Ceria', 'tuner', 'LCN 31', 'AC', '#F2B544'),
    (7, 'YouTube', 'aplikasi', 'com.google.android.youtube.tv', 'YT', '#4A5272'),
    (8, 'HDMI Konsol', 'hdmi', '2', 'H2', '#1F2A36'),
]

KONTEN = {
    'HTL-SAMUDRA': {
        'Fasilitas': [('Infinity Pool', 'Kolam renang tepi pantai, buka 07.00-21.00. Handuk tersedia di pos penjaga.'),
                      ('Spa Kirana', 'Pijat tradisional Bali dan lulur. Pesan lewat telepon ekstensi 7.'),
                      ('Pusat Kebugaran', 'Lantai 1 dekat lobi, buka 24 jam dengan kartu kamar.')],
        'Restoran': [('Sarapan di Segara', 'Prasmanan pukul 06.30-10.30 di restoran tepi pantai.'),
                     ('Makan Malam Seafood', 'Ikan bakar dan hidangan laut segar, 18.00-22.00.')],
        'Promo': [('Diskon Spa 20%', 'Khusus tamu menginap, berlaku Senin-Kamis.')],
        'Wisata Sekitar': [('Pantai Kuta', '15 menit berkendara. Minta antar shuttle di lobi.'),
                           ('Uluwatu', 'Pura di tebing dan tari Kecak saat matahari terbenam.')],
    },
    'VLA-UBUD': {
        'Fasilitas': [('Kolam Pribadi', 'Setiap villa memiliki kolam pribadi. Mohon tidak berenang setelah 22.00.'),
                      ('Kelas Yoga Pagi', 'Pukul 07.00 di pendopo, gratis untuk tamu.')],
        'Restoran': [('Sarapan Melayang', 'Sarapan disajikan di kolam villa. Pesan sehari sebelumnya.')],
        'Wisata Sekitar': [('Sawah Tegallalang', '20 menit dari villa, paling indah pagi hari.'),
                           ('Monkey Forest', 'Simpan barang bawaan dengan rapat, monyet suka mengambil barang.')],
    },
    'GH-MALIOBORO': {
        'Fasilitas': [('Sepeda Gratis', 'Pinjam sepeda di resepsionis, kembalikan sebelum 21.00.')],
        'Wisata Sekitar': [('Jalan Malioboro', '5 menit jalan kaki. Ramai mulai sore hari.'),
                           ('Keraton Yogyakarta', 'Buka 08.00-14.00, tutup hari Jumat.')],
    },
    'HTL-BRAGA': {
        'Restoran': [('Kopi Braga', 'Kopi Jawa Barat dan roti bakar, buka 07.00-22.00.')],
        'Wisata Sekitar': [('Gedung Merdeka', 'Museum Konferensi Asia Afrika, 10 menit jalan kaki.')],
    },
}
TERBITKAN = ('HTL-SAMUDRA', 'VLA-UBUD', 'HTL-BRAGA')

TV_RENCANA = {'HTL-SAMUDRA': 6, 'VLA-UBUD': 3, 'HTL-BRAGA': 2}
TV_MODEL = ['Android TV 43" (demo)', 'Google TV 50" (demo)']
TV_TERAKHIR_JAM = [0.2, 1, 3, 26, 0.5, 2]  # TV demo tidak mengirim sinyal, jadi semuanya Offline


def lencana(teks, latar):
    """Logo kanal demo: lingkaran berwarna dengan inisial putih (dibuat saat dimuat, bukan berkas di repo)."""
    from PIL import Image, ImageDraw, ImageFont
    ukuran = 512
    gambar = Image.new('RGBA', (ukuran, ukuran), (0, 0, 0, 0))
    pena = ImageDraw.Draw(gambar)
    pena.ellipse((8, 8, ukuran - 8, ukuran - 8), fill=latar)
    try:
        huruf = ImageFont.load_default(size=200 if len(teks) <= 2 else 150)
    except TypeError:  # Pillow lama tanpa parameter size
        huruf = ImageFont.load_default()
    kiri, atas, kanan, bawah = pena.textbbox((0, 0), teks, font=huruf)
    pena.text(((ukuran - (kanan - kiri)) / 2 - kiri, (ukuran - (bawah - atas)) / 2 - atas), teks,
              fill='#FFFFFF', font=huruf)
    buf = io.BytesIO()
    gambar.resize((256, 256), Image.LANCZOS).save(buf, 'PNG')
    return base64.b64encode(buf.getvalue())


class Demo(models.AbstractModel):
    _name = 'stayloka.demo'
    _description = 'Pemuat data demo Stayloka'

    @api.model
    def muat(self):
        """Muat semua data demo. Aman diulang."""
        admin = self.env.ref('base.user_admin')
        E = self.env(user=admin, su=False, context=dict(self.env.context, tz='Asia/Jakarta'))  # wizard menolak sudo
        paket = self._muat_paket(E)
        self._muat_properti(E, paket)
        self._muat_kanal_konten(E)
        self._muat_tv(E)
        self._muat_tamu(E)
        _logger.info('Data demo Stayloka dimuat.')

    # ── Paket dan properti ────────────────────────────────────────────────
    @api.model
    def _muat_paket(self, E):
        hasil = {}
        for urut, (nama, kuota, durasi, harga, ket) in enumerate(PAKET, 1):
            p = E['stayloka.paket'].with_context(active_test=False).search([('name', '=', nama)], limit=1)
            hasil[nama] = p or E['stayloka.paket'].create({
                'name': nama, 'sequence': urut * 10, 'kuota_tv': kuota, 'durasi_bulan': durasi,
                'harga': harga, 'keterangan': ket})
        return hasil

    @api.model
    def _muat_properti(self, E, paket):
        Properti = E['stayloka.properti']
        hari_ini = fields.Date.context_today(Properti)
        for d in PROPERTI:
            if Properti.with_context(active_test=False).search([('kode', '=', d['kode'])]):
                continue
            pkt = paket[d['paket']]
            vals = {k: d[k] for k in ('kode', 'name', 'jenis', 'kota')}
            vals.update({k: d[k] for k in ('alamat', 'kontak_nama', 'telepon') if k in d})
            vals.update(d.get('survei', {}))
            vals.update({'paket_id': pkt.id, 'kuota_tv': pkt.kuota_tv,
                         'tanggal_mulai': hari_ini + timedelta(days=d['mulai'])})
            if d['berakhir'] is not None:
                vals['tanggal_berakhir'] = hari_ini + timedelta(days=d['berakhir'])
            prop = Properti.create(vals)

            if d['aksi'] in ('aktifkan', 'perpanjang', 'berhenti'):
                prop.action_aktifkan()
            if d['aksi'] == 'perpanjang':
                prop.langganan_ids.action_lunas()
                E['stayloka.perpanjang'].with_context(default_properti_id=prop.id).create(
                    {'catatan': 'Perpanjangan tahun kedua (data demo).'}).action_perpanjang()
            if d['aksi'] == 'berhenti':
                prop.action_berhentikan()

            if d['branding']:
                utama, aksen, salam = d['branding']
                prop.branding_ids.write({
                    'warna_utama': utama, 'warna_aksen': aksen, 'salam_sambutan': salam,
                    'wifi_nama': '%s-Guest' % d['kode'].split('-')[1].title(),
                    'wifi_sandi': 'tamu%s' % secrets.token_hex(3)})

            tipe = [E['stayloka.kamar.tipe'].create({'name': n, 'sequence': i * 10, 'properti_id': prop.id})
                    for i, n in enumerate(d['tipe'], 1)]
            if d['kamar']:
                E['stayloka.kamar'].create([{
                    'properti_id': prop.id, 'nomor': no, 'lantai': lantai,
                    'tipe_id': tipe[t].id if tipe else False} for no, lantai, t in d['kamar']])
            self._muat_akun(E, prop, d['akun'])
        # Pengingat H-30 / H-7 dan penyesuaian status, seperti cron malam
        Properti._cron_siklus_langganan()

    @api.model
    def _muat_akun(self, E, prop, akun):
        for kunci, nama, peran in akun:
            login = 'stayloka.%s.%s@demo.test' % (
                'owner' if peran == 'group_admin_properti' else nama.split()[0].lower(), kunci)
            if E['res.users'].with_context(active_test=False).search_count([('login', '=', login)]):
                continue
            sandi = secrets.token_urlsafe(24)  # acak, tidak disimpan
            if prop.status == 'berhenti':
                # Wizard menolak properti berhenti, jadi akun dibuat langsung
                self.env['res.users'].with_context(no_reset_password=True).create({
                    'name': nama, 'login': login, 'email': login, 'password': sandi,
                    'stayloka_properti_id': prop.id,
                    'group_ids': [(6, 0, [self.env.ref('base.group_user').id,
                                          self.env.ref('stayloka.%s' % peran).id])]})
            else:
                E['stayloka.buat.akun'].create({
                    'properti_id': prop.id, 'peran': peran, 'nama': nama, 'login': login,
                    'kata_sandi': sandi}).action_buat()

    # ── Kanal, konten, terbit ─────────────────────────────────────────────
    @api.model
    def _muat_kanal_konten(self, E):
        Properti = E['stayloka.properti']
        for kode, per_kategori in KONTEN.items():
            p = Properti.search([('kode', '=', kode)])
            if not p or E['stayloka.kanal'].search_count([('properti_id', '=', p.id)]):
                continue
            E['stayloka.kanal'].create([{
                'properti_id': p.id, 'nomor': n, 'name': nama, 'sumber': s, 'nilai': v,
                'logo': lencana(ini, warna)} for n, nama, s, v, ini, warna in KANAL_UMUM])
            for urut, (nama_kat, isi) in enumerate(per_kategori.items(), 1):
                kat = E['stayloka.konten.kategori'].create(
                    {'properti_id': p.id, 'name': nama_kat, 'sequence': urut * 10})
                E['stayloka.konten'].create([{
                    'properti_id': p.id, 'kategori_id': kat.id, 'judul': j, 'isi': t, 'sequence': i * 10}
                    for i, (j, t) in enumerate(isi, 1)])
            if kode in TERBITKAN:
                p.action_terbitkan()
        # Satu perubahan sesudah terbit di Samudra: tanda "belum terbit" terlihat di properti yang sudah terbit
        samudra = Properti.search([('kode', '=', 'HTL-SAMUDRA')])
        promo = E['stayloka.konten'].search([('properti_id', '=', samudra.id), ('judul', '=', 'Diskon Spa 20%')])
        if promo and promo.isi and 'Jumat' not in promo.isi:
            promo.isi = 'Khusus tamu menginap, berlaku Senin-Jumat.'

    # ── TV terpasang ──────────────────────────────────────────────────────
    @api.model
    def _muat_tv(self, E):
        api_tv = E['stayloka.api'].sudo()
        for kode, jumlah in TV_RENCANA.items():
            p = E['stayloka.properti'].search([('kode', '=', kode)])
            if not p or E['stayloka.tv'].search_count([('properti_id', '=', p.id)]):
                continue
            kamar = E['stayloka.kamar'].search([('properti_id', '=', p.id)])
            for i, k in enumerate(kamar[:min(jumlah, p.kuota_tv, len(kamar))]):
                daftar = api_tv.daftar({
                    'device_id': 'demo-%s-%s' % (kode.lower(), k.nomor), 'model': TV_MODEL[i % 2],
                    'versi_app': '0.1.0'}, '192.0.2.%d' % (10 + i))  # alamat dokumentasi (RFC 5737)
                E['stayloka.pasang.tv'].create({
                    'properti_id': p.id, 'kode': daftar['kode_pasangan'], 'kamar_id': k.id}).action_pasang()
                tv = E['stayloka.tv'].sudo()._dari_token(daftar['token'])
                tv.terakhir_terlihat = fields.Datetime.now() - timedelta(
                    hours=TV_TERAKHIR_JAM[i % len(TV_TERAKHIR_JAM)])

    # ── Tamu (front desk) ─────────────────────────────────────────────────
    @api.model
    def _muat_tamu(self, E):
        """Tamu HTL-SAMUDRA lewat akun staf. Laporan TV disimulasikan di model karena TV demo tidak ada."""
        p = E['stayloka.properti'].search([('kode', '=', 'HTL-SAMUDRA')])
        staf = self.env['res.users'].search([
            ('stayloka_properti_id', '=', p.id),
            ('all_group_ids', 'in', self.env.ref('stayloka.group_staf').id)], limit=1)
        if not p or not staf or self.env['stayloka.inap'].search_count([('properti_id', '=', p.id)]):
            return
        ES = self.env(user=staf, su=False, context=dict(self.env.context, tz='Asia/Jakarta'))
        kamar = ES['stayloka.kamar'].search([('properti_id', '=', p.id)])
        if len(kamar) < 4:
            return
        Inap = ES['stayloka.inap']

        def lapor(inap, jenis, berhasil, pesan=False):
            perintah = inap.sudo().perintah_ids.filtered(
                lambda x: x.jenis == jenis and x.status in ('antre', 'terkirim'))
            perintah.write({'status': 'selesai' if berhasil else 'gagal', 'waktu_kirim': fields.Datetime.now(),
                            'waktu_selesai': fields.Datetime.now(), 'hasil': pesan})
            for x in perintah:
                inap.sudo()._terima_laporan(x, berhasil)

        # Pulang normal: TV melapor data tamu terhapus
        selesai = Inap.create({'kamar_id': kamar[0].id, 'nama_tamu': 'Andreas Wijaya'})
        lapor(selesai, 'sambut', True)
        selesai.action_checkout()
        lapor(selesai, 'hapus_tamu', True)
        # Pulang, tetapi TV gagal menghapus: tampil sebagai "Perlu dicek"
        gagal = Inap.create({'kamar_id': kamar[1].id, 'nama_tamu': 'Maria Lestari'})
        lapor(gagal, 'sambut', True)
        gagal.action_checkout()
        lapor(gagal, 'hapus_tamu', False, 'Aplikasi TV tertutup saat menghapus')
        # Sedang menginap (satu belum disambut TV)
        for k, nama in zip([kamar[i] for i in (0, 2, 3, 6) if i < len(kamar)],
                           ['Rina Kartika', 'Kevin Tanaka', 'Siti Nurhaliza', 'Dimas Prasetyo']):
            tamu = Inap.create({'kamar_id': k.id, 'nama_tamu': nama})
            if nama != 'Dimas Prasetyo':
                lapor(tamu, 'sambut', True)

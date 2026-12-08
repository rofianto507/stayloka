"""Tahap C2: kanal TV, kategori + konten, dan terbit ke TV (snapshot berversi)."""
import base64
from datetime import date, timedelta

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

PNG = b'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='
MP4 = base64.b64encode(b'\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomavc1')
SVG = base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg"/>')


@tagged('post_install', '-at_install', 'stayloka')
class TestCmsC2(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        paket = cls.env['stayloka.paket'].create({'name': 'Paket C2', 'kuota_tv': 10, 'durasi_bulan': 12})
        hari_ini = date.today()
        Properti = cls.env['stayloka.properti']
        vals = {'paket_id': paket.id, 'kuota_tv': 10, 'tanggal_mulai': hari_ini - timedelta(days=10),
                'tanggal_berakhir': hari_ini + timedelta(days=200)}
        cls.hotel_a = Properti.create(dict(vals, name='Hotel C2 A', kode='C2-A'))
        cls.hotel_b = Properti.create(dict(vals, name='Hotel C2 B', kode='C2-B'))
        (cls.hotel_a | cls.hotel_b).action_aktifkan()
        cls.owner_a = cls._user('uji.c2.owner.a', 'group_admin_properti', cls.hotel_a)
        cls.staf_a = cls._user('uji.c2.staf.a', 'group_staf', cls.hotel_a)
        cls.pengelola = cls._user('uji.c2.pengelola', 'group_pengelola')
        cls.kategori_b = cls.env['stayloka.konten.kategori'].create({'name': 'Promo', 'properti_id': cls.hotel_b.id})

    @classmethod
    def _user(cls, login, peran, properti=None):
        return new_test_user(cls.env, login=login, groups='base.group_user,stayloka.%s' % peran,
                             stayloka_properti_id=properti.id if properti else False)

    def test_status_tayang_dan_tampilan_konten(self):
        kategori = self.env['stayloka.konten.kategori'].with_user(self.owner_a).create({'name': 'Status'})
        hari_ini = date.today()
        konten = self.env['stayloka.konten'].with_user(self.owner_a).create([
            {'kategori_id': kategori.id, 'judul': 'Selalu'},
            {'kategori_id': kategori.id, 'judul': 'Nanti', 'tayang_mulai': hari_ini + timedelta(days=3)},
            {'kategori_id': kategori.id, 'judul': 'Lewat', 'tayang_selesai': hari_ini - timedelta(days=3)},
        ])
        self.assertEqual(konten.mapped('status_tayang'), ['tayang', 'terjadwal', 'berakhir'])
        kanban = self.env.ref('stayloka.view_stayloka_konten_kanban').id
        for user, ada_properti in ((self.pengelola, True), (self.owner_a, False)):
            arch = self.env['stayloka.konten'].with_user(user).get_views([(kanban, 'kanban')])['views']['kanban']['arch']
            self.assertEqual('name="properti_id"' in arch, ada_properti, user.login)

    def test_tampilan_kanal(self):
        aksi = self.env.ref('stayloka.action_stayloka_kanal')
        self.assertEqual(aksi.view_mode, 'kanban,list,form')
        kanban = self.env.ref('stayloka.view_stayloka_kanal_kanban').id
        for user, ada_properti in ((self.pengelola, True), (self.owner_a, False)):
            arch = self.env['stayloka.kanal'].with_user(user).get_views([(kanban, 'kanban')])['views']['kanban']['arch']
            self.assertEqual('name="properti_id"' in arch, ada_properti, user.login)

    def _isi_hotel_a(self):
        Kanal = self.env['stayloka.kanal'].with_user(self.owner_a)
        kanal = Kanal.create([
            {'nomor': 2, 'name': 'TV Lokal', 'sumber': 'tuner', 'nilai': 'LCN 21'},
            {'nomor': 1, 'name': 'Berita 24', 'sumber': 'iptv', 'nilai': ' udp://239.1.1.1:5000 ', 'logo': PNG},
        ])
        kategori = self.env['stayloka.konten.kategori'].with_user(self.owner_a).create({'name': 'Fasilitas'})
        konten = self.env['stayloka.konten'].with_user(self.owner_a).create({
            'kategori_id': kategori.id, 'judul': 'Kolam Renang', 'isi': 'Buka 07.00-21.00', 'gambar': PNG})
        self.env['stayloka.kamar'].with_user(self.owner_a).create({'nomor': '101'})
        return kanal, kategori, konten

    # ── Kanal ──────────────────────────────────────────────────────────────
    def test_validasi_sumber_kanal(self):
        Kanal = self.env['stayloka.kanal'].with_user(self.owner_a)
        benar = [('iptv', 'https://contoh.id/kanal.m3u8'), ('iptv', 'rtp://239.0.0.1:1234'), ('tuner', '474 MHz'),
                 ('hdmi', '2'), ('aplikasi', 'com.google.android.youtube.tv')]
        for i, (sumber, nilai) in enumerate(benar, 1):
            Kanal.create({'nomor': i, 'name': 'Benar %d' % i, 'sumber': sumber, 'nilai': nilai})
        salah = [('iptv', 'contoh.id/kanal'), ('iptv', 'javascript:alert(1)'), ('hdmi', '5'),
                 ('aplikasi', 'youtube'), ('hdmi', False)]
        for i, (sumber, nilai) in enumerate(salah, 50):
            with self.assertRaises(ValidationError, msg='%s %s' % (sumber, nilai)):
                Kanal.create({'nomor': i, 'name': 'Salah %d' % i, 'sumber': sumber, 'nilai': nilai})
        with self.assertRaisesRegex(UserError, 'PNG, JPEG, atau WebP'):
            Kanal.create({'nomor': 99, 'name': 'Logo SVG', 'sumber': 'hdmi', 'nilai': '1', 'logo': SVG})

    def test_tuner_tanpa_alamat_dan_nomor_otomatis(self):
        Kanal = self.env['stayloka.kanal'].with_user(self.owner_a)
        tuner = Kanal.create({'name': 'TV Antena', 'sumber': 'tuner'})
        self.assertEqual((tuner.nomor, tuner.nilai), (1, False))
        Kanal.create({'nomor': 7, 'name': 'Diarsipkan', 'sumber': 'tuner', 'active': False})
        dua = Kanal.create([{'name': 'HDMI %d' % i, 'sumber': 'hdmi', 'nilai': '1'} for i in (1, 2)])
        self.assertEqual(dua.mapped('nomor'), [8, 9])
        # Properti lain punya urutan sendiri
        lain = self.env['stayloka.kanal'].create({'properti_id': self.hotel_b.id, 'name': 'B', 'sumber': 'tuner'})
        self.assertEqual(lain.nomor, 1)
        # Mengubah kanal tidak menggeser nomornya
        tuner.name = 'TV Kabel'
        self.assertEqual(tuner.nomor, 1)

    def test_akses_kanal_dan_konten(self):
        self._isi_hotel_a()
        for model in ('stayloka.kanal', 'stayloka.konten', 'stayloka.konten.kategori', 'stayloka.publikasi'):
            with self.assertRaises(AccessError, msg=model):
                self.env[model].with_user(self.staf_a).search([])
        with self.assertRaises(AccessError):
            self.env['stayloka.kanal'].with_user(self.owner_a).create(
                {'nomor': 9, 'name': 'Titip', 'sumber': 'hdmi', 'nilai': '1', 'properti_id': self.hotel_b.id})
        kategori_a = self.env['stayloka.konten.kategori'].with_user(self.owner_a).search([])
        self.assertEqual(kategori_a.properti_id, self.hotel_a)

    def test_validasi_konten(self):
        Konten = self.env['stayloka.konten'].with_user(self.owner_a)
        kategori = self.env['stayloka.konten.kategori'].with_user(self.owner_a).create({'name': 'Restoran'})
        with self.assertRaises(ValidationError):
            Konten.create({'kategori_id': self.kategori_b.id, 'judul': 'Salah kategori'})
        with self.assertRaises(ValidationError):
            Konten.create({'kategori_id': kategori.id, 'judul': 'Tanggal terbalik',
                           'tayang_mulai': date(2026, 6, 2), 'tayang_selesai': date(2026, 6, 1)})
        with self.assertRaisesRegex(UserError, 'PNG, JPEG, atau WebP'):
            Konten.create({'kategori_id': kategori.id, 'judul': 'SVG', 'gambar': SVG})

    # ── Terbit ─────────────────────────────────────────────────────────────
    def test_terbit_berversi(self):
        kanal, kategori, konten = self._isi_hotel_a()
        properti = self.hotel_a.with_user(self.owner_a)
        self.assertTrue(properti.perlu_terbit)
        properti.action_terbitkan()
        pub = self.env['stayloka.publikasi'].with_user(self.owner_a).search([])
        self.assertEqual(pub.versi, 1)
        data = pub.data
        self.assertEqual([k['nomor'] for k in data['kanal']], [1, 2], 'urut nomor')
        self.assertEqual(data['kanal'][0]['nilai'], 'udp://239.1.1.1:5000', 'nilai dirapikan')
        self.assertTrue(data['kanal'][0]['logo']['sha1'])
        self.assertIsNone(data['kanal'][1]['logo'])
        self.assertEqual(data['konten'][0]['judul'], 'Kolam Renang')
        self.assertEqual(data['kamar'][0]['nomor'], '101')
        self.assertEqual(data['branding']['warna_utama'], '#17224D')
        self.assertEqual(data['properti']['kode'], 'C2-A')
        self.hotel_a.invalidate_recordset(['perlu_terbit', 'versi_terbit'])
        self.assertFalse(properti.perlu_terbit)
        self.assertEqual(properti.versi_terbit, 1)

        with self.assertRaisesRegex(UserError, 'Tidak ada perubahan'):
            properti.action_terbitkan()

        # Data yang diarsipkan tidak ikut; perubahan membuat versi baru
        kanal[1].active = False
        self.hotel_a.invalidate_recordset(['perlu_terbit'])
        self.assertTrue(properti.perlu_terbit)
        properti.action_terbitkan()
        terbaru = self.hotel_a._publikasi_terakhir()
        self.assertEqual(terbaru.versi, 2)
        self.assertEqual(len(self.hotel_a.sudo().publikasi_ids), 2)
        self.assertEqual([k['nama'] for k in terbaru.data['kanal']], ['TV Lokal'])
        # Data properti lain tidak ikut
        self.env['stayloka.kanal'].create({'nomor': 1, 'name': 'Milik B', 'sumber': 'hdmi', 'nilai': '1',
                                           'properti_id': self.hotel_b.id})
        self.assertNotIn('Milik B', str(self.hotel_a._snapshot()))

    def test_terbit_dari_branding(self):
        self._isi_hotel_a()
        branding = self.hotel_a.branding_ids.with_user(self.owner_a)
        self.assertEqual(branding.status_properti, 'aktif')
        self.assertTrue(branding.perlu_terbit)
        branding.action_terbitkan()
        self.assertEqual(self.hotel_a._publikasi_terakhir().versi, 1)
        self.env.invalidate_all()
        self.assertFalse(branding.perlu_terbit)
        # PIN berlaku tanpa terbit; tampilan perlu terbit
        branding.pin_tv = '4321'
        self.env.invalidate_all()
        self.assertFalse(branding.perlu_terbit)
        branding.salam_sambutan = 'Halo, {nama_tamu}'
        self.env.invalidate_all()
        self.assertTrue(branding.perlu_terbit)
        with self.assertRaises(AccessError):
            self.hotel_a.branding_ids.with_user(self.staf_a).action_terbitkan()
        with self.assertRaises(AccessError):
            self.hotel_b.branding_ids.with_user(self.owner_a).action_terbitkan()

    def test_slide_latar(self):
        self._isi_hotel_a()
        branding = self.hotel_a.branding_ids.with_user(self.owner_a)
        with self.assertRaisesRegex(ValidationError, 'gambar latar pertama'), self.cr.savepoint():
            branding.write({'slide_ids': [(0, 0, {'gambar': PNG})]})
        self.env.invalidate_all()
        branding.gambar_latar = PNG
        self.assertNotIn('latar_slide', self.hotel_a._snapshot()['branding'], 'satu gambar bukan slide')
        branding.write({'slide_ids': [(0, 0, {'urutan': 2, 'gambar': PNG}), (0, 0, {'urutan': 1, 'gambar': PNG})]})
        self.assertEqual(branding.slide_ids.properti_id, self.hotel_a)
        urut = branding.slide_ids.sorted('urutan')
        rujukan = [m['rujukan'] for m in self.hotel_a._snapshot()['branding']['latar_slide']]
        self.assertEqual(rujukan, ['stayloka.branding/%d/gambar_latar' % branding.id]
                         + ['stayloka.branding.gambar/%d/gambar' % g.id for g in urut])
        # Terbit menyalin semua gambarnya
        branding.action_terbitkan()
        publikasi = self.hotel_a._publikasi_terakhir()
        self.assertEqual(len(publikasi.data['branding']['latar_slide']), 3)
        # Latar video tidak memakai slide
        branding.sudo().write({'jenis_latar': 'video', 'video_latar': MP4})
        self.assertNotIn('latar_slide', self.hotel_a._snapshot()['branding'])
        branding.sudo().write({'jenis_latar': 'gambar'})
        with self.assertRaisesRegex(UserError, 'PNG, JPEG, atau WebP'):
            branding.write({'slide_ids': [(0, 0, {'gambar': SVG})]})
        with self.assertRaisesRegex(ValidationError, 'paling banyak 5'), self.cr.savepoint():
            branding.write({'slide_ids': [(0, 0, {'gambar': PNG}) for _ in range(3)]})
        self.env.invalidate_all()
        branding.slide_ids.unlink()
        self.assertNotIn('latar_slide', self.hotel_a._snapshot()['branding'])

    def test_slide_latar_properti_lain(self):
        Gambar = self.env['stayloka.branding.gambar']
        branding_b = self.hotel_b.branding_ids
        branding_b.gambar_latar = PNG
        with self.assertRaises(AccessError), self.cr.savepoint():
            Gambar.with_user(self.owner_a).create({'branding_id': branding_b.id, 'gambar': PNG})
        self.env.invalidate_all()
        milik_b = Gambar.with_user(self.pengelola).create({'branding_id': branding_b.id, 'gambar': PNG})
        self.assertEqual((milik_b.properti_id, branding_b.properti_id), (self.hotel_b, self.hotel_b))
        self.assertFalse(Gambar.with_user(self.owner_a).search([('id', '=', milik_b.id)]))
        with self.assertRaises(AccessError):
            Gambar.with_user(self.staf_a).search([])

    def test_tautan_qr(self):
        _, _, konten = self._isi_hotel_a()
        self.assertNotIn('tautan', self.hotel_a._snapshot()['konten'][0], 'tanpa tautan tidak ada kuncinya')
        konten.tautan = '  https://wa.me/6281234567890  '
        self.assertEqual(self.hotel_a._snapshot()['konten'][0]['tautan'], 'https://wa.me/6281234567890')
        for salah in ('wa.me/62812', 'javascript:alert(1)', 'https://contoh.id/a b', 'https://x.id/' + 'a' * 300):
            with self.assertRaisesRegex(ValidationError, 'tautan QR', msg=salah), self.cr.savepoint():
                konten.tautan = salah
            self.env.invalidate_all()

    def test_teks_berjalan(self):
        self._isi_hotel_a()
        self.assertNotIn('teks_berjalan', self.hotel_a._snapshot()['branding'])
        branding = self.hotel_a.branding_ids.with_user(self.owner_a)
        branding.teks_berjalan = '  Sarapan pukul 06.00 - 10.00 '
        self.assertEqual(self.hotel_a._snapshot()['branding']['teks_berjalan'], 'Sarapan pukul 06.00 - 10.00')
        with self.assertRaisesRegex(ValidationError, '300 karakter'):
            branding.teks_berjalan = 'a' * 301

    def test_alamat_di_tv(self):
        self._isi_hotel_a()
        self.assertNotIn('alamat', self.hotel_a._snapshot()['branding'], 'tanpa alamat tidak ada kuncinya')
        hotel = self.env['stayloka.properti'].create(
            {'name': 'Hotel Alamat', 'kode': 'C2-AL', 'alamat': 'Jl. Danau No. 1\nTuktuk', 'kota': 'Samosir'})
        branding = hotel.branding_ids
        self.assertEqual(branding.alamat_tv, 'Jl. Danau No. 1, Tuktuk, Samosir')
        self.assertEqual(hotel._snapshot()['branding']['alamat'], branding.alamat_tv)
        # Isian owner tidak ditimpa perubahan alamat properti
        branding_a = self.hotel_a.branding_ids.with_user(self.owner_a)
        branding_a.alamat_tv = 'Jl. Pantai 8, Bali'
        self.hotel_a.alamat = 'Alamat lain'
        self.assertEqual(branding_a.alamat_tv, 'Jl. Pantai 8, Bali')
        self.assertEqual(self.hotel_a._snapshot()['branding']['alamat'], 'Jl. Pantai 8, Bali')

    def test_batas_terbit(self):
        self._isi_hotel_a()
        with self.assertRaises(AccessError):
            self.hotel_a.with_user(self.staf_a).action_terbitkan()
        with self.assertRaises(AccessError):
            self.hotel_b.with_user(self.owner_a).action_terbitkan()
        with self.assertRaises(AccessError):
            self.env['stayloka.publikasi'].with_user(self.owner_a).create({'properti_id': self.hotel_a.id, 'versi': 9})
        self.hotel_a.with_user(self.pengelola).action_terbitkan()
        pub = self.env['stayloka.publikasi'].with_user(self.owner_a).search([])
        with self.assertRaises(AccessError):
            pub.versi = 5
        with self.assertRaises(AccessError):
            pub.unlink()

    def test_terbit_mengikuti_status(self):
        self._isi_hotel_a()
        properti = self.hotel_a.with_user(self.owner_a)
        # Masa tenggang tetap boleh terbit (keputusan pemilik)
        self.hotel_a.write({'tanggal_mulai': date.today() - timedelta(days=100),
                            'tanggal_berakhir': date.today() - timedelta(days=2)})
        self.hotel_a._sesuaikan_status()
        self.assertEqual(self.hotel_a.status, 'tenggang')
        properti.action_terbitkan()
        # Ditangguhkan dan berhenti tidak boleh
        self.hotel_a.write({'tanggal_berakhir': date.today() - timedelta(days=30)})
        self.hotel_a._sesuaikan_status()
        self.assertEqual(self.hotel_a.status, 'ditangguhkan')
        self.env['stayloka.kamar'].with_user(self.owner_a).create({'nomor': '102'})
        with self.assertRaisesRegex(UserError, 'ditangguhkan'):
            properti.action_terbitkan()
        self.hotel_a.action_berhentikan()
        with self.assertRaisesRegex(UserError, 'berhenti'):
            properti.action_terbitkan()

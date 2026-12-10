"""Kanal aplikasi: tanda "menyimpan akun tamu" masuk snapshot hanya bila dimatikan."""
from datetime import timedelta

from odoo import fields
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'stayloka')
class TestKanalAkun(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        paket = cls.env['stayloka.paket'].create({'name': 'Paket Akun Uji', 'kuota_tv': 5, 'durasi_bulan': 12})
        hari_ini = fields.Date.context_today(cls.env['stayloka.properti'])
        cls.properti = cls.env['stayloka.properti'].create({
            'name': 'Hotel Akun', 'kode': 'AKUN-1', 'paket_id': paket.id, 'kuota_tv': 5,
            'tanggal_mulai': hari_ini, 'tanggal_berakhir': hari_ini + timedelta(days=200)})
        cls.properti.action_aktifkan()
        Kanal = cls.env['stayloka.kanal']
        cls.youtube = Kanal.create({'properti_id': cls.properti.id, 'name': 'YouTube', 'sumber': 'aplikasi',
                                    'nilai': 'com.google.android.youtube.tv'})
        cls.info = Kanal.create({'properti_id': cls.properti.id, 'name': 'Info Hotel', 'sumber': 'aplikasi',
                                 'nilai': 'id.contoh.info'})
        cls.pengelola = new_test_user(cls.env, login='uji.akun.pengelola',
                                      groups='base.group_user,stayloka.group_pengelola')
        cls.hdmi = Kanal.create({'properti_id': cls.properti.id, 'name': 'HDMI 1', 'sumber': 'hdmi', 'nilai': '1'})

    def _kanal(self, nama):
        return next(k for k in self.properti._snapshot()['kanal'] if k['nama'] == nama)

    def test_bawaan_menyimpan_akun_dan_snapshot_tidak_berubah(self):
        self.assertTrue(self.youtube.simpan_akun)
        # Tanpa kunci baru: snapshot yang sudah terbit sebelum fitur ini tidak dianggap berubah
        self.assertNotIn('simpan_akun', self._kanal('YouTube'))

    def test_dimatikan_masuk_snapshot(self):
        self.info.simpan_akun = False
        self.assertIs(self._kanal('Info Hotel')['simpan_akun'], False)
        self.assertNotIn('simpan_akun', self._kanal('YouTube'), 'kanal lain tidak ikut')

    def test_hanya_untuk_aplikasi(self):
        self.hdmi.simpan_akun = False
        self.assertNotIn('simpan_akun', self._kanal('HDMI 1'))

    def test_perubahan_tanda_membuat_perlu_terbit(self):
        self.properti.with_user(self.pengelola).action_terbitkan()
        self.properti.invalidate_recordset()
        self.assertFalse(self.properti.perlu_terbit)
        self.info.simpan_akun = False
        self.properti.invalidate_recordset()
        self.assertTrue(self.properti.perlu_terbit)

    def test_pilih_aplikasi_mengisi_nama_paket(self):
        with Form(self.env['stayloka.kanal'].with_context(default_properti_id=self.properti.id)) as f:
            f.sumber = 'aplikasi'
            f.aplikasi = 'netflix'
            self.assertEqual(f.nilai, 'com.netflix.ninja')
            self.assertEqual(f.name, 'Netflix')  # nama terisi bila masih kosong
        kanal = f.record
        self.assertEqual((kanal.nilai, kanal.aplikasi), ('com.netflix.ninja', 'netflix'))
        self.assertEqual(self._kanal('Netflix')['nilai'], 'com.netflix.ninja')

    def test_aplikasi_lainnya_dan_kanal_lama(self):
        self.assertEqual(self.youtube.aplikasi, 'youtube')
        self.assertEqual(self.info.aplikasi, 'lainnya')  # nama paket di luar daftar
        baru = self.env['stayloka.kanal'].create({
            'properti_id': self.properti.id, 'name': 'Spotify', 'sumber': 'aplikasi', 'aplikasi': 'spotify'})
        self.assertEqual(baru.nilai, 'com.spotify.tv.android')

    def test_ganti_sumber_membuang_isian_yang_tidak_cocok(self):
        with Form(self.env['stayloka.kanal'].with_context(default_properti_id=self.properti.id)) as f:
            f.name = 'Uji'
            f.sumber = 'iptv'
            f.nilai = 'https://contoh.id/a.m3u8'
            f.sumber = 'aplikasi'
            self.assertFalse(f.nilai)
            self.assertFalse(f.aplikasi)  # harus memilih aplikasi


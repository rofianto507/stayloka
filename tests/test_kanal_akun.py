"""Kanal aplikasi: tanda "menyimpan akun tamu" masuk snapshot hanya bila dimatikan."""
from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, new_test_user, tagged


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

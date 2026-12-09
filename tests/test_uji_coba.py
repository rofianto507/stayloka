"""Uji coba gratis: wizard Buat Uji Coba, tanpa tagihan, pengingat khusus, dan perpanjangan ke paket berbayar."""
from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

TZ = 'Asia/Jakarta'


@tagged('post_install', '-at_install', 'stayloka')
class TestUjiCoba(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('stayloka.hari_tenggang', '7')
        cls.Properti = cls.env['stayloka.properti'].with_context(tz=TZ)
        cls.hari_ini = fields.Date.context_today(cls.Properti)
        cls.paket_uji = cls.env.ref('stayloka.paket_uji_coba')
        cls.paket_berbayar = cls.env['stayloka.paket'].create({
            'name': 'Paket Berbayar Uji', 'kuota_tv': 10, 'durasi_bulan': 12, 'harga': 1200000})
        cls.pengelola = new_test_user(cls.env, login='uji.uc.pengelola',
                                      groups='base.group_user,stayloka.group_pengelola')
        cls.tipe_tagih = cls.env.ref('stayloka.mail_act_tagih')

    def _buat(self, nama='Hotel Percobaan', **extra):
        wizard = self.env['stayloka.uji.coba'].with_user(self.pengelola).with_context(tz=TZ).create(
            dict({'nama': nama, 'jenis': 'hotel', 'kota': 'Jember'}, **extra))
        wizard.action_buat()
        return self.env['stayloka.properti'].search([('name', '=', nama)])

    def test_paket_bawaan(self):
        self.assertEqual((self.paket_uji.kuota_tv, self.paket_uji.durasi_hari, self.paket_uji.harga),
                         (3, 14, 0))
        self.assertTrue(self.paket_uji.uji_coba)

    def test_buat_uji_coba(self):
        properti = self._buat()
        self.assertEqual(properti.status, 'aktif')
        self.assertTrue(properti.uji_coba)
        self.assertEqual(properti.paket_id, self.paket_uji)
        self.assertEqual(properti.kuota_tv, 3)
        self.assertTrue(properti.kode.startswith('UJI-'))
        self.assertEqual(properti.tanggal_mulai, self.hari_ini)
        # 14 hari termasuk hari ini
        self.assertEqual(properti.tanggal_berakhir, self.hari_ini + timedelta(days=13))
        self.assertEqual((properti.tanggal_berakhir - properti.tanggal_mulai).days + 1, 14)
        self.assertFalse(properti.langganan_ids, 'uji coba gratis, tanpa tagihan')

    def test_isi_dan_akun_dikosongkan(self):
        properti = self._buat()
        self.assertFalse(properti.sudo().kamar_ids)
        self.assertFalse(properti.sudo().akun_ids)
        self.assertFalse(properti.sudo().tv_ids)

    def test_kode_tiap_uji_coba_berbeda(self):
        satu = self._buat('Hotel Satu')
        dua = self._buat('Hotel Dua')
        self.assertNotEqual(satu.kode, dua.kode)

    def test_hanya_pengelola(self):
        properti = self._buat()
        owner = new_test_user(self.env, login='uji.uc.owner', groups='base.group_user,stayloka.group_admin_properti')
        owner.stayloka_properti_id = properti
        with self.assertRaises(AccessError):
            self.env['stayloka.uji.coba'].with_user(owner).create({'nama': 'Tidak Boleh', 'jenis': 'hotel'})
        # Superuser pun ditolak: hak harus melekat pada akun pengelola, bukan jalan pintas sudo
        wizard = self.env['stayloka.uji.coba'].create({'nama': 'Lewat Sudo', 'jenis': 'hotel'})
        with self.assertRaises(AccessError):
            wizard.action_buat()

    def test_tanpa_paket_uji_coba(self):
        self.paket_uji.uji_coba = False
        wizard = self.env['stayloka.uji.coba'].with_user(self.pengelola).create({'nama': 'Tanpa Paket', 'jenis': 'hotel'})
        with self.assertRaisesRegex(UserError, 'paket uji coba'):
            wizard.action_buat()

    def test_peringatan_email_ganda(self):
        self._buat('Hotel Asal', email='mitra@contoh.id')
        wizard = self.env['stayloka.uji.coba'].with_user(self.pengelola).new(
            {'nama': 'Hotel Ulang', 'jenis': 'hotel', 'email': 'MITRA@contoh.id'})
        self.assertIn('Hotel Asal', wizard.peringatan)
        baru = self.env['stayloka.uji.coba'].with_user(self.pengelola).new(
            {'nama': 'Hotel Baru', 'jenis': 'hotel', 'email': 'lain@contoh.id'})
        self.assertFalse(baru.peringatan)

    def test_paket_uji_coba_wajib_punya_hari(self):
        with mute_logger('odoo.sql_db'), self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env['stayloka.paket'].create({'name': 'Uji Rusak', 'uji_coba': True, 'durasi_hari': 0})

    # ── Siklus ─────────────────────────────────────────────────────────────
    def test_selesai_masuk_tenggang_lalu_ditangguhkan(self):
        properti = self._buat()
        properti.tanggal_berakhir = self.hari_ini - timedelta(days=1)
        self.Properti._cron_siklus_langganan()
        self.assertEqual(properti.status, 'tenggang')
        properti.tanggal_berakhir = self.hari_ini - timedelta(days=8)
        self.Properti._cron_siklus_langganan()
        self.assertEqual(properti.status, 'ditangguhkan')

    def _jumlah_tagih(self, properti):
        return properti.activity_ids.filtered(lambda a: a.activity_type_id == self.tipe_tagih)

    def test_pengingat_hanya_h7_dan_teksnya_tindak_lanjut(self):
        properti = self._buat()
        self.Properti._cron_siklus_langganan()
        self.assertFalse(self._jumlah_tagih(properti), 'H-30 tidak berlaku untuk uji coba 14 hari')
        properti.tanggal_berakhir = self.hari_ini + timedelta(days=7)
        self.Properti._cron_siklus_langganan()
        aktivitas = self._jumlah_tagih(properti)
        self.assertTrue(aktivitas)
        self.assertTrue(all('Tindak lanjut uji coba' in a.summary for a in aktivitas))

    # ── Menjadi pelanggan ──────────────────────────────────────────────────
    def _wizard_perpanjang(self, properti, **nilai):
        return self.env['stayloka.perpanjang'].with_user(self.pengelola).with_context(tz=TZ).create(
            dict({'properti_id': properti.id, 'paket_id': self.paket_berbayar.id}, **nilai))

    def test_perpanjang_ke_paket_berbayar(self):
        properti = self._buat()
        wizard = self._wizard_perpanjang(properti)
        # Uji coba masih berjalan: periode berbayar menyambung sesudahnya
        self.assertEqual(wizard.tanggal_mulai, properti.tanggal_berakhir + timedelta(days=1))
        wizard.action_perpanjang()
        self.assertFalse(properti.uji_coba)
        self.assertEqual(properti.paket_id, self.paket_berbayar)
        self.assertEqual(properti.kuota_tv, 10)
        self.assertEqual(len(properti.langganan_ids), 1)
        self.assertEqual(properti.langganan_ids.nominal, 1200000)

    def test_perpanjang_setelah_uji_coba_habis_mulai_hari_ini(self):
        properti = self._buat()
        properti.tanggal_berakhir = self.hari_ini - timedelta(days=20)
        self.Properti._cron_siklus_langganan()
        self.assertEqual(properti.status, 'ditangguhkan')
        wizard = self._wizard_perpanjang(properti)
        self.assertEqual(wizard.tanggal_mulai, self.hari_ini, 'hari uji coba yang habis tidak dibayar')
        wizard.action_perpanjang()
        self.assertEqual(properti.status, 'aktif')

    def test_perpanjang_tidak_boleh_ke_paket_uji_coba(self):
        properti = self._buat()
        wizard = self._wizard_perpanjang(properti, paket_id=self.paket_uji.id)
        with self.assertRaisesRegex(UserError, 'paket berbayar'):
            wizard.action_perpanjang()

    def test_properti_berbayar_tidak_ditandai_uji_coba(self):
        properti = self.Properti.create({
            'name': 'Hotel Bayar', 'kode': 'UC-BAYAR', 'paket_id': self.paket_berbayar.id, 'kuota_tv': 10,
            'tanggal_mulai': self.hari_ini, 'tanggal_berakhir': self.hari_ini + timedelta(days=364)})
        properti.action_aktifkan()
        self.assertFalse(properti.uji_coba)
        self.assertEqual(len(properti.langganan_ids), 1)

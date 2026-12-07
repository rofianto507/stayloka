"""Tahap B: siklus langganan (periode, perpanjang, batal, cron tenggang/penangguhan, pengingat).

Tanggal selalu relatif terhadap "hari ini" dalam zona waktu yang sama dengan cron.
"""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

TZ = 'Asia/Jakarta'


@tagged('post_install', '-at_install', 'stayloka')
class TestLangganan(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('stayloka.hari_tenggang', '7')
        cls.Properti = cls.env['stayloka.properti'].with_context(tz=TZ)
        cls.hari_ini = fields.Date.context_today(cls.Properti)
        cls.paket = cls.env['stayloka.paket'].create({
            'name': 'Paket Langganan Uji', 'kuota_tv': 10, 'durasi_bulan': 12, 'harga': 1200000})
        cls.pengelola = new_test_user(cls.env, login='uji.lg.pengelola',
                                      groups='base.group_user,stayloka.group_pengelola')
        cls.tipe_tagih = cls.env.ref('stayloka.mail_act_tagih')

    def _aktif(self, kode, berakhir):
        properti = self.Properti.create({
            'name': 'Hotel %s' % kode, 'kode': kode, 'paket_id': self.paket.id, 'kuota_tv': 10,
            'tanggal_mulai': berakhir - timedelta(days=364), 'tanggal_berakhir': berakhir})
        properti.action_aktifkan()
        return properti

    def _cron(self):
        self.Properti._cron_siklus_langganan()

    def _jumlah_tagih(self, properti):
        return len(properti.activity_ids.filtered(lambda a: a.activity_type_id == self.tipe_tagih))

    def _wizard(self, properti, **nilai):
        return self.env['stayloka.perpanjang'].with_user(self.pengelola).with_context(
            tz=TZ, default_properti_id=properti.id).create(nilai)

    # ── Akses ──────────────────────────────────────────────────────────────
    def test_pengguna_tanpa_peran_tidak_melihat_properti(self):
        properti = self._aktif('LG-TANPA', self.hari_ini + timedelta(days=100))
        user = new_test_user(self.env, login='uji.lg.tanpa.peran', groups='base.group_user,stayloka.group_user')
        self.assertFalse(self.env['stayloka.properti'].with_user(user).search([('id', '=', properti.id)]))

    def test_mitra_tidak_bisa_akses_langganan(self):
        properti = self._aktif('LG-OWNER', self.hari_ini + timedelta(days=100))
        owner = new_test_user(self.env, login='uji.lg.owner', stayloka_properti_id=properti.id,
                              groups='base.group_user,stayloka.group_admin_properti')
        with self.assertRaises(AccessError):
            self.env['stayloka.langganan'].with_user(owner).search([])
        with self.assertRaises(AccessError):
            properti.with_user(owner).action_perpanjang()
        with self.assertRaises(AccessError):
            self.env['stayloka.perpanjang'].with_user(owner).create({'properti_id': properti.id})
        # Field langganan di properti tetap bisa dibaca owner
        properti.with_user(owner).read(['status', 'sisa_hari', 'batas_tenggang'])

    # ── Aktifkan ───────────────────────────────────────────────────────────
    def test_aktifkan_mencatat_periode_pertama(self):
        properti = self._aktif('LG-SATU', self.hari_ini + timedelta(days=100))
        periode = properti.langganan_ids
        self.assertEqual(len(periode), 1)
        self.assertEqual((periode.tanggal_mulai, periode.tanggal_berakhir, periode.nominal, periode.status),
                         (properti.tanggal_mulai, properti.tanggal_berakhir, 1200000, 'ditagih'))

    def test_aktifkan_dengan_tanggal_lewat_langsung_ikut_siklus(self):
        self.assertEqual(self._aktif('LG-LEWAT-1', self.hari_ini - timedelta(days=2)).status, 'tenggang')
        self.assertEqual(self._aktif('LG-LEWAT-2', self.hari_ini - timedelta(days=10)).status, 'ditangguhkan')

    # ── Cron ───────────────────────────────────────────────────────────────
    def test_cron_tenggang_lalu_ditangguhkan(self):
        properti = self._aktif('LG-CRON', self.hari_ini + timedelta(days=10))
        draf = self.Properti.create({'name': 'Draf', 'kode': 'LG-DRAF', 'paket_id': self.paket.id,
                                     'tanggal_mulai': self.hari_ini - timedelta(days=400),
                                     'tanggal_berakhir': self.hari_ini - timedelta(days=30)})
        properti.tanggal_berakhir = self.hari_ini
        self._cron()
        self.assertEqual(properti.status, 'aktif', 'hari terakhir masih aktif')
        properti.tanggal_berakhir = self.hari_ini - timedelta(days=1)
        self._cron()
        self.assertEqual(properti.status, 'tenggang')
        properti.tanggal_berakhir = self.hari_ini - timedelta(days=7)
        self._cron()
        self.assertEqual(properti.status, 'tenggang', 'hari ke-7 tenggang masih tenggang')
        properti.tanggal_berakhir = self.hari_ini - timedelta(days=8)
        self._cron()
        self.assertEqual(properti.status, 'ditangguhkan')
        self.assertEqual(draf.status, 'draf', 'draf tidak disentuh cron')

    def test_parameter_tenggang(self):
        param = self.env['ir.config_parameter'].sudo()
        param.set_param('stayloka.hari_tenggang', 'bukan-angka')
        self.assertEqual(self.Properti._hari_tenggang(), 7)
        param.set_param('stayloka.hari_tenggang', '0')
        self.assertEqual(self._aktif('LG-NOL', self.hari_ini - timedelta(days=1)).status, 'ditangguhkan')

    def test_pengingat_h30_h7_tanpa_duplikat(self):
        h30 = self._aktif('LG-H30', self.hari_ini + timedelta(days=20))
        h7 = self._aktif('LG-H7', self.hari_ini + timedelta(days=5))
        jauh = self._aktif('LG-JAUH', self.hari_ini + timedelta(days=60))
        penerima = self.Properti._penerima_pengingat()
        self.assertIn(self.pengelola, penerima)
        self._cron()
        self.assertEqual((self._jumlah_tagih(h30), h30.pengingat), (len(penerima), 'h30'))
        self.assertEqual((self._jumlah_tagih(h7), h7.pengingat), (len(penerima), 'h7'))
        self.assertEqual(self._jumlah_tagih(jauh), 0)
        self.assertIn(self.pengelola, h30.activity_ids.user_id)
        self._cron()
        self.assertEqual(self._jumlah_tagih(h30), len(penerima), 'tahap yang sama tidak diulang')
        self.assertEqual(self._jumlah_tagih(h7), len(penerima))

    # ── Perpanjang ─────────────────────────────────────────────────────────
    def test_perpanjang_dari_tenggang_kembali_aktif(self):
        properti = self._aktif('LG-PJ', self.hari_ini - timedelta(days=3))
        self.assertEqual(properti.status, 'tenggang')
        wizard = self._wizard(properti)
        # Periode baru menyambung dari tanggal berakhir lama, bukan dari hari bayar
        self.assertEqual(wizard.tanggal_mulai, self.hari_ini - timedelta(days=2))
        self.assertEqual((wizard.kuota_tv, wizard.nominal), (10, 1200000))
        wizard.action_perpanjang()
        self.assertEqual(properti.status, 'aktif')
        self.assertEqual(properti.tanggal_berakhir, wizard.tanggal_berakhir)
        self.assertEqual(len(properti.langganan_ids), 2)

    def test_perpanjang_menutup_pengingat(self):
        properti = self._aktif('LG-PJ-INGAT', self.hari_ini + timedelta(days=5))
        self._cron()
        self.assertTrue(self._jumlah_tagih(properti))
        self._wizard(properti).action_perpanjang()
        self.assertEqual(self._jumlah_tagih(properti), 0)
        self.assertFalse(properti.pengingat)
        self._cron()
        self.assertEqual(self._jumlah_tagih(properti), 0, 'masa aktif baru masih jauh')

    def test_perpanjang_ditolak_bila_tidak_sesuai(self):
        properti = self._aktif('LG-TOLAK', self.hari_ini + timedelta(days=50))
        with self.assertRaisesRegex(UserError, 'harus setelah'):
            self._wizard(properti, tanggal_berakhir=properti.tanggal_berakhir).action_perpanjang()
        draf = self.Properti.create({'name': 'Draf Tolak', 'kode': 'LG-DRAF-2'})
        with self.assertRaises(UserError):
            draf.with_user(self.pengelola).action_perpanjang()
        properti.action_berhentikan()
        with self.assertRaises(UserError):
            self._wizard(properti).action_perpanjang()

    # ── Periode ────────────────────────────────────────────────────────────
    def test_periode_tidak_boleh_bertumpuk(self):
        properti = self._aktif('LG-TUMPUK', self.hari_ini + timedelta(days=50))
        with self.assertRaises(ValidationError):
            self.env['stayloka.langganan'].create({
                'properti_id': properti.id, 'paket_id': self.paket.id, 'kuota_tv': 10,
                'tanggal_mulai': properti.tanggal_berakhir - timedelta(days=10),
                'tanggal_berakhir': properti.tanggal_berakhir + timedelta(days=100)})

    def test_lunas_dan_batalkan_periode_terakhir(self):
        properti = self._aktif('LG-BATAL', self.hari_ini + timedelta(days=5))
        pertama = properti.langganan_ids
        with self.assertRaisesRegex(UserError, 'pertama'):
            pertama.action_batalkan()
        self._wizard(properti, kuota_tv=15).action_perpanjang()
        kedua = properti.langganan_ids - pertama
        self.assertEqual(properti.kuota_tv, 15)
        with self.assertRaisesRegex(UserError, 'terakhir'):
            pertama.action_batalkan()

        kedua.with_user(self.pengelola).action_batalkan()
        self.assertEqual(kedua.status, 'batal')
        self.assertEqual((properti.tanggal_berakhir, properti.kuota_tv, properti.status),
                         (pertama.tanggal_berakhir, 10, 'aktif'))

        pertama.with_user(self.pengelola).action_lunas()
        self.assertEqual((pertama.status, bool(pertama.tanggal_lunas)), ('lunas', True))
        with self.assertRaises(UserError):
            pertama.action_lunas()

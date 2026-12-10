"""Pengingat check-out: tanggal pulang saat check-in, lalu pesan ke TV pada pagi hari itu (waktu hotel)."""
from datetime import datetime, time, timedelta

import pytz

from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged

from .test_front_desk_e import IP, FrontDeskDasar


@tagged('post_install', '-at_install', 'stayloka')
class TestPengingatCheckout(FrontDeskDasar, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()
        cls.branding = cls.env['stayloka.branding'].search([('properti_id', '=', cls.hotel_a.id)])
        cls.hari_ini = cls.env['stayloka.inap']._waktu_hotel(cls.hotel_a).date()

    def _checkin(self, kamar=None, pulang=None):
        return self.env['stayloka.inap'].with_user(self.staf_a).create({
            'kamar_id': (kamar or self.k101).id, 'nama_tamu': 'Budi', 'tanggal_pulang': pulang})

    def _jalankan(self, jam, menit=0, hari=None, zona='Asia/Jakarta'):
        lokal = pytz.timezone(zona).localize(datetime.combine(hari or self.hari_ini, time(jam, menit)))
        self.env['stayloka.inap']._cron_pengingat_checkout(
            sekarang=lokal.astimezone(pytz.utc).replace(tzinfo=None))

    def _pengingat(self):
        return self.env['stayloka.pesan'].search([('properti_id', '=', self.hotel_a.id)])

    def test_dikirim_sekali_pada_pagi_hari_pulang(self):
        inap = self._checkin(pulang=self.hari_ini)
        self._jalankan(6, 59)
        self.assertFalse(self._pengingat())
        self._jalankan(7)
        self._jalankan(7, 15)
        pesan = self._pengingat()
        self.assertEqual(len(pesan), 1)
        self.assertEqual(pesan.kamar_id, self.k101)
        self.assertIn('12.00', pesan.teks)
        self.assertEqual(inap.pengingat_untuk, self.hari_ini)
        # basi tepat pada jam check-out (12.00 WIB = 05.00 UTC)
        self.assertEqual(pesan.perintah_ids.kedaluwarsa, datetime.combine(self.hari_ini, time(5, 0)))
        self.assertEqual(pesan.perintah_ids.tv_id, self.k101.tv_id)

    def test_tidak_dikirim_bila_bukan_waktunya(self):
        self._checkin(pulang=self.hari_ini + timedelta(days=1))
        self._jalankan(8)
        self.assertFalse(self._pengingat())
        self._jalankan(12, hari=self.hari_ini + timedelta(days=1))  # sudah lewat jam check-out
        self.assertFalse(self._pengingat())

    def test_tanpa_tanggal_pulang_atau_tanpa_tv(self):
        self._checkin()
        self._checkin(self.k102, pulang=self.hari_ini)  # kamar tanpa TV
        self._jalankan(8)
        self.assertFalse(self._pengingat())

    def test_sudah_checkout_tidak_diingatkan(self):
        self._checkin(pulang=self.hari_ini).action_checkout()
        self._jalankan(8)
        self.assertFalse(self._pengingat())

    def test_bahasa_jam_dan_zona_waktu_hotel(self):
        self.branding.write({'bahasa': 'en', 'jam_checkout': 13.5, 'zona_waktu': 'Asia/Jayapura'})
        hari = self.env['stayloka.inap']._waktu_hotel(self.hotel_a).date()
        self._checkin(pulang=hari)
        self._jalankan(7, hari=hari, zona='Asia/Jayapura')
        self.assertIn('check out by 13:30', self._pengingat().teks)

    def test_perpanjang_menginap_diingatkan_lagi(self):
        inap = self._checkin(pulang=self.hari_ini)
        self._jalankan(8)
        besok = self.hari_ini + timedelta(days=1)
        inap.with_user(self.staf_a).write({'tanggal_pulang': besok})
        self._jalankan(8, hari=besok)
        self.assertEqual(len(self._pengingat()), 2)

    def test_tanggal_lampau_ditolak(self):
        with self.assertRaises(UserError):
            self._checkin(pulang=self.hari_ini - timedelta(days=1))
        inap = self._checkin()
        with self.assertRaises(UserError):
            inap.with_user(self.staf_a).write({'tanggal_pulang': self.hari_ini - timedelta(days=1)})

    def test_tanda_pulang_hari_ini(self):
        self._checkin(pulang=self.hari_ini)
        self._checkin(self.k102, pulang=self.hari_ini + timedelta(days=2))
        self.assertTrue(self.k101.pulang_hari_ini)
        self.assertFalse(self.k102.pulang_hari_ini)
        cari = self.env['stayloka.kamar'].with_user(self.staf_a).search([('pulang_hari_ini', '=', True)])
        self.assertEqual(cari, self.k101)

    def test_dialog_ubah_tanggal_pulang(self):
        inap = self._checkin()
        aksi = self.k101.with_user(self.staf_a).action_ubah_pulang()
        rec = inap.with_user(self.staf_a)
        with Form(rec, view=aksi['views'][0][0]) as dialog:
            dialog.tanggal_pulang = self.hari_ini + timedelta(days=3)
        self.assertEqual(inap.tanggal_pulang, self.hari_ini + timedelta(days=3))

    def test_jam_checkout_tidak_masuk_akal_ditolak(self):
        with self.assertRaises(ValidationError):
            self.branding.jam_checkout = 6.0

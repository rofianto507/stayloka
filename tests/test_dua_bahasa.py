"""Konten dua bahasa dan bahasa per tamu."""
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, tagged

from .test_front_desk_e import IP, FrontDeskDasar


@tagged('post_install', '-at_install', 'stayloka')
class TestDuaBahasa(FrontDeskDasar, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()
        cls.branding = cls.hotel_a.branding_ids[:1]
        cls.kategori = cls.env['stayloka.konten.kategori'].create(
            {'properti_id': cls.hotel_a.id, 'name': 'Fasilitas'})
        cls.konten = cls.env['stayloka.konten'].create(
            {'properti_id': cls.hotel_a.id, 'kategori_id': cls.kategori.id, 'judul': 'Kolam Renang',
             'isi': 'Buka 07.00-21.00'})

    def _checkin(self, **nilai):
        return self.env['stayloka.inap'].with_user(self.staf_a).create(
            dict({'kamar_id': self.k101.id, 'nama_tamu': 'John Smith'}, **nilai))

    def _bahasa_di_tv(self):
        return self.api.detak(self.token_a, IP, {})['bahasa_tamu']

    # ── Isi ────────────────────────────────────────────────────────────────
    def test_snapshot_tanpa_inggris_tidak_menambah_kunci(self):
        data = self.hotel_a._snapshot()
        self.assertEqual(set(data['kategori'][0]), {'id', 'nama'})
        self.assertNotIn('judul_en', data['konten'][0])
        self.assertNotIn('isi_en', data['konten'][0])
        self.assertNotIn('salam_sambutan_en', data['branding'])
        self.assertNotIn('teks_berjalan_en', data['branding'])

    def test_snapshot_memuat_teks_inggris(self):
        self.kategori.with_user(self.owner_a).nama_en = 'Facilities'
        self.konten.with_user(self.owner_a).write({'judul_en': 'Swimming Pool', 'isi_en': ' Open 07:00-21:00 '})
        self.branding.with_user(self.owner_a).write(
            {'salam_sambutan_en': 'Welcome, {nama_tamu}', 'teks_berjalan_en': 'Breakfast is ready'})
        data = self.hotel_a._snapshot()
        self.assertEqual(data['kategori'][0]['nama_en'], 'Facilities')
        self.assertEqual((data['konten'][0]['judul_en'], data['konten'][0]['isi_en']),
                         ('Swimming Pool', 'Open 07:00-21:00'))
        self.assertEqual((data['branding']['salam_sambutan_en'], data['branding']['teks_berjalan_en']),
                         ('Welcome, {nama_tamu}', 'Breakfast is ready'))

    def test_isian_inggris_divalidasi(self):
        with self.assertRaises(ValidationError):
            self.branding.salam_sambutan_en = 'Welcome, {kamar}'
        with self.assertRaises(ValidationError):
            self.branding.teks_berjalan_en = 'a' * 301

    # ── Bahasa tamu ────────────────────────────────────────────────────────
    def test_bawaan_dari_branding(self):
        self.branding.bahasa = 'en'
        self.assertEqual(self._checkin().bahasa_tamu, 'en')

    def test_dipilih_saat_checkin_dan_sampai_ke_tv(self):
        self.assertIsNone(self._bahasa_di_tv())
        self._checkin(bahasa_tamu='en')
        self.assertEqual(self._bahasa_di_tv(), 'en')
        self.k101.with_user(self.staf_a).action_checkout()
        self.assertIsNone(self._bahasa_di_tv())

    def test_dialog_checkin_terisi_bahasa_hotel(self):
        self.branding.bahasa = 'en'
        aksi = self.k101.with_user(self.staf_a).action_checkin()
        Inap = self.env['stayloka.inap'].with_user(self.staf_a).with_context(**aksi['context'])
        with Form(Inap, view=aksi['views'][0][0]) as dialog:
            self.assertEqual(dialog.bahasa_tamu, 'en')
            dialog.nama_tamu = 'Budi'
            dialog.bahasa_tamu = 'id'
        self.assertEqual(dialog.record.bahasa_tamu, 'id')

    def test_bisa_diubah_selama_menginap(self):
        inap = self._checkin(bahasa_tamu='id')
        inap.with_user(self.staf_a).bahasa_tamu = 'en'
        self.assertEqual(self._bahasa_di_tv(), 'en')
        self.k101.with_user(self.staf_a).action_checkout()
        with self.assertRaisesRegex(UserError, 'sudah check-out'):
            inap.with_user(self.staf_a).bahasa_tamu = 'id'

    def test_pengingat_checkout_mengikuti_bahasa_tamu(self):
        self.branding.write({'bahasa': 'id', 'jam_checkout': 12.0, 'zona_waktu': 'Asia/Jakarta'})
        Inap = self.env['stayloka.inap']
        hari_ini = Inap._waktu_hotel(self.hotel_a).date()
        inap = self._checkin(bahasa_tamu='en', tanggal_pulang=hari_ini)
        # 02.00 UTC = 09.00 WIB di tanggal pulang
        Inap._cron_pengingat_checkout(sekarang=fields.Datetime.to_datetime('%s 02:00:00' % hari_ini))
        pesan = self.env['stayloka.pesan'].search([('kamar_id', '=', inap.kamar_id.id)])
        self.assertIn('check out by 12:00', pesan.teks)

"""Tahap C1: branding, tipe kamar, kamar, dan owner mengelola akun staf.

Fokus utama: owner hanya bisa menulis data propertinya sendiri, staf hanya membaca kamar,
dan tidak ada jalan lewat RPC untuk menyentuh properti lain.
"""
import base64

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

# PNG 1x1 yang sah
PNG = b'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='
SVG = base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')


@tagged('post_install', '-at_install', 'stayloka')
class TestCmsC1(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Properti = cls.env['stayloka.properti']
        cls.hotel_a = Properti.create({'name': 'Hotel C1 A', 'kode': 'C1-A'})
        cls.hotel_b = Properti.create({'name': 'Hotel C1 B', 'kode': 'C1-B'})
        cls.owner_a = cls._user('uji.c1.owner.a', 'group_admin_properti', cls.hotel_a)
        cls.owner_b = cls._user('uji.c1.owner.b', 'group_admin_properti', cls.hotel_b)
        cls.staf_a = cls._user('uji.c1.staf.a', 'group_staf', cls.hotel_a)
        cls.staf_b = cls._user('uji.c1.staf.b', 'group_staf', cls.hotel_b)
        cls.pengelola = cls._user('uji.c1.pengelola', 'group_pengelola')
        cls.tipe_b = cls.env['stayloka.kamar.tipe'].create({'name': 'Suite', 'properti_id': cls.hotel_b.id})
        cls.kamar_b = cls.env['stayloka.kamar'].create({'nomor': '201', 'properti_id': cls.hotel_b.id})

    @classmethod
    def _user(cls, login, peran, properti=None):
        return new_test_user(cls.env, login=login, groups='base.group_user,stayloka.%s' % peran,
                             stayloka_properti_id=properti.id if properti else False)

    # ── Branding ───────────────────────────────────────────────────────────
    def test_properti_baru_punya_satu_branding(self):
        self.assertEqual(len(self.hotel_a.branding_ids), 1)
        self.assertEqual(self.hotel_a.branding_ids.warna_utama, '#17224D')
        self.env['stayloka.properti']._pastikan_branding_semua()
        self.assertEqual(len(self.hotel_a.branding_ids), 1, 'idempoten')

    def test_owner_ubah_branding_sendiri_saja(self):
        Branding = self.env['stayloka.branding']
        milik_a = Branding.with_user(self.owner_a).search([])
        self.assertEqual(milik_a, self.hotel_a.branding_ids)
        milik_a.write({'warna_utama': '#123456', 'salam_sambutan': 'Halo {nama_tamu}!', 'logo': PNG})
        self.assertEqual(milik_a.warna_utama, '#123456')
        with self.assertRaises(AccessError):
            self.hotel_b.branding_ids.with_user(self.owner_a).write({'warna_utama': '#000000'})
        with self.assertRaises(AccessError):
            Branding.with_user(self.owner_a).create({'properti_id': self.hotel_b.id})
        with self.assertRaises(AccessError):
            Branding.with_user(self.staf_a).search([])
        # Owner tetap tidak bisa mengubah properti (paket, kuota, masa aktif)
        with self.assertRaises(AccessError):
            self.hotel_a.with_user(self.owner_a).kuota_tv = 99
        # Menu Branding membuka form propertinya sendiri
        aksi = Branding.with_user(self.owner_a).action_buka()
        self.assertEqual(aksi.get('res_id'), milik_a.id)

    def test_validasi_branding(self):
        branding = self.hotel_a.branding_ids
        for salah in ('17224D', '#FFF', 'merah'):
            with self.assertRaises(ValidationError):
                branding.warna_aksen = salah
        for salah in ('Halo {nama}', 'Halo {', 'Halo {}'):
            with self.assertRaises(ValidationError):
                branding.salam_sambutan = salah
        with self.assertRaisesRegex(UserError, 'PNG, JPEG, atau WebP'):
            branding.logo = SVG
        with self.assertRaisesRegex(UserError, 'PNG, JPEG, atau WebP'):
            branding.gambar_latar = base64.b64encode(b'bukan gambar sama sekali')

    # ── Kamar ──────────────────────────────────────────────────────────────
    def test_owner_kelola_kamar_propertinya(self):
        Tipe = self.env['stayloka.kamar.tipe'].with_user(self.owner_a)
        Kamar = self.env['stayloka.kamar'].with_user(self.owner_a)
        tipe = Tipe.create({'name': 'Deluxe'})
        self.assertEqual(tipe.properti_id, self.hotel_a, 'properti terisi dari akun')
        kamar = Kamar.create({'nomor': ' 101 ', 'lantai': '1', 'tipe_id': tipe.id})
        self.assertEqual((kamar.properti_id, kamar.nomor), (self.hotel_a, '101'))
        self.assertEqual(Kamar.search([]), kamar, 'kamar properti lain tidak terlihat')
        with self.assertRaises(Exception), self.cr.savepoint():
            Kamar.create({'nomor': '101'})
        # Nomor yang sama boleh di properti lain
        self.env['stayloka.kamar'].create({'nomor': '101', 'properti_id': self.hotel_b.id})
        kamar.active = False
        with self.assertRaises(AccessError):
            kamar.unlink()

    def test_owner_tidak_bisa_menyentuh_properti_lain(self):
        Kamar = self.env['stayloka.kamar'].with_user(self.owner_a)
        with self.assertRaises(AccessError):
            Kamar.create({'nomor': '999', 'properti_id': self.hotel_b.id})
        kamar = Kamar.create({'nomor': '102'})
        with self.assertRaises(AccessError):
            kamar.properti_id = self.hotel_b
        with self.assertRaises(AccessError):
            self.kamar_b.with_user(self.owner_a).nomor = 'X'
        with self.assertRaises(ValidationError):
            kamar.tipe_id = self.tipe_b

    def test_staf_hanya_membaca_kamar_propertinya(self):
        kamar_a = self.env['stayloka.kamar'].create({'nomor': '103', 'properti_id': self.hotel_a.id})
        Kamar = self.env['stayloka.kamar'].with_user(self.staf_a)
        self.assertEqual(Kamar.search([]), kamar_a)
        with self.assertRaises(AccessError):
            kamar_a.with_user(self.staf_a).nomor = '104'
        with self.assertRaises(AccessError):
            Kamar.create({'nomor': '105'})
        with self.assertRaises(AccessError):
            self.kamar_b.with_user(self.staf_a).read(['nomor'])

    def test_properti_berhenti_dikunci_untuk_mitra(self):
        kamar = self.env['stayloka.kamar'].create({'nomor': '106', 'properti_id': self.hotel_a.id})
        self.hotel_a.action_berhentikan()
        with self.assertRaisesRegex(UserError, 'berhenti'):
            kamar.with_user(self.owner_a).lantai = '2'
        with self.assertRaisesRegex(UserError, 'berhenti'):
            self.hotel_a.branding_ids.with_user(self.owner_a).warna_utama = '#000000'
        kamar.with_user(self.pengelola).lantai = '2'

    # ── Akun staf ──────────────────────────────────────────────────────────
    def test_owner_buat_dan_arsipkan_staf(self):
        aksi = self.hotel_a.with_user(self.owner_a).action_buat_akun()
        self.assertEqual(aksi['context']['default_peran'], 'group_staf')
        wizard = self.env['stayloka.buat.akun'].with_user(self.owner_a).create({
            'properti_id': self.hotel_a.id, 'nama': 'Staf Baru', 'login': 'staf.baru@contoh.id',
            'kata_sandi': 'sandi-uji-123'})
        self.assertEqual(wizard.peran, 'group_staf')
        wizard.action_buat()
        staf_baru = self.env['res.users'].search([('login', '=', 'staf.baru@contoh.id')])
        self.assertEqual((staf_baru.stayloka_peran, staf_baru.stayloka_properti_id),
                         ('group_staf', self.hotel_a))

        staf_baru.with_user(self.owner_a).action_stayloka_arsipkan()
        self.assertFalse(staf_baru.active)
        staf_baru.with_user(self.owner_a).action_stayloka_aktifkan()
        self.assertTrue(staf_baru.active)

    def test_batas_owner_mengelola_akun(self):
        with self.assertRaises(AccessError):
            self.staf_b.with_user(self.owner_a).action_stayloka_arsipkan()
        with self.assertRaises(AccessError):
            self.owner_b.with_user(self.owner_a).action_stayloka_arsipkan()
        owner_a2 = self._user('uji.c1.owner.a2', 'group_admin_properti', self.hotel_a)
        with self.assertRaises(AccessError):
            owner_a2.with_user(self.owner_a).action_stayloka_arsipkan()
        with self.assertRaises(UserError):
            self.owner_a.with_user(self.owner_a).action_stayloka_arsipkan()
        with self.assertRaises(AccessError):
            self.env.ref('base.user_admin').with_user(self.owner_a).action_stayloka_arsipkan()
        with self.assertRaises(AccessError):
            self.owner_a.with_user(self.staf_a).action_stayloka_arsipkan()
        # Pengelola boleh mengarsipkan akun mitra mana pun, tetapi bukan akun non-Stayloka
        self.owner_b.with_user(self.pengelola).action_stayloka_arsipkan()
        self.assertFalse(self.owner_b.active)
        with self.assertRaises(AccessError):
            self.env.ref('base.user_admin').with_user(self.pengelola).action_stayloka_arsipkan()
        # Properti berhenti: owner tidak bisa membuat staf lagi
        self.hotel_a.action_berhentikan()
        with self.assertRaises(AccessError):
            self.hotel_a.with_user(self.owner_a).action_buat_akun()

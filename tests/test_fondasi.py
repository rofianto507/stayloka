"""Tahap A: paket, properti, peran, cakupan akses per properti, dan pembuatan akun mitra.

Tes tidak bergantung pada data demo; paket dan properti dibuat sendiri.
"""
from datetime import date, timedelta

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'stayloka')
class TestFondasi(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.paket = cls.env['stayloka.paket'].create({'name': 'Paket Uji', 'kuota_tv': 20, 'durasi_bulan': 12})
        Properti = cls.env['stayloka.properti']
        cls.hotel_a = Properti.create({'name': 'Hotel Uji A', 'kode': 'UJI-A'})
        cls.hotel_b = Properti.create({'name': 'Hotel Uji B', 'kode': 'UJI-B'})

    def _user(self, login, peran, properti=None):
        return new_test_user(self.env, login=login, groups='base.group_user,stayloka.%s' % peran,
                             stayloka_properti_id=properti.id if properti else False)

    def _terlihat(self, user):
        return self.env['stayloka.properti'].with_user(user).search(
            [('id', 'in', (self.hotel_a | self.hotel_b).ids)])

    # ── Properti ───────────────────────────────────────────────────────────
    def test_kode_dirapikan_dan_unik(self):
        Properti = self.env['stayloka.properti']
        p = Properti.create({'name': '  Villa Uji  ', 'kode': ' villa uji 1 '})
        self.assertEqual((p.name, p.kode), ('Villa Uji', 'VILLA-UJI-1'))
        with self.assertRaises(ValidationError):
            Properti.create({'name': 'Salah', 'kode': 'A!'})
        with self.assertRaises(Exception), self.cr.savepoint():
            Properti.create({'name': 'Ganda', 'kode': 'uji-a'})

    def test_tanggal_berakhir_setelah_mulai(self):
        with self.assertRaises(ValidationError):
            self.hotel_a.write({'tanggal_mulai': date(2026, 6, 1), 'tanggal_berakhir': date(2026, 5, 31)})

    def test_status_hanya_lewat_tombol(self):
        with self.assertRaises(UserError):
            self.hotel_a.status = 'aktif'
        with self.assertRaises(UserError):
            self.env['stayloka.properti'].create({'name': 'Langsung Aktif', 'kode': 'UJI-C', 'status': 'aktif'})

    def test_aktifkan_butuh_data_langganan(self):
        with self.assertRaisesRegex(UserError, 'paket'):
            self.hotel_a.action_aktifkan()
        # Tanggal relatif: aktifkan langsung mengikuti siklus, jadi masa aktif harus masih berjalan
        hari_ini = date.today()
        self.hotel_a.write({'paket_id': self.paket.id, 'kuota_tv': 20,
                            'tanggal_mulai': hari_ini - timedelta(days=30),
                            'tanggal_berakhir': hari_ini + timedelta(days=300)})
        self.hotel_a.action_aktifkan()
        self.assertEqual(self.hotel_a.status, 'aktif')
        with self.assertRaises(UserError):
            self.hotel_a.action_aktifkan()
        self.hotel_a.action_berhentikan()
        self.assertEqual(self.hotel_a.status, 'berhenti')

    # ── Peran ──────────────────────────────────────────────────────────────
    def test_peran_tunggal_dan_wajib_properti(self):
        with self.assertRaises(ValidationError):
            self._user('uji.tanpa.properti', 'group_staf')
        with self.assertRaises(ValidationError):
            new_test_user(self.env, login='uji.dua.peran', stayloka_properti_id=self.hotel_a.id,
                          groups='base.group_user,stayloka.group_staf,stayloka.group_admin_properti')
        # Peran ganda lewat sisi grup juga ditolak
        user = self._user('uji.lewat.grup', 'group_staf', self.hotel_a)
        with self.assertRaises(ValidationError):
            self.env.ref('stayloka.group_admin_properti').user_ids = [(4, user.id)]
        # Pengelola tidak wajib punya properti
        self._user('uji.pengelola.bebas', 'group_pengelola')

    # ── Cakupan akses ──────────────────────────────────────────────────────
    def test_mitra_hanya_lihat_propertinya(self):
        for peran in ('group_staf', 'group_admin_properti'):
            user = self._user('uji.%s.a' % peran, peran, self.hotel_a)
            self.assertEqual(self._terlihat(user), self.hotel_a, peran)
            with self.assertRaises(AccessError):
                self.hotel_a.with_user(user).name = 'Ubah'
            with self.assertRaises(AccessError):
                self.hotel_b.with_user(user).read(['name'])
            with self.assertRaises(AccessError):
                self.hotel_a.with_user(user).action_berhentikan()

    def test_pengelola_kelola_semua_tanpa_hapus(self):
        pengelola = self._user('uji.pengelola', 'group_pengelola')
        self.assertEqual(self._terlihat(pengelola), self.hotel_a | self.hotel_b)
        baru = self.env['stayloka.properti'].with_user(pengelola).create({'name': 'Baru', 'kode': 'UJI-BARU'})
        baru.kota = 'Yogyakarta'
        with self.assertRaises(AccessError):
            baru.unlink()
        with self.assertRaises(AccessError):
            self.paket.with_user(pengelola).unlink()

    def test_ganti_properti_akun_langsung_berlaku(self):
        user = self._user('uji.pindah', 'group_staf', self.hotel_a)
        self.assertEqual(self._terlihat(user), self.hotel_a)
        user.stayloka_properti_id = self.hotel_b
        self.assertEqual(self._terlihat(user), self.hotel_b)

    def test_paket_hanya_dikelola_pengelola(self):
        owner = self._user('uji.owner.paket', 'group_admin_properti', self.hotel_a)
        self.assertTrue(self.paket.with_user(owner).name)
        with self.assertRaises(AccessError):
            self.paket.with_user(owner).name = 'Ubah'

    # ── Buat akun mitra ────────────────────────────────────────────────────
    def _wizard(self, user, **nilai):
        vals = dict({'properti_id': self.hotel_a.id, 'peran': 'group_admin_properti', 'nama': 'Owner Uji',
                     'login': 'owner.uji@contoh.id', 'kata_sandi': 'sandi-uji-123'}, **nilai)
        return self.env['stayloka.buat.akun'].with_user(user).create(vals)

    def test_pengelola_buat_akun_owner(self):
        pengelola = self._user('uji.pengelola.akun', 'group_pengelola')
        wizard = self._wizard(pengelola, login=' Owner.Uji@Contoh.id ')
        wizard.action_buat()
        akun = self.env['res.users'].search([('login', '=', 'owner.uji@contoh.id')])
        self.assertEqual(akun.stayloka_properti_id, self.hotel_a)
        self.assertTrue(akun.has_group('stayloka.group_admin_properti'))
        self.assertTrue(akun.has_group('base.group_user'))
        # flush: kosongnya kata sandi harus benar-benar tertulis ke database tanpa galat
        self.env.flush_all()
        self.assertFalse(wizard.kata_sandi)
        self.assertEqual(self._terlihat(akun), self.hotel_a)
        # Login ganda dan kata sandi pendek ditolak
        with self.assertRaisesRegex(UserError, 'sudah dipakai'):
            self._wizard(pengelola).action_buat()
        with self.assertRaisesRegex(UserError, 'paling sedikit'):
            self._wizard(pengelola, login='lain@contoh.id', kata_sandi='pendek').action_buat()

    def test_batas_pembuatan_akun_oleh_mitra(self):
        # Tahap C: owner boleh membuat staf, hanya untuk propertinya sendiri
        owner = self._user('uji.owner.akun', 'group_admin_properti', self.hotel_a)
        with self.assertRaises(AccessError):
            self._wizard(owner, peran='group_admin_properti', login='owner2.uji@contoh.id').action_buat()
        with self.assertRaises(AccessError):
            self._wizard(owner, peran='group_staf', login='staf.b@contoh.id',
                         properti_id=self.hotel_b.id).action_buat()
        with self.assertRaises(AccessError):
            self.hotel_b.with_user(owner).action_buat_akun()
        # Staf tidak bisa membuat akun sama sekali
        staf = self._user('uji.staf.akun', 'group_staf', self.hotel_a)
        with self.assertRaises(AccessError):
            self._wizard(staf, peran='group_staf', login='staf.lain@contoh.id')
        with self.assertRaises(AccessError):
            self.hotel_a.with_user(staf).action_buat_akun()

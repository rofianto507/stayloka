"""Tahap G: data dasbor per peran, cakupan properti, dan aksi kartu yang bisa dibuka peran itu."""
from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

IP = '10.0.0.11'


@tagged('post_install', '-at_install', 'stayloka')
class TestDasbor(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        paket = cls.env['stayloka.paket'].create({'name': 'Paket G', 'kuota_tv': 4, 'durasi_bulan': 12})
        hari_ini = date.today()
        vals = {'paket_id': paket.id, 'kuota_tv': 4, 'tanggal_mulai': hari_ini - timedelta(days=100),
                'tanggal_berakhir': hari_ini + timedelta(days=200)}
        Properti = cls.env['stayloka.properti']
        cls.hotel_a = Properti.create(dict(vals, name='Hotel G A', kode='G-A'))
        cls.hotel_b = Properti.create(dict(vals, name='Hotel G B', kode='G-B',
                                           tanggal_berakhir=hari_ini - timedelta(days=2)))
        (cls.hotel_a | cls.hotel_b).action_aktifkan()
        Kamar = cls.env['stayloka.kamar']
        cls.kamar_a = Kamar.create([{'properti_id': cls.hotel_a.id, 'nomor': n} for n in ('1', '2', '3')])
        cls.kamar_b = Kamar.create([{'properti_id': cls.hotel_b.id, 'nomor': n} for n in ('1', '2')])
        cls.owner_a = cls._user('uji.g.owner.a', 'group_admin_properti', cls.hotel_a)
        cls.staf_a = cls._user('uji.g.staf.a', 'group_staf', cls.hotel_a)
        cls.staf_b = cls._user('uji.g.staf.b', 'group_staf', cls.hotel_b)
        cls.pengelola = cls._user('uji.g.pengelola', 'group_pengelola')
        cls.tanpa_peran = new_test_user(cls.env, login='uji.g.tanpa', groups='base.group_user,stayloka.group_user')
        # Hotel A: 2 TV (1 online, 1 offline), 1 tamu menginap. Hotel B: 2 TV offline, 2 tamu.
        cls.tv_a = [cls._tv(k) for k in cls.kamar_a[:2]]
        cls.tv_b = [cls._tv(k) for k in cls.kamar_b]
        lama = fields.Datetime.now() - timedelta(hours=2)
        (cls.tv_a[1] | cls.tv_b[0] | cls.tv_b[1]).write({'terakhir_terlihat': lama})
        cls.env['stayloka.inap'].with_user(cls.staf_a).create({'kamar_id': cls.kamar_a[0].id, 'nama_tamu': 'A1'})
        for k in cls.kamar_b:
            cls.env['stayloka.inap'].with_user(cls.staf_b).create({'kamar_id': k.id, 'nama_tamu': 'B'})

    @classmethod
    def _user(cls, login, peran, properti=None):
        return new_test_user(cls.env, login=login, groups='base.group_user,stayloka.%s' % peran,
                             stayloka_properti_id=properti.id if properti else False)

    @classmethod
    def _tv(cls, kamar):
        hasil = cls.env['stayloka.api'].daftar({}, IP)
        cls.env['stayloka.pasang.tv'].with_user(cls.pengelola).create({
            'properti_id': kamar.properti_id.id, 'kode': hasil['kode_pasangan'], 'kamar_id': kamar.id,
        }).action_pasang()
        return cls.env['stayloka.tv']._dari_token(hasil['token'])

    def _data(self, user):
        return self.env['stayloka.dasbor'].with_user(user).ambil_data()

    @staticmethod
    def _kartu(data):
        return {k['label']: k for b in data['bagian'] for k in b['kartu']}

    def _cek_aksi_bisa_dibuka(self, user, data):
        """Setiap kartu/baris yang bisa diklik harus bisa dibuka peran itu tanpa galat akses."""
        aksi = [k['aksi'] for b in data['bagian'] for k in b['kartu'] if k['aksi']]
        aksi += [r['aksi'] for d in data['daftar'] for r in d['baris'] if r['aksi']]
        self.assertTrue(aksi)
        for satu in aksi:
            Model = self.env[satu['res_model']].with_user(user)
            if satu.get('res_id'):
                Model.browse(satu['res_id']).check_access('read')
            else:
                Model.search(satu.get('domain') or [], limit=1)

    def test_dasbor_owner(self):
        data = self._data(self.owner_a)
        self.assertEqual(data['judul'], 'Hotel G A')
        kartu = self._kartu(data)
        self.assertEqual(kartu['Kamar Terisi']['nilai'], 1, 'tamu hotel B tidak ikut dihitung')
        self.assertEqual(kartu['Kamar Kosong']['nilai'], 2)
        self.assertEqual(kartu['TV Terpasang']['nilai'], 2)
        self.assertEqual(kartu['TV Terpasang']['keterangan'], 'dari kuota 4')
        self.assertEqual(kartu['TV Online']['nilai'], 1)
        self.assertEqual(kartu['TV Offline']['nilai'], 1)
        self.assertEqual(kartu['TV Offline']['nada'], 'bahaya')
        self.assertEqual(kartu['Status Langganan']['nilai'], 'Aktif')
        self.assertIn('Versi Terbit', kartu)
        self.assertEqual([b['sel'][0] for b in data['daftar'][0]['baris']], ['2'], 'TV offline hotel A saja')
        self._cek_aksi_bisa_dibuka(self.owner_a, data)

    def test_dasbor_staf(self):
        data = self._data(self.staf_a)
        kartu = self._kartu(data)
        self.assertNotIn('Status Langganan', kartu, 'langganan dan terbit hanya untuk owner')
        self.assertNotIn('Versi Terbit', kartu)
        self.assertEqual(kartu['Kamar Terisi']['nilai'], 1)
        self._cek_aksi_bisa_dibuka(self.staf_a, data)
        # Staf hotel B melihat angka hotelnya sendiri
        kartu_b = self._kartu(self._data(self.staf_b))
        self.assertEqual(kartu_b['Kamar Terisi']['nilai'], 2)
        self.assertEqual(kartu_b['TV Offline']['nilai'], 2)

    def test_dasbor_pengelola(self):
        data = self._data(self.pengelola)
        kartu = self._kartu(data)
        # Angka semua properti di database (termasuk data lain), jadi dibandingkan dengan hitungan langsung
        Tv = self.env['stayloka.tv']
        self.assertEqual(kartu['TV Offline']['nilai'], Tv.search_count(
            [('status_pasang', '=', 'terpasang'), ('online', '=', False)]))
        self.assertGreaterEqual(kartu['Masa Tenggang']['nilai'], 1)
        tagih = next(d for d in data['daftar'] if d['judul'] == 'Perlu ditagih')
        self.assertIn('Hotel G B', [b['sel'][0] for b in tagih['baris']])
        offline = next(d for d in data['daftar'] if d['judul'] == 'Properti dengan TV offline')
        self.assertIn(['Hotel G B', 2], [b['sel'] for b in offline['baris']])
        self._cek_aksi_bisa_dibuka(self.pengelola, data)

    def test_dasbor_ditolak(self):
        with self.assertRaises(AccessError):
            self._data(self.tanpa_peran)
        with self.assertRaises(AccessError):
            self.env['stayloka.dasbor'].sudo().ambil_data()

"""Tahap G: data dasbor per peran, cakupan properti, dan aksi kartu yang bisa dibuka peran itu."""
from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..models.dasbor import KARTU_MAKS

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
        self.assertEqual(kartu['Kamar Terisi']['keterangan'], 'dari 3 kamar, 2 kosong')
        self.assertEqual((kartu['Permintaan Tamu']['nilai'], kartu['Permintaan Tamu']['nada']), (0, 'baik'))
        self.assertEqual(kartu['TV Terpasang']['nilai'], 2)
        self.assertEqual(kartu['TV Terpasang']['keterangan'], '1 online, kuota 4')
        self.assertEqual(kartu['TV Offline']['nilai'], 1)
        self.assertEqual(kartu['TV Offline']['nada'], 'bahaya')
        self.assertEqual(kartu['Status Langganan']['nilai'], 'Aktif')
        self.assertIn('Versi Terbit', kartu)
        self.assertEqual(data['daftar'], [], 'mitra tanpa tabel')
        self.assertEqual(data['bagian'][0]['kartu'][0]['label'], 'Status Langganan', 'pojok kiri atas')
        self.assertTrue(data['bagian'][0]['kartu'][0]['sorot'])
        self.assertEqual(data['bagian'][0]['kartu'][0]['keterangan'][:9], 'berakhir ')
        self.assertNotIn('/', data['bagian'][0]['kartu'][0]['keterangan'])
        self._cek_aksi_bisa_dibuka(self.owner_a, data)

    def test_kartu_permintaan_tamu(self):
        Permintaan = self.env['stayloka.permintaan']
        for tv, nama in ((self.tv_a[0], 'Handuk tambahan'), (self.tv_a[0], 'Air minum'),
                         (self.tv_b[0], 'Air minum')):
            layanan = self.env['stayloka.layanan'].search(
                [('properti_id', '=', tv.properti_id.id), ('name', '=', nama)])
            Permintaan._dari_tv(tv, layanan.id)
        kartu = self._kartu(self._data(self.staf_a))['Permintaan Tamu']
        self.assertEqual((kartu['nilai'], kartu['nada'], kartu['keterangan']), (2, 'bahaya', '2 baru, 0 diproses'),
                         'permintaan hotel B tidak ikut dihitung')
        milik_a = Permintaan.search([('properti_id', '=', self.hotel_a.id)])
        milik_a.with_user(self.staf_a).action_proses()
        kartu = self._kartu(self._data(self.staf_a))['Permintaan Tamu']
        self.assertEqual((kartu['nilai'], kartu['nada']), (2, 'waspada'))
        milik_a.with_user(self.staf_a).action_selesai()
        self.assertEqual(self._kartu(self._data(self.owner_a))['Permintaan Tamu']['nilai'], 0)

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

    @staticmethod
    def _grafik(data):
        return {g['id']: g for g in data['grafik']}

    def test_grafik_mitra(self):
        inap = self.env['stayloka.inap'].search([('kamar_id', '=', self.kamar_a[0].id)])
        inap.with_user(self.staf_a).action_checkout()
        self.env['stayloka.inap'].with_user(self.staf_a).create({'kamar_id': self.kamar_a[1].id, 'nama_tamu': 'A2'})
        data = self._data(self.owner_a)
        grafik = self._grafik(data)
        self.assertEqual(list(grafik), ['hunian', 'checkin'])
        self.assertEqual(len(grafik['hunian']['kategori']), 30, 'bawaan 30 hari')
        # Hari terakhir = hari ini; tamu hotel B tidak ikut dihitung
        checkin, checkout = grafik['checkin']['seri']
        self.assertEqual((checkin['data'][-1], checkout['data'][-1]), (2, 1))
        self.assertEqual(sum(checkin['data']), 2)
        # Malam ini: A1 check-out hari ini tetap dihitung satu malam, A2 menginap: 2 dari 3 kamar
        self.assertEqual(grafik['hunian']['seri'][0]['data'][-1], 66.7)
        # Staf hotel B tidak melihat check-in hotel A
        grafik_b = self._grafik(self._data(self.staf_b))
        self.assertEqual(grafik_b['checkin']['seri'][0]['data'][-1], 2)

    def test_grafik_periode(self):
        Dasbor = self.env['stayloka.dasbor'].with_user(self.owner_a)
        hari_ini = Dasbor._periode(None, None)['hari_ini']
        data = Dasbor.ambil_data(str(hari_ini - timedelta(days=6)), str(hari_ini + timedelta(days=2)))
        self.assertEqual(data['periode'], {'mulai': str(hari_ini - timedelta(days=6)),
                                           'akhir': str(hari_ini + timedelta(days=2))})
        hunian = self._grafik(data)['hunian']['seri'][0]['data']
        self.assertEqual(len(hunian), 9)
        self.assertEqual(hunian[-2:], [None, None], 'hari yang belum lewat dibiarkan kosong')
        for mulai, akhir in [('2026-02-10', '2026-02-01'), ('2024-01-01', '2026-01-01'), ('kemarin', None)]:
            with self.assertRaises(UserError):
                Dasbor.ambil_data(mulai, akhir)

    def test_grafik_pengelola(self):
        data = self._data(self.pengelola)
        grafik = self._grafik(data)
        self.assertEqual(list(grafik), ['checkin', 'pendapatan', 'status', 'tv_properti'])
        self.assertGreaterEqual(grafik['checkin']['seri'][0]['data'][-1], 3)
        self.assertEqual(grafik['pendapatan']['satuan'], 'rupiah')
        status = dict(zip(grafik['status']['kategori'], grafik['status']['seri'][0]['data']))
        self.assertEqual(status['Aktif'] + status['Masa Tenggang'],
                         self.env['stayloka.properti'].search_count([('status', 'in', ('aktif', 'tenggang'))]))
        tv = grafik['tv_properti']
        self.assertTrue(tv['tumpuk'])
        self.assertLessEqual(len(tv['kategori']), 10)

    def test_filter_mitra(self):
        Dasbor = self.env['stayloka.dasbor']
        # Pengelola: bawaan semua mitra, bisa memilih satu mitra
        semua = Dasbor.with_user(self.pengelola).ambil_data()
        self.assertFalse(semua['mitra']['terpilih'])
        self.assertFalse(semua['mitra']['terkunci'])
        self.assertTrue({self.hotel_a.id, self.hotel_b.id} <= {o['id'] for o in semua['mitra']['opsi']})
        satu = Dasbor.with_user(self.pengelola).ambil_data(properti_id=self.hotel_b.id)
        self.assertEqual(satu['mitra']['terpilih'], self.hotel_b.id)
        self.assertEqual(satu['judul'], 'Hotel G B')
        self.assertEqual(satu['subjudul'], 'Pengelola')
        kartu = self._kartu(satu)
        self.assertEqual((kartu['Kamar Terisi']['nilai'], kartu['TV Offline']['nilai']), (2, 2))
        self.assertIn('Status Langganan', kartu, 'pengelola melihat langganan mitra')
        self.assertLessEqual(sum(len(b['kartu']) for b in satu['bagian']), KARTU_MAKS)
        self._cek_aksi_bisa_dibuka(self.pengelola, satu)
        with self.assertRaises(UserError):
            Dasbor.with_user(self.pengelola).ambil_data(properti_id=0 or 999999999)
        # Mitra: terkunci ke propertinya sendiri; id mitra lain ditolak
        milik = Dasbor.with_user(self.owner_a).ambil_data()
        self.assertEqual(milik['mitra'], {'opsi': [{'id': self.hotel_a.id, 'nama': 'Hotel G A'}],
                                          'terpilih': self.hotel_a.id, 'terkunci': True})
        Dasbor.with_user(self.staf_a).ambil_data(properti_id=self.hotel_a.id)
        with self.assertRaises(AccessError):
            Dasbor.with_user(self.staf_a).ambil_data(properti_id=self.hotel_b.id)

    def test_kartu_maksimal(self):
        """Kartu KPI paling banyak KARTU_MAKS supaya rapi di layar lebar maupun ponsel."""
        for user in (self.owner_a, self.staf_a, self.pengelola):
            jumlah = sum(len(b['kartu']) for b in self._data(user)['bagian'])
            self.assertLessEqual(jumlah, KARTU_MAKS, user.login)

    def test_dasbor_ditolak(self):
        with self.assertRaises(AccessError):
            self._data(self.tanpa_peran)
        with self.assertRaises(AccessError):
            self.env['stayloka.dasbor'].sudo().ambil_data()

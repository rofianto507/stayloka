"""Tahap D: pendaftaran TV lewat API, pemasangan lewat kode, kuota, lepas/ganti, status online."""
import json
from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.service.model import call_kw
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.stayloka.models.api import BATAS_DAFTAR_IP, TerlaluSering, TokenTidakSah
from odoo.addons.stayloka.models.tv import KODE_PANJANG, ONLINE_DALAM

IP = '10.0.0.5'


@tagged('post_install', '-at_install', 'stayloka')
class TestTv(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        paket = cls.env['stayloka.paket'].create({'name': 'Paket D', 'kuota_tv': 2, 'durasi_bulan': 12})
        hari_ini = date.today()
        vals = {'paket_id': paket.id, 'kuota_tv': 2, 'tanggal_mulai': hari_ini - timedelta(days=10),
                'tanggal_berakhir': hari_ini + timedelta(days=200)}
        Properti = cls.env['stayloka.properti']
        cls.hotel_a = Properti.create(dict(vals, name='Hotel D A', kode='D-A'))
        cls.hotel_b = Properti.create(dict(vals, name='Hotel D B', kode='D-B'))
        (cls.hotel_a | cls.hotel_b).action_aktifkan()
        Kamar = cls.env['stayloka.kamar']
        cls.k101, cls.k102, cls.k103 = Kamar.create([{'properti_id': cls.hotel_a.id, 'nomor': n}
                                                     for n in ('101', '102', '103')])
        cls.kamar_b = Kamar.create({'properti_id': cls.hotel_b.id, 'nomor': '201'})
        cls.owner_a = cls._user('uji.d.owner.a', 'group_admin_properti', cls.hotel_a)
        cls.owner_b = cls._user('uji.d.owner.b', 'group_admin_properti', cls.hotel_b)
        cls.staf_a = cls._user('uji.d.staf.a', 'group_staf', cls.hotel_a)
        cls.pengelola = cls._user('uji.d.pengelola', 'group_pengelola')
        cls.api = cls.env['stayloka.api']

    @classmethod
    def _user(cls, login, peran, properti=None):
        return new_test_user(cls.env, login=login, groups='base.group_user,stayloka.%s' % peran,
                             stayloka_properti_id=properti.id if properti else False)

    def _daftar(self):
        return self.api.daftar({'device_id': 'abc123', 'model': 'Uji TV', 'versi_app': '0.1.0'}, IP)

    def _pasang(self, user, kode, kamar, properti=None, ganti=False):
        wizard = self.env['stayloka.pasang.tv'].with_user(user).create({
            'properti_id': (properti or kamar.properti_id).id, 'kode': kode, 'kamar_id': kamar.id, 'ganti': ganti})
        return wizard.action_pasang()

    def _tv(self, token):
        return self.env['stayloka.tv']._dari_token(token)

    # ── Alur utama ────────────────────────────────────────────────────────
    def test_tombol_pasang_di_daftar(self):
        """Tombol di kepala daftar mengirim id baris terpilih, boleh kosong: panggil seperti klien web."""
        tv = self.env['stayloka.tv'].with_user(self.owner_a)
        for ids in ([], [1, 2]):
            aksi = call_kw(tv, 'action_pasang_baru', [ids], {})
            self.assertEqual(aksi['res_model'], 'stayloka.pasang.tv')

    def test_daftar_lalu_pasang(self):
        hasil = self._daftar()
        self.assertEqual(len(hasil['kode_pasangan']), KODE_PANJANG)
        tv = self._tv(hasil['token'])
        self.assertEqual(tv.status_pasang, 'menunggu')
        self.assertNotIn(hasil['token'], tv.token_hash, 'token tidak disimpan apa adanya')
        self.assertEqual(self.api.status(hasil['token'], IP)['kode_pasangan'], hasil['kode_pasangan'])

        # Kode boleh diketik huruf kecil dan dengan spasi
        kode = hasil['kode_pasangan']
        self._pasang(self.owner_a, ' %s %s ' % (kode[:3].lower(), kode[3:]), self.k101)
        self.assertEqual(tv.status_pasang, 'terpasang')
        self.assertEqual(tv.kamar_id, self.k101)
        self.assertFalse(tv.kode_pasangan, 'kode tidak bisa dipakai lagi')
        self.assertEqual(tv.dipasang_oleh, self.owner_a)
        status = self.api.status(hasil['token'], IP, versi_app='0.2.0')
        self.assertEqual(status['status_pasang'], 'terpasang')
        self.assertEqual(status['kamar'], {'nomor': '101'})
        self.assertEqual(status['properti']['kode'], 'D-A')
        self.assertEqual(status['layanan'], 'aktif')
        self.assertEqual(tv.versi_app, '0.2.0')
        self.assertEqual(self.k101.tv_id, tv)
        self.assertEqual(self.hotel_a.jumlah_tv, 1)
        with self.assertRaisesRegex(UserError, 'tidak ditemukan atau sudah kedaluwarsa'):
            self._pasang(self.owner_a, kode, self.k102)

    def test_kode_kedaluwarsa_diganti(self):
        hasil = self._daftar()
        tv = self._tv(hasil['token'])
        tv.kode_berlaku = fields.Datetime.now() - timedelta(minutes=1)
        with self.assertRaisesRegex(UserError, 'kedaluwarsa'):
            self._pasang(self.owner_a, hasil['kode_pasangan'], self.k101)
        baru = self.api.status(hasil['token'], IP)['kode_pasangan']
        self.assertNotEqual(baru, hasil['kode_pasangan'])
        self._pasang(self.owner_a, baru, self.k101)
        self.assertEqual(tv.status_pasang, 'terpasang')

    def test_kuota_dan_ganti(self):
        tv1, tv2, tv3 = (self._daftar() for _ in range(3))
        self._pasang(self.owner_a, tv1['kode_pasangan'], self.k101)
        self._pasang(self.owner_a, tv2['kode_pasangan'], self.k102)
        with self.assertRaisesRegex(UserError, 'Kuota TV'):
            self._pasang(self.owner_a, tv3['kode_pasangan'], self.k103)
        # Kamar berisi TV: wajib centang ganti
        with self.assertRaisesRegex(UserError, 'sudah punya TV'):
            self._pasang(self.owner_a, tv3['kode_pasangan'], self.k101)
        # Ganti tidak menambah jumlah TV, jadi lolos kuota
        self._pasang(self.owner_a, tv3['kode_pasangan'], self.k101, ganti=True)
        self.assertEqual(self._tv(tv1['token']).status_pasang, 'dilepas')
        self.assertEqual(self.api.status(tv1['token'], IP), {'status_pasang': 'dilepas'})
        self.assertEqual(self.k101.tv_id, self._tv(tv3['token']))
        self.assertEqual(self.hotel_a._hitung_tv_terpasang(), 2)

    def test_lepas_dan_arsip_kamar(self):
        hasil = self._daftar()
        self._pasang(self.owner_a, hasil['kode_pasangan'], self.k101)
        tv = self._tv(hasil['token'])
        with self.assertRaisesRegex(UserError, 'Lepas TV-nya dulu'):
            self.k101.with_user(self.owner_a).active = False
        with self.assertRaises(AccessError):
            tv.with_user(self.staf_a).action_lepas()
        with self.assertRaises(AccessError):
            tv.with_user(self.owner_b).action_lepas()
        tv.with_user(self.owner_a).action_lepas()
        self.assertEqual(tv.status_pasang, 'dilepas')
        self.assertEqual(tv.dilepas_oleh, self.owner_a)
        self.assertEqual(self.k101.status_tv, 'tanpa')
        self.k101.with_user(self.owner_a).active = False

    # ── Hak akses ─────────────────────────────────────────────────────────
    def test_akses(self):
        menunggu = self._daftar()
        terpasang = self._daftar()
        self._pasang(self.pengelola, terpasang['kode_pasangan'], self.k101)
        tv = self._tv(terpasang['token'])
        # Staf dan owner melihat TV propertinya saja; TV yang menunggu hanya terlihat pengelola
        for user in (self.staf_a, self.owner_a):
            self.assertEqual(self.env['stayloka.tv'].with_user(user).search([]), tv)
        self.assertFalse(self.env['stayloka.tv'].with_user(self.owner_b).search([]))
        self.assertIn(self._tv(menunggu['token']),
                      self.env['stayloka.tv'].with_user(self.pengelola).search([]))
        # Hash token tidak bisa dibaca peran mana pun
        for user in (self.owner_a, self.pengelola):
            with self.assertRaises(AccessError):
                tv.with_user(user).read(['token_hash'])
        # Tidak ada tulis langsung
        with self.assertRaises(AccessError):
            tv.with_user(self.owner_a).write({'kamar_id': self.k102.id})
        with self.assertRaises(AccessError):
            self.env['stayloka.tv'].with_user(self.pengelola).create({'status_pasang': 'menunggu'})
        # Staf tidak bisa memasang; owner tidak bisa memasang ke properti lain
        with self.assertRaises(AccessError):
            self._pasang(self.staf_a, menunggu['kode_pasangan'], self.k102)
        with self.assertRaises(AccessError):
            self._pasang(self.owner_b, menunggu['kode_pasangan'], self.k102)
        with self.assertRaisesRegex(UserError, 'Kamar tidak ditemukan'):
            self._pasang(self.owner_b, menunggu['kode_pasangan'], self.k102, properti=self.hotel_b)
        self.assertEqual(self._tv(menunggu['token']).status_pasang, 'menunggu')

    def test_pasang_mengikuti_status_properti(self):
        hasil = self._daftar()
        self._pasang(self.owner_a, hasil['kode_pasangan'], self.k101)
        self.hotel_a.write({'tanggal_mulai': date.today() - timedelta(days=100),
                            'tanggal_berakhir': date.today() - timedelta(days=30)})
        self.hotel_a._sesuaikan_status()
        self.assertEqual(self.hotel_a.status, 'ditangguhkan')
        self.assertEqual(self.api.status(hasil['token'], IP)['layanan'], 'ditangguhkan')
        lain = self._daftar()
        with self.assertRaisesRegex(UserError, 'ditangguhkan'):
            self._pasang(self.owner_a, lain['kode_pasangan'], self.k102)

    # ── API dan berkala ───────────────────────────────────────────────────
    def test_token_dan_batas_daftar(self):
        for token in (None, '', 'salah', 'x' * 43):
            with self.assertRaises(TokenTidakSah):
                self.api.status(token, IP)
        with self.assertRaisesRegex(UserError, 'terlalu panjang'):
            self.api.daftar({'device_id': 'x' * 500}, IP)
        for _ in range(BATAS_DAFTAR_IP):
            self.api.daftar({}, '10.9.9.9')
        with self.assertRaises(TerlaluSering):
            self.api.daftar({}, '10.9.9.9')
        self.api.daftar({}, '10.9.9.10')

    def test_online_dan_bersihkan(self):
        hasil = self._daftar()
        self._pasang(self.owner_a, hasil['kode_pasangan'], self.k101)
        tv = self._tv(hasil['token'])
        Tv = self.env['stayloka.tv'].with_user(self.owner_a)
        self.assertTrue(tv.online)
        self.assertEqual(Tv.search([('online', '=', True)]), tv)
        self.assertEqual(self.k101.status_tv, 'online')
        tv.terakhir_terlihat = fields.Datetime.now() - ONLINE_DALAM - timedelta(minutes=1)
        self.assertFalse(tv.online)
        self.assertEqual(Tv.search([('online', '=', False)]), tv)
        self.k101.invalidate_recordset(['status_tv'])
        self.assertEqual(self.k101.status_tv, 'offline')

        lama = self._tv(self._daftar()['token'])
        baru = self._tv(self._daftar()['token'])
        lama.terakhir_terlihat = fields.Datetime.now() - timedelta(days=2)
        self.env['stayloka.tv']._cron_bersihkan()
        self.assertFalse(lama.exists())
        self.assertTrue(baru.exists())
        self.assertTrue(tv.exists(), 'TV terpasang tidak pernah dihapus')


@tagged('post_install', '-at_install', 'stayloka')
class TestTvHttp(HttpCase):
    """Jalur HTTP sesungguhnya: tanpa sesi, database lewat header."""

    def _kirim(self, metode, jalur, token=None, isian=None):
        kepala = {'X-Odoo-Database': self.env.cr.dbname, 'Content-Type': 'application/json'}
        if token:
            kepala['Authorization'] = 'Bearer %s' % token
        url = self.base_url() + '/stayloka/api/tv/' + jalur
        if metode == 'POST':
            return self.opener.post(url, data=json.dumps(isian or {}), headers=kepala, timeout=30)
        return self.opener.get(url, headers=kepala, timeout=30)

    def test_daftar_dan_status(self):
        jawab = self._kirim('POST', 'daftar', isian={'device_id': 'abc', 'model': 'Uji'})
        self.assertEqual(jawab.status_code, 200, jawab.text)
        self.assertEqual(jawab.headers.get('Cache-Control'), 'no-store')
        data = jawab.json()['data']
        self.assertEqual(len(data['kode_pasangan']), KODE_PANJANG)
        jawab = self._kirim('GET', 'status', token=data['token'])
        self.assertEqual(jawab.status_code, 200, jawab.text)
        self.assertEqual(jawab.json()['data']['status_pasang'], 'menunggu')

        jawab = self._kirim('GET', 'status', token='salah-' + 'x' * 30)
        self.assertEqual(jawab.status_code, 401)
        self.assertFalse(jawab.json()['ok'])
        jawab = self._kirim('GET', 'status')
        self.assertEqual(jawab.status_code, 401)
        # Isian bukan JSON objek
        url = self.base_url() + '/stayloka/api/tv/daftar'
        jawab = self.opener.post(url, data='[1, 2]', timeout=30,
                                 headers={'X-Odoo-Database': self.env.cr.dbname})
        self.assertEqual(jawab.status_code, 400)

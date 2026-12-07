"""Tahap F: /konfigurasi, /media, versi konten di TV, perintah muat_ulang, layanan ditangguhkan."""
import base64
import hashlib
import io
from datetime import date, timedelta

from PIL import Image

from odoo.exceptions import AccessError, MissingError, UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

IP = '10.0.0.9'


def png(warna):
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), warna).save(buf, 'PNG')
    return base64.b64encode(buf.getvalue())


class ApiDasar:

    @classmethod
    def _siapkan(cls):
        paket = cls.env['stayloka.paket'].create({'name': 'Paket F', 'kuota_tv': 5, 'durasi_bulan': 12})
        hari_ini = date.today()
        vals = {'paket_id': paket.id, 'kuota_tv': 5, 'tanggal_mulai': hari_ini - timedelta(days=10),
                'tanggal_berakhir': hari_ini + timedelta(days=200)}
        Properti = cls.env['stayloka.properti']
        cls.hotel_a = Properti.create(dict(vals, name='Hotel F A', kode='F-A'))
        cls.hotel_b = Properti.create(dict(vals, name='Hotel F B', kode='F-B'))
        (cls.hotel_a | cls.hotel_b).action_aktifkan()
        cls.kamar_a = cls.env['stayloka.kamar'].create({'properti_id': cls.hotel_a.id, 'nomor': '301'})
        cls.kamar_b = cls.env['stayloka.kamar'].create({'properti_id': cls.hotel_b.id, 'nomor': '401'})
        cls.owner_a = new_test_user(cls.env, login='uji.f.owner.a', groups='base.group_user,stayloka.group_admin_properti',
                                    stayloka_properti_id=cls.hotel_a.id)
        cls.staf_a = new_test_user(cls.env, login='uji.f.staf.a', groups='base.group_user,stayloka.group_staf',
                                   stayloka_properti_id=cls.hotel_a.id)
        cls.pengelola = new_test_user(cls.env, login='uji.f.pengelola',
                                      groups='base.group_user,stayloka.group_pengelola')
        cls.env['stayloka.kanal'].create({'properti_id': cls.hotel_a.id, 'nomor': 1, 'name': 'Berita',
                                          'sumber': 'hdmi', 'nilai': '1', 'logo': png('red')})
        cls.env['stayloka.kanal'].create({'properti_id': cls.hotel_b.id, 'nomor': 1, 'name': 'Milik B',
                                          'sumber': 'hdmi', 'nilai': '1', 'logo': png('blue')})
        cls.hotel_a.branding_ids.logo = png('green')
        cls.token_a = cls._tv(cls.kamar_a)
        cls.token_b = cls._tv(cls.kamar_b)

    @classmethod
    def _tv(cls, kamar):
        hasil = cls.env['stayloka.api'].daftar({}, IP)
        cls.env['stayloka.pasang.tv'].with_user(cls.pengelola).create({
            'properti_id': kamar.properti_id.id, 'kode': hasil['kode_pasangan'], 'kamar_id': kamar.id,
        }).action_pasang()
        return hasil['token']


@tagged('post_install', '-at_install', 'stayloka')
class TestApiF(ApiDasar, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()
        cls.api = cls.env['stayloka.api']

    def _terbit(self, properti=None, user=None):
        (properti or self.hotel_a).with_user(user or self.owner_a).action_terbitkan()

    def test_konfigurasi_berversi(self):
        hasil = self.api.konfigurasi(self.token_a)
        self.assertEqual((hasil['versi'], hasil['berubah'], hasil['konfigurasi']), (0, False, None),
                         'belum pernah terbit')
        self._terbit()
        hasil = self.api.konfigurasi(self.token_a, '0')
        self.assertEqual((hasil['versi'], hasil['berubah'], hasil['layanan']), (1, True, 'aktif'))
        konf = hasil['konfigurasi']
        self.assertEqual([k['nama'] for k in konf['kanal']], ['Berita'])
        logo = konf['kanal'][0]['logo']
        self.assertEqual(set(logo), {'sha1', 'url'}, 'rujukan internal tidak dikirim ke TV')
        self.assertEqual(logo['url'], '/stayloka/api/tv/media/%s' % logo['sha1'])
        self.assertNotIn('rujukan', str(konf))
        self.assertEqual(self.api.konfigurasi(self.token_a, 1)['berubah'], False)
        self.assertIsNone(self.api.konfigurasi(self.token_a, '1')['konfigurasi'])
        with self.assertRaisesRegex(UserError, 'harus angka'):
            self.api.konfigurasi(self.token_a, 'satu')

    def test_media_tetap_versi_terbit(self):
        self._terbit()
        konf = self.api.konfigurasi(self.token_a)['konfigurasi']
        sha1 = konf['branding']['logo']['sha1']
        isi, mimetype = self.api.media(self.token_a, sha1)
        self.assertEqual(hashlib.sha1(isi).hexdigest(), sha1)
        self.assertEqual(mimetype, 'image/png')
        # Logo diganti tetapi belum diterbitkan: TV tetap bisa mengunduh logo versi terbit
        self.hotel_a.branding_ids.with_user(self.owner_a).logo = png('yellow')
        self.assertEqual(hashlib.sha1(self.api.media(self.token_a, sha1)[0]).hexdigest(), sha1)
        # Gambar properti lain dan gambar yang belum terbit tidak bisa diambil
        self._terbit(self.hotel_b, self.pengelola)
        sha1_b = self.api.konfigurasi(self.token_b)['konfigurasi']['kanal'][0]['logo']['sha1']
        with self.assertRaises(MissingError):
            self.api.media(self.token_a, sha1_b)
        logo_baru = self.env['ir.attachment'].search([
            ('res_model', '=', 'stayloka.branding'), ('res_field', '=', 'logo'),
            ('res_id', '=', self.hotel_a.branding_ids.id)]).checksum
        with self.assertRaises(MissingError):
            self.api.media(self.token_a, logo_baru)
        for salah in ('../../etc', 'A' * 40, ''):
            with self.assertRaises(MissingError):
                self.api.media(self.token_a, salah)

    def test_layanan_ditangguhkan(self):
        self._terbit()
        sha1 = self.api.konfigurasi(self.token_a)['konfigurasi']['branding']['logo']['sha1']
        self.hotel_a.write({'tanggal_mulai': date.today() - timedelta(days=100),
                            'tanggal_berakhir': date.today() - timedelta(days=30)})
        self.hotel_a._sesuaikan_status()
        hasil = self.api.konfigurasi(self.token_a)
        self.assertEqual(hasil['layanan'], 'ditangguhkan')
        self.assertIsNone(hasil['konfigurasi'])
        self.assertEqual(hasil['properti']['kode'], 'F-A', 'TV masih bisa menampilkan nama properti')
        with self.assertRaises(AccessError):
            self.api.media(self.token_a, sha1)
        # Perintah tetap mengalir saat ditangguhkan (hapus data tamu tidak boleh tertahan)
        inap = self.env['stayloka.inap'].with_user(self.staf_a).create(
            {'kamar_id': self.kamar_a.id, 'nama_tamu': 'Tamu'})
        self.assertEqual(self.api.detak(self.token_a, IP, {})['layanan'], 'ditangguhkan')
        inap.with_user(self.staf_a).action_checkout()
        self.assertIn('hapus_tamu', [p['jenis'] for p in self.api.detak(self.token_a, IP, {})['perintah']])

    def test_tv_belum_terpasang_atau_dilepas(self):
        menunggu = self.api.daftar({}, IP)['token']
        with self.assertRaises(AccessError):
            self.api.konfigurasi(menunggu)
        tv = self.env['stayloka.tv']._dari_token(self.token_a)
        tv.with_user(self.owner_a).action_lepas()
        with self.assertRaises(AccessError):
            self.api.konfigurasi(self.token_a)
        with self.assertRaises(AccessError):
            self.api.media(self.token_a, 'a' * 40)

    def test_versi_konten_dan_muat_ulang(self):
        self._terbit()
        tv = self.env['stayloka.tv']._dari_token(self.token_a)
        self.api.detak(self.token_a, IP, {'versi_konten': 1})
        self.assertEqual(tv.versi_terpasang, 1)
        for salah in ('1', -1, True, 1.5):
            with self.assertRaisesRegex(UserError, 'versi_konten'):
                self.api.detak(self.token_a, IP, {'versi_konten': salah})

        with self.assertRaises(AccessError):
            tv.with_user(self.staf_a).action_muat_ulang()
        tv.with_user(self.owner_a).action_muat_ulang()
        tv.with_user(self.owner_a).action_muat_ulang()
        perintah = self.api.detak(self.token_a, IP, {})['perintah']
        self.assertEqual([p['jenis'] for p in perintah], ['muat_ulang'], 'permintaan ganda tidak menumpuk')
        self.api.lapor_perintah(self.token_a, perintah[0]['id'], {'berhasil': True})
        self.assertEqual(self.api.detak(self.token_a, IP, {})['perintah'], [])
        tv_b = self.env['stayloka.tv']._dari_token(self.token_b)
        with self.assertRaises(AccessError):
            tv_b.with_user(self.owner_a).action_muat_ulang()

    def test_salinan_media_idempoten(self):
        self._terbit()
        pub = self.hotel_a._publikasi_terakhir()
        Lampiran = self.env['ir.attachment']
        domain = [('res_model', '=', 'stayloka.publikasi'), ('res_id', '=', pub.id)]
        jumlah = Lampiran.search_count(domain)
        self.assertEqual(jumlah, 2, 'logo branding + logo kanal')
        self.env['stayloka.publikasi']._pastikan_media_semua()
        self.assertEqual(Lampiran.search_count(domain), jumlah)


@tagged('post_install', '-at_install', 'stayloka')
class TestApiFHttp(ApiDasar, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()

    def _get(self, jalur, token):
        return self.opener.get(self.base_url() + '/stayloka/api/tv/' + jalur, timeout=30, headers={
            'X-Odoo-Database': self.env.cr.dbname, 'Authorization': 'Bearer %s' % token})

    def test_konfigurasi_dan_media(self):
        self.hotel_a.with_user(self.owner_a).action_terbitkan()
        jawab = self._get('konfigurasi?versi=0', self.token_a)
        self.assertEqual(jawab.status_code, 200, jawab.text)
        data = jawab.json()['data']
        self.assertTrue(data['berubah'])
        logo = data['konfigurasi']['branding']['logo']
        jawab = self.opener.get(self.base_url() + logo['url'], timeout=30, headers={
            'X-Odoo-Database': self.env.cr.dbname, 'Authorization': 'Bearer %s' % self.token_a})
        self.assertEqual(jawab.status_code, 200)
        self.assertEqual(jawab.headers['Content-Type'], 'image/png')
        self.assertIn('immutable', jawab.headers['Cache-Control'])
        self.assertEqual(hashlib.sha1(jawab.content).hexdigest(), logo['sha1'])
        self.assertEqual(self._get('media/' + logo['sha1'], self.token_b).status_code, 404)
        self.assertEqual(self._get('media/' + logo['sha1'], 'salah-' + 'x' * 30).status_code, 401)
        self.assertEqual(self._get('konfigurasi?versi=%d' % data['versi'], self.token_a).json()['data']['berubah'],
                         False)

"""Tahap H: gladi alur bisnis 1-11 (CONTEXT.md bagian 2), satu properti baru dari nol.

Setiap langkah dijalankan oleh pelaku yang sesuai (pengelola, owner, staf lewat akun masing-masing, TV lewat
HTTP asli dengan token perangkat), bukan lewat sudo, supaya hak akses ikut teruji.
"""
import hashlib
import json
import secrets
from datetime import date, timedelta

from odoo.exceptions import AccessError
from odoo.tests import HttpCase, tagged

from .test_api_f import png


@tagged('post_install', '-at_install', 'stayloka')
class TestGladi(HttpCase):

    # ── Bantu: TV bicara lewat HTTP seperti aplikasi Flutter ──────────────
    def _tv(self, metode, jalur, token=None, isian=None):
        header = {'X-Odoo-Database': self.env.cr.dbname}
        if token:
            header['Authorization'] = 'Bearer %s' % token
        url = self.base_url() + jalur
        if metode == 'POST':
            header['Content-Type'] = 'application/json'
            return self.opener.post(url, data=json.dumps(isian or {}), headers=header, timeout=30)
        return self.opener.get(url, headers=header, timeout=30)

    def _api(self, metode, jalur, token=None, isian=None):
        jawab = self._tv(metode, '/stayloka/api/tv/' + jalur, token, isian)
        self.assertEqual(jawab.status_code, 200, '%s %s -> %s' % (metode, jalur, jawab.text))
        return jawab.json()['data']

    def _akun(self, pembuat, properti, peran, nama):
        """Buat akun lewat wizard seperti di layar; kata sandi acak, hanya hidup di dalam tes."""
        login = 'gladi.%s@demo.test' % nama.lower().replace(' ', '.')
        self.env['stayloka.buat.akun'].with_user(pembuat).create({
            'properti_id': properti.id, 'peran': peran, 'nama': nama, 'login': login,
            'kata_sandi': secrets.token_urlsafe(20)}).action_buat()
        return self.env['res.users'].search([('login', '=', login)])

    def test_gladi_alur_1_sampai_11(self):
        env = self.env
        pengelola = env['res.users'].search([('login', '=', 'admin')], limit=1)
        self.assertTrue(pengelola.has_group('stayloka.group_pengelola'))

        # 1. Pengelola: sepakat paket, survei TV, jaringan, dan siaran
        paket = env['stayloka.paket'].with_user(pengelola).create(
            {'name': 'Paket Gladi', 'kuota_tv': 2, 'durasi_bulan': 12, 'harga': 1000000})
        hari_ini = date.today()
        hotel = env['stayloka.properti'].with_user(pengelola).create({
            'kode': 'GLADI-1', 'name': 'Hotel Gladi', 'jenis': 'hotel', 'kota': 'Kota Gladi',
            'paket_id': paket.id, 'kuota_tv': 2, 'tanggal_mulai': hari_ini,
            'tanggal_berakhir': hari_ini + timedelta(days=365),
            'survei_jumlah_tv': 2, 'survei_tv': 'Android TV 43"', 'survei_jaringan': 'Wi-Fi mesh',
            'survei_siaran': 'IPTV'})
        self.assertEqual(hotel.status, 'draf')

        # 2. Pengelola: aktifkan (kuota TV + masa aktif), buat akun owner
        hotel.with_user(pengelola).action_aktifkan()
        self.assertEqual((hotel.status, hotel.kuota_tv), ('aktif', 2))
        owner = self._akun(pengelola, hotel, 'group_admin_properti', 'Owner Gladi')
        self.assertEqual(owner.stayloka_properti_id, hotel)

        # 3. Owner: atur branding dan buat akun staf
        hotel_o = hotel.with_user(owner)
        hotel_o.branding_ids.write({'warna_utama': '#102A43', 'warna_aksen': '#F0B429',
                                    'salam_sambutan': 'Selamat datang, {nama_tamu}', 'logo': png('green')})
        staf = self._akun(owner, hotel, 'group_staf', 'Staf Gladi')
        with self.assertRaises(AccessError, msg='owner tidak boleh membuat akun untuk properti lain / peran lain'):
            self._akun(owner, hotel, 'group_admin_properti', 'Owner Kedua')

        # 4. Owner: isi kamar, kanal, konten, lalu terbitkan
        kamar = env['stayloka.kamar'].with_user(owner).create({'properti_id': hotel.id, 'nomor': '101'})
        env['stayloka.kanal'].with_user(owner).create({
            'properti_id': hotel.id, 'nomor': 1, 'name': 'Info Hotel', 'sumber': 'aplikasi',
            'nilai': 'id.contoh.info', 'logo': png('red')})
        kategori = env['stayloka.konten.kategori'].with_user(owner).create(
            {'properti_id': hotel.id, 'name': 'Fasilitas'})
        env['stayloka.konten'].with_user(owner).create({
            'properti_id': hotel.id, 'kategori_id': kategori.id, 'judul': 'Kolam Renang',
            'isi': 'Buka 07.00-21.00', 'gambar': png('blue')})
        hotel_o.action_terbitkan()
        self.assertEqual(hotel.versi_terbit, 1)

        # 5. TV: aplikasi baru dipasang teknisi, menampilkan kode pasangan
        daftar = self._api('POST', 'daftar', isian={'device_id': 'gladi-tv-1', 'model': 'Uji TV', 'versi_app': '0.1.0'})
        token, kode = daftar['token'], daftar['kode_pasangan']
        self.assertEqual(self._api('GET', 'status', token)['status_pasang'], 'menunggu')

        # 6. Owner: memasukkan kode di Odoo, memilih kamar (staf tidak boleh)
        with self.assertRaises(AccessError):
            env['stayloka.pasang.tv'].with_user(staf).create(
                {'properti_id': hotel.id, 'kode': kode, 'kamar_id': kamar.id}).action_pasang()
        env['stayloka.pasang.tv'].with_user(owner).create(
            {'properti_id': hotel.id, 'kode': kode, 'kamar_id': kamar.id}).action_pasang()
        self.assertEqual(kamar.with_user(owner).status_tv, 'online')

        # 7. TV: tayang dengan tampilan milik hotel
        status = self._api('GET', 'status', token)
        self.assertEqual((status['status_pasang'], status['kamar']['nomor'], status['layanan']),
                         ('terpasang', '101', 'aktif'))
        konf = self._api('GET', 'konfigurasi?versi=0', token)
        self.assertTrue(konf['berubah'])
        isi = konf['konfigurasi']
        self.assertEqual(isi['branding']['warna_utama'], '#102A43')
        self.assertEqual([k['nama'] for k in isi['kanal']], ['Info Hotel'])
        self.assertEqual([k['judul'] for k in isi['konten']], ['Kolam Renang'])
        logo = isi['branding']['logo']
        berkas = self._tv('GET', logo['url'], token)
        self.assertEqual(berkas.status_code, 200)
        self.assertEqual(hashlib.sha1(berkas.content).hexdigest(), logo['sha1'])
        self.assertFalse(self._api('GET', 'konfigurasi?versi=%d' % konf['versi'], token)['berubah'])

        # 8. Staf front desk: check-in, isi nama tamu
        inap_o = env['stayloka.inap'].with_user(staf)
        tamu = inap_o.create({'kamar_id': kamar.id, 'nama_tamu': 'Budi Santoso'})
        self.assertEqual(kamar.with_user(staf).status_hunian, 'terisi')

        # 9. TV / tamu: tamu disambut (nama + salam dari branding)
        detak = self._api('POST', 'detak', token, {'versi_app': '0.1.0', 'versi_konten': konf['versi']})
        sambut = [p for p in detak['perintah'] if p['jenis'] == 'sambut']
        self.assertEqual(len(sambut), 1)
        self.assertEqual((sambut[0]['isi']['nama_tamu'], sambut[0]['isi']['kamar']), ('Budi Santoso', '101'))
        self.assertEqual(self._api('POST', 'perintah/%d/selesai' % sambut[0]['id'], token, {'berhasil': True})
                         ['status'], 'selesai')

        # 10. Staf: check-out di CMS
        tamu.action_checkout()
        self.assertEqual((tamu.status, tamu.status_hapus_tv), ('selesai', 'menunggu'))

        # 11. TV: hapus data tamu dan melapor
        hapus = [p for p in self._api('POST', 'detak', token)['perintah'] if p['jenis'] == 'hapus_tamu']
        self.assertEqual(len(hapus), 1)
        self._api('POST', 'perintah/%d/selesai' % hapus[0]['id'], token, {'berhasil': True})
        self.assertEqual(tamu.status_hapus_tv, 'berhasil')

        # 8-11 berulang untuk tamu berikutnya, kali ini TV gagal menghapus -> staf mengecek
        tamu2 = inap_o.create({'kamar_id': kamar.id, 'nama_tamu': 'Sari Dewi'})
        tamu2.action_checkout()
        hapus2 = [p for p in self._api('POST', 'detak', token)['perintah'] if p['jenis'] == 'hapus_tamu']
        self._api('POST', 'perintah/%d/selesai' % hapus2[0]['id'], token,
                  {'berhasil': False, 'pesan': 'Aplikasi tertutup'})
        self.assertTrue(tamu2.perlu_dicek)
        self.assertEqual(env['stayloka.kamar'].with_user(staf).search_count([('perlu_dicek', '=', True)]), 1)
        tamu2.with_user(staf).action_tandai_dicek()
        self.assertEqual((tamu2.status_hapus_tv, tamu2.perlu_dicek), ('dicek', False))
        inap_o.create({'kamar_id': kamar.id, 'nama_tamu': 'Tamu Ketiga'})  # kamar bisa dipakai lagi

        # Berkala: owner mengubah konten lalu terbit, TV mengikuti sendiri
        env['stayloka.konten'].with_user(owner).create({
            'properti_id': hotel.id, 'kategori_id': kategori.id, 'judul': 'Sarapan', 'isi': '06.30-10.30'})
        hotel_o.action_terbitkan()
        self.assertEqual(self._api('POST', 'detak', token, {'versi_konten': 1})['versi_terbit'], 2)
        konf2 = self._api('GET', 'konfigurasi?versi=1', token)
        self.assertTrue(konf2['berubah'])
        self.assertEqual(len(konf2['konfigurasi']['konten']), 2)

        # Berkala: pengelola memantau TV dan memperpanjang langganan
        dasbor = env['stayloka.dasbor'].with_user(pengelola).ambil_data(properti_id=hotel.id)
        kartu = {k['label']: k for b in dasbor['bagian'] for k in b['kartu']}
        self.assertEqual((kartu['TV Terpasang']['nilai'], kartu['TV Offline']['nilai']), (1, 0))
        self.assertEqual(kartu['Kamar Terisi']['nilai'], 1)
        akhir_lama = hotel.tanggal_berakhir
        env['stayloka.perpanjang'].with_user(pengelola).with_context(default_properti_id=hotel.id).create(
            {}).action_perpanjang()
        self.assertGreater(hotel.tanggal_berakhir, akhir_lama)
        self.assertEqual(len(hotel.langganan_ids), 2)

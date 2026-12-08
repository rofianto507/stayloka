"""Tahap E: check-in/check-out, perintah ke TV lewat /detak, laporan TV, dan tanda "Perlu dicek"."""
import json
from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.stayloka.models.inap import BATAS_LAPOR_HAPUS

IP = '10.0.0.7'


class FrontDeskDasar:

    @classmethod
    def _siapkan(cls):
        paket = cls.env['stayloka.paket'].create({'name': 'Paket E', 'kuota_tv': 5, 'durasi_bulan': 12})
        hari_ini = date.today()
        vals = {'paket_id': paket.id, 'kuota_tv': 5, 'tanggal_mulai': hari_ini - timedelta(days=10),
                'tanggal_berakhir': hari_ini + timedelta(days=200)}
        Properti = cls.env['stayloka.properti']
        cls.hotel_a = Properti.create(dict(vals, name='Hotel E A', kode='E-A'))
        cls.hotel_b = Properti.create(dict(vals, name='Hotel E B', kode='E-B'))
        (cls.hotel_a | cls.hotel_b).action_aktifkan()
        Kamar = cls.env['stayloka.kamar']
        cls.k101, cls.k102 = Kamar.create([{'properti_id': cls.hotel_a.id, 'nomor': n} for n in ('101', '102')])
        cls.kamar_b = Kamar.create({'properti_id': cls.hotel_b.id, 'nomor': '201'})
        cls.owner_a = cls._user('uji.e.owner.a', 'group_admin_properti', cls.hotel_a)
        cls.staf_a = cls._user('uji.e.staf.a', 'group_staf', cls.hotel_a)
        cls.staf_b = cls._user('uji.e.staf.b', 'group_staf', cls.hotel_b)
        cls.pengelola = cls._user('uji.e.pengelola', 'group_pengelola')
        cls.api = cls.env['stayloka.api']
        cls.token_a = cls._tv_terpasang(cls.k101)
        cls.token_b = cls._tv_terpasang(cls.kamar_b)

    @classmethod
    def _user(cls, login, peran, properti=None):
        return new_test_user(cls.env, login=login, groups='base.group_user,stayloka.%s' % peran,
                             stayloka_properti_id=properti.id if properti else False)

    @classmethod
    def _tv_terpasang(cls, kamar):
        hasil = cls.env['stayloka.api'].daftar({}, IP)
        cls.env['stayloka.pasang.tv'].with_user(cls.pengelola).create({
            'properti_id': kamar.properti_id.id, 'kode': hasil['kode_pasangan'], 'kamar_id': kamar.id,
        }).action_pasang()
        return hasil['token']


@tagged('post_install', '-at_install', 'stayloka')
class TestFrontDesk(FrontDeskDasar, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()

    def _checkin(self, kamar, nama='Budi Santoso', user=None):
        return self.env['stayloka.inap'].with_user(user or self.staf_a).create(
            {'kamar_id': kamar.id, 'nama_tamu': nama})

    def _detak(self, token=None):
        return self.api.detak(token or self.token_a, IP, {})

    def test_checkin_lewat_dialog(self):
        """Meniru tombol Check-in di Status Kamar: dialog dibuka dengan konteks aksinya lalu disimpan."""
        for user, kamar in ((self.staf_a, self.k101), (self.owner_a, self.k102)):
            aksi = kamar.with_user(user).action_checkin()
            Inap = self.env['stayloka.inap'].with_user(user).with_context(**aksi['context'])
            with Form(Inap, view=aksi['views'][0][0]) as dialog:
                dialog.nama_tamu = 'Budi Santoso'
            inap = dialog.record
            self.assertEqual((inap.kamar_id, inap.properti_id, inap.nama_tamu), (kamar, self.hotel_a, 'Budi Santoso'))

    def test_checkin_sambut_lalu_checkout_hapus(self):
        inap = self._checkin(self.k101, '  Budi Santoso ')
        self.assertEqual(inap.nama_tamu, 'Budi Santoso')
        self.assertEqual(inap.properti_id, self.hotel_a)
        self.assertEqual(self.k101.status_hunian, 'terisi')
        self.assertEqual(self.k101.nama_tamu, 'Budi Santoso')
        with self.assertRaisesRegex(UserError, 'masih ditempati'):
            self._checkin(self.k101, 'Tamu Kedua')

        perintah = self._detak()['perintah']
        self.assertEqual([p['jenis'] for p in perintah], ['sambut'])
        self.assertEqual(perintah[0]['isi']['nama_tamu'], 'Budi Santoso')
        self.assertEqual(perintah[0]['isi']['kamar'], '101')
        # Belum dilaporkan: tetap dikirim lagi pada detak berikutnya
        self.assertEqual([p['id'] for p in self._detak()['perintah']], [perintah[0]['id']])
        self.api.lapor_perintah(self.token_a, perintah[0]['id'], {'berhasil': True})
        self.assertEqual(self._detak()['perintah'], [])

        self.k101.with_user(self.staf_a).action_checkout()
        self.assertEqual(inap.status, 'selesai')
        self.assertEqual(inap.checkout_oleh, self.staf_a)
        self.assertEqual(inap.status_hapus_tv, 'menunggu')
        self.assertEqual(self.k101.status_hunian, 'kosong')
        hapus = self._detak()['perintah']
        self.assertEqual([p['jenis'] for p in hapus], ['hapus_tamu'])
        self.api.lapor_perintah(self.token_a, hapus[0]['id'], {'berhasil': True, 'pesan': 'ok'})
        self.assertEqual(inap.status_hapus_tv, 'berhasil')
        self.assertFalse(inap.perlu_dicek)
        # Laporan ulang tidak mengubah apa pun
        self.assertEqual(self.api.lapor_perintah(self.token_a, hapus[0]['id'], {'berhasil': False})['status'],
                         'selesai')
        self.assertEqual(inap.status_hapus_tv, 'berhasil')

    def test_checkout_lalu_checkin_lagi(self):
        # Satu transaksi: check-out lalu tamu baru di kamar yang sama (bug urutan flush saat data demo)
        lama = self._checkin(self.k101, 'Tamu Lama')
        lama.with_user(self.staf_a).action_checkout()
        baru = self._checkin(self.k101, 'Tamu Baru')
        self.assertEqual(self.k101.inap_aktif_id, baru)

    def test_checkout_sebelum_tv_menyambut(self):
        inap = self._checkin(self.k101)
        inap.with_user(self.staf_a).action_checkout()
        sambut = inap.perintah_ids.filtered(lambda p: p.jenis == 'sambut')
        self.assertEqual(sambut.status, 'batal', 'sambutan untuk tamu yang sudah pergi tidak dikirim')
        self.assertEqual([p['jenis'] for p in self._detak()['perintah']], ['hapus_tamu'])

    def test_perlu_dicek(self):
        inap = self._checkin(self.k101)
        inap.with_user(self.staf_a).action_checkout()
        hapus = self._detak()['perintah'][0]
        self.api.lapor_perintah(self.token_a, hapus['id'], {'berhasil': False, 'pesan': 'Penyimpanan penuh'})
        self.assertEqual(inap.status_hapus_tv, 'gagal')
        self.assertTrue(inap.perlu_dicek)
        self.assertTrue(self.k101.perlu_dicek)
        Inap = self.env['stayloka.inap'].with_user(self.staf_a)
        self.assertEqual(Inap.search([('perlu_dicek', '=', True)]), inap)
        self.assertEqual(self.env['stayloka.kamar'].with_user(self.staf_a).search([('perlu_dicek', '=', True)]),
                         self.k101)

        # Kirim ulang: perintah baru, yang lama ditutup
        self.k101.with_user(self.staf_a).action_kirim_ulang()
        self.assertEqual(inap.status_hapus_tv, 'menunggu')
        self.assertFalse(inap.perlu_dicek, 'baru dikirim, masih ditunggu')
        # TV tidak melapor sampai batas waktu
        inap.sudo().with_context(stayloka_ubah_inap=True).write(
            {'hapus_diminta': fields.Datetime.now() - BATAS_LAPOR_HAPUS - timedelta(minutes=1)})
        self.assertTrue(inap.perlu_dicek)
        self.assertEqual(Inap.search([('perlu_dicek', '=', True)]), inap)
        self.k101.with_user(self.staf_a).action_tandai_dicek()
        self.assertEqual(inap.status_hapus_tv, 'dicek')
        self.assertFalse(self.k101.perlu_dicek)
        self.assertFalse([p for p in self._detak()['perintah']], 'perintah yang ditandai dicek tidak dikirim')

    def test_kamar_tanpa_tv(self):
        inap = self._checkin(self.k102)
        self.assertFalse(inap.perintah_ids)
        inap.with_user(self.staf_a).action_checkout()
        self.assertEqual(inap.status_hapus_tv, 'tanpa_tv')
        self.assertFalse(inap.perlu_dicek)

    def test_ganti_tv_saat_ada_tamu(self):
        inap = self._checkin(self.k101)
        baru = self.api.daftar({}, IP)
        self.env['stayloka.pasang.tv'].with_user(self.owner_a).create({
            'properti_id': self.hotel_a.id, 'kode': baru['kode_pasangan'], 'kamar_id': self.k101.id,
            'ganti': True}).action_pasang()
        self.assertEqual(inap.perintah_ids.filtered(lambda p: p.tv_id.status_pasang == 'dilepas').status, 'batal')
        self.assertEqual([p['jenis'] for p in self._detak(baru['token'])['perintah']], ['sambut'])
        self.assertEqual(self._detak(), {'status_pasang': 'dilepas'})

    def test_akses(self):
        inap = self._checkin(self.k101, user=self.owner_a)
        # Staf properti lain tidak bisa check-in ke kamar A, tidak melihat tamu A
        with self.assertRaises(AccessError):
            self._checkin(self.k102, user=self.staf_b)
        # Kamar A yang terisi pun tidak boleh terungkap ("masih ditempati") ke staf properti lain
        with self.assertRaises(AccessError):
            self._checkin(self.k101, user=self.staf_b)
        self.assertFalse(self.env['stayloka.inap'].with_user(self.staf_b).search([]))
        with self.assertRaises(AccessError):
            inap.with_user(self.staf_b).action_checkout()
        # Pengelola hanya membaca
        self.assertIn(inap, self.env['stayloka.inap'].with_user(self.pengelola).search([]))
        with self.assertRaises(AccessError):
            self._checkin(self.k102, user=self.pengelola)
        with self.assertRaises(AccessError):
            inap.with_user(self.pengelola).action_checkout()
        # Status dan kamar tidak bisa diubah langsung; nama boleh diperbaiki selama menginap
        for vals in ({'status': 'selesai'}, {'kamar_id': self.k102.id}, {'status_hapus_tv': 'berhasil'}):
            with self.assertRaisesRegex(UserError, 'lewat tombol'):
                inap.with_user(self.staf_a).write(vals)
        inap.with_user(self.staf_a).nama_tamu = 'Budi S.'
        # Perintah hanya dibaca
        perintah = inap.perintah_ids
        with self.assertRaises(AccessError):
            perintah.with_user(self.owner_a).write({'status': 'selesai'})
        # TV lain tidak bisa melaporkan perintah TV A
        with self.assertRaises(MissingError):
            self.api.lapor_perintah(self.token_b, perintah.id, {'berhasil': True})
        with self.assertRaisesRegex(UserError, 'true atau false'):
            self.api.lapor_perintah(self.token_a, perintah.id, {'berhasil': 'ya'})
        self.assertEqual(perintah.status, 'antre')
        # Kamar berpenghuni tidak bisa diarsipkan
        self.k102.with_user(self.owner_a).active = False
        with self.assertRaisesRegex(UserError, 'Lepas TV|ditempati'):
            self.k101.with_user(self.owner_a).active = False

    def test_hunian_tersimpan_bisa_dikelompokkan(self):
        Kamar = self.env['stayloka.kamar'].with_user(self.staf_a)
        dom = [('properti_id', '=', self.staf_a.stayloka_properti_id.id)]
        jumlah = dict(Kamar._read_group(dom, ['status_hunian'], ['__count']))
        kamar = Kamar.search(dom + [('status_hunian', '=', 'kosong')], limit=1)
        tamu = self.env['stayloka.inap'].with_user(self.staf_a).create({'kamar_id': kamar.id, 'nama_tamu': 'Grup'})
        self.assertEqual(kamar.status_hunian, 'terisi')
        sesudah = dict(Kamar._read_group(dom, ['status_hunian'], ['__count']))
        self.assertEqual(sesudah['terisi'], jumlah.get('terisi', 0) + 1)
        tamu.action_checkout()
        self.assertEqual(kamar.status_hunian, 'kosong')

    def test_tampilan_status_kamar_per_peran(self):
        """Kanban dan daftar: nama properti hanya untuk pengelola, tombol front desk hanya untuk mitra."""
        aksi = self.env.ref('stayloka.action_stayloka_status_kamar')
        self.assertEqual(aksi.view_mode, 'kanban,list,graph,pivot,form')
        pandangan = [(v.view_id.id, v.view_mode) for v in aksi.view_ids]
        pengelola = new_test_user(self.env, login='uji.e.tampilan', groups='base.group_user,stayloka.group_pengelola')
        for user, ada_properti, ada_tombol in ((pengelola, True, False), (self.staf_a, False, True)):
            hasil = self.env['stayloka.kamar'].with_user(user).get_views(pandangan)['views']
            for jenis in ('graph', 'pivot'):
                self.assertEqual('name="properti_id"' in hasil[jenis]['arch'], ada_properti, '%s %s' % (user.login, jenis))
            self.assertEqual('action_checkin' in hasil['form']['arch'], ada_tombol, user.login)
            for jenis in ('kanban', 'list'):
                arch = hasil[jenis]['arch']
                self.assertEqual('name="properti_id"' in arch, ada_properti, '%s %s' % (user.login, jenis))
                self.assertEqual('action_checkin' in arch, ada_tombol, '%s %s' % (user.login, jenis))


@tagged('post_install', '-at_install', 'stayloka')
class TestFrontDeskHttp(FrontDeskDasar, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()

    def _kirim(self, jalur, token, isian=None):
        return self.opener.post(self.base_url() + '/stayloka/api/tv/' + jalur, data=json.dumps(isian or {}),
                                timeout=30, headers={'X-Odoo-Database': self.env.cr.dbname,
                                                     'Authorization': 'Bearer %s' % token,
                                                     'Content-Type': 'application/json'})

    def test_detak_dan_lapor(self):
        self.env['stayloka.inap'].with_user(self.staf_a).create({'kamar_id': self.k101.id, 'nama_tamu': 'Sari'})
        jawab = self._kirim('detak', self.token_a, {'versi_app': '0.3.0'})
        self.assertEqual(jawab.status_code, 200, jawab.text)
        data = jawab.json()['data']
        self.assertEqual(data['kamar'], {'nomor': '101'})
        self.assertEqual(data['perintah'][0]['isi']['nama_tamu'], 'Sari')
        id_perintah = data['perintah'][0]['id']
        jawab = self._kirim('perintah/%d/selesai' % id_perintah, self.token_b, {'berhasil': True})
        self.assertEqual(jawab.status_code, 404)
        jawab = self._kirim('perintah/%d/selesai' % id_perintah, self.token_a, {'berhasil': True})
        self.assertEqual(jawab.status_code, 200, jawab.text)
        self.assertEqual(jawab.json()['data']['status'], 'selesai')
        self.assertEqual(self._kirim('detak', self.token_a).json()['data']['perintah'], [])

"""Layanan kamar: daftar layanan, permintaan dari TV, proses oleh front desk, hak akses, dan check-out."""
from unittest.mock import patch

from odoo.exceptions import AccessError, MissingError, UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.stayloka.models.layanan import LAYANAN_BAWAAN

from .test_front_desk_e import IP, FrontDeskDasar


@tagged('post_install', '-at_install', 'stayloka')
class TestPermintaan(FrontDeskDasar, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()

    def _checkin(self, kamar=None, user=None):
        return self.env['stayloka.inap'].with_user(user or self.staf_a).create(
            {'kamar_id': (kamar or self.k101).id, 'nama_tamu': 'Budi Santoso'})

    def _layanan(self, properti=None, nama='Handuk tambahan'):
        return self.env['stayloka.layanan'].search(
            [('properti_id', '=', (properti or self.hotel_a).id), ('name', '=', nama)])

    def _minta(self, layanan=None, token=None):
        hasil = self.api.minta_layanan(token or self.token_a, {'layanan_id': (layanan or self._layanan()).id})
        return self.env['stayloka.permintaan'].browse(hasil['id'])

    def _di_tv(self):
        return self.api.detak(self.token_a, IP, {})['permintaan']

    # ── Daftar layanan ─────────────────────────────────────────────────────
    def test_properti_baru_mendapat_layanan_bawaan(self):
        layanan = self.env['stayloka.layanan'].search([('properti_id', '=', self.hotel_a.id)])
        self.assertEqual(layanan.mapped('name'), [nama for nama, _en in LAYANAN_BAWAAN])
        # Diarsipkan semua tidak diisi ulang saat upgrade
        layanan.active = False
        self.hotel_a._pastikan_layanan()
        self.assertEqual(self.env['stayloka.layanan'].with_context(active_test=False).search_count(
            [('properti_id', '=', self.hotel_a.id)]), len(LAYANAN_BAWAAN))

    def test_snapshot_hanya_memuat_layanan_aktif(self):
        handuk = self._layanan()
        isi = self.hotel_a._snapshot()['layanan_kamar']
        self.assertEqual(isi[0], {'id': handuk.id, 'nama': 'Handuk tambahan', 'nama_en': 'Extra towels',
                                  'ikon': 'handuk'})
        handuk.active = False
        self.assertNotIn(handuk.id, [l['id'] for l in self.hotel_a._snapshot()['layanan_kamar']])
        self.env['stayloka.layanan'].search([('properti_id', '=', self.hotel_a.id)]).active = False
        self.assertNotIn('layanan_kamar', self.hotel_a._snapshot())

    def test_owner_mengelola_staf_hanya_membaca(self):
        Layanan = self.env['stayloka.layanan']
        baru = Layanan.with_user(self.owner_a).create({'name': '  Bantal tambahan  '})
        self.assertEqual((baru.name, baru.properti_id), ('Bantal tambahan', self.hotel_a))
        self.assertEqual(self._layanan().with_user(self.staf_a).name, 'Handuk tambahan')
        with self.assertRaises(AccessError):
            Layanan.with_user(self.staf_a).create({'name': 'Setrika'})
        with self.assertRaises(AccessError):
            self._layanan(self.hotel_b).with_user(self.owner_a).write({'name': 'Diubah'})

    def test_ikon_ditebak_dari_nama_dan_boleh_diganti(self):
        layanan = self.env['stayloka.layanan'].search([('properti_id', '=', self.hotel_a.id)])
        self.assertEqual(layanan.mapped('ikon'), ['handuk', 'bersih', 'minum', 'telepon'])
        Layanan = self.env['stayloka.layanan'].with_user(self.owner_a)
        for nama, ikon in (('Bantal tambahan', 'bantal'), ('Kopi dan teh', 'kopi'), ('Servis AC', 'perbaikan'),
                           ('Payung', 'lainnya')):
            self.assertEqual(Layanan.create({'name': nama}).ikon, ikon, nama)
        pilihan = Layanan.create({'name': 'Cuci mobil', 'ikon': 'taksi'})
        self.assertEqual(pilihan.ikon, 'taksi')
        pilihan.name = 'Cuci kendaraan'
        self.assertEqual(pilihan.ikon, 'taksi', 'pilihan owner tidak ditimpa')

    def test_nama_terlalu_panjang(self):
        with self.assertRaisesRegex(UserError, 'paling panjang'):
            self.env['stayloka.layanan'].with_user(self.owner_a).create({'name': 'a' * 41})

    # ── Dari TV ────────────────────────────────────────────────────────────
    def test_minta_proses_selesai(self):
        inap = self._checkin()
        self.assertEqual(self._di_tv(), [])
        permintaan = self._minta()
        self.assertEqual((permintaan.name, permintaan.kamar_id, permintaan.inap_id, permintaan.status),
                         ('Handuk tambahan', self.k101, inap, 'baru'))
        self.assertEqual(self._di_tv(), [{'id': permintaan.id, 'layanan_id': self._layanan().id, 'status': 'baru'}])
        self.assertEqual(self.k101.permintaan_terbuka, 'Handuk tambahan')

        permintaan.with_user(self.staf_a).action_proses()
        self.assertEqual((permintaan.status, permintaan.diproses_oleh), ('diproses', self.staf_a))
        self.assertEqual(self._di_tv()[0]['status'], 'diproses')
        permintaan.with_user(self.owner_a).action_selesai()
        self.assertEqual((permintaan.status, permintaan.selesai_oleh), ('selesai', self.owner_a))
        self.assertEqual(self._di_tv()[0]['status'], 'selesai')
        self.assertFalse(self.k101.permintaan_terbuka)
        with self.assertRaises(UserError):
            permintaan.with_user(self.staf_a).action_selesai()

    def test_pemberitahuan_hanya_ke_staf_dan_owner_properti(self):
        self._checkin()
        terkirim = []
        with patch.object(self.env.registry['res.partner'], '_bus_send', autospec=True,
                          side_effect=lambda partner, jenis, isi, **kw: terkirim.append((partner.id, jenis, isi))):
            self._minta()
            self._minta()  # menekan ulang tidak membunyikan bel lagi
        bel = [(p, isi) for p, jenis, isi in terkirim if jenis == 'stayloka_permintaan']
        self.assertEqual(sorted(p for p, _isi in bel), sorted((self.staf_a | self.owner_a).partner_id.ids))
        self.assertEqual(bel[0][1], {'kamar': '101', 'nama': 'Handuk tambahan'})

    def test_minta_ulang_tidak_menggandakan(self):
        self._checkin()
        pertama = self._minta()
        self.assertEqual(self._minta(), pertama)
        self.assertNotEqual(self._minta(self._layanan(nama='Air minum')), pertama)
        pertama.with_user(self.staf_a).action_selesai()
        kedua = self._minta()
        self.assertNotEqual(kedua, pertama, 'sesudah selesai boleh meminta lagi')
        # TV hanya diberi yang terakhir per layanan
        self.assertEqual(len(self._di_tv()), 2)
        self.assertIn(kedua.id, [p['id'] for p in self._di_tv()])

    def test_kamar_kosong_ditolak(self):
        self.assertIsNone(self._di_tv())
        with self.assertRaisesRegex(UserError, 'belum check-in'):
            self._minta()

    def test_layanan_properti_lain_atau_nonaktif_ditolak(self):
        self._checkin()
        with self.assertRaises(MissingError):
            self._minta(self._layanan(self.hotel_b))
        handuk = self._layanan()
        handuk.active = False
        with self.assertRaises(MissingError):
            self._minta(handuk)

    def test_isian_salah(self):
        self._checkin()
        for isian in ({}, {'layanan_id': 'satu'}, {'layanan_id': True}, {'layanan_id': 0}):
            with self.assertRaisesRegex(UserError, 'layanan_id'):
                self.api.minta_layanan(self.token_a, isian)

    def test_layanan_ditangguhkan(self):
        self._checkin()
        self.hotel_a._ubah_status('ditangguhkan')
        with self.assertRaises(AccessError):
            self._minta()

    # ── Check-out ──────────────────────────────────────────────────────────
    def test_checkout_membatalkan_yang_belum_selesai(self):
        self._checkin()
        selesai = self._minta()
        selesai.with_user(self.staf_a).action_selesai()
        terbuka = self._minta(self._layanan(nama='Air minum'))
        self.k101.with_user(self.staf_a).action_checkout()
        self.assertEqual((selesai.status, terbuka.status), ('selesai', 'batal'))
        self.assertIsNone(self._di_tv())
        # Tamu berikutnya tidak melihat permintaan tamu sebelumnya
        self._checkin()
        self.assertEqual(self._di_tv(), [])

    # ── Chatter ────────────────────────────────────────────────────────────
    def _catat(self):
        """Perubahan status ditulis chatter menjelang commit."""
        self.env.flush_all()
        self.env.cr.precommit.run()

    def _isi_chatter(self, permintaan):
        return permintaan.sudo().message_ids.sorted('id')

    def test_chatter_mencatat_setiap_langkah(self):
        self._checkin()
        permintaan = self._minta()
        self._catat()
        pertama = self._isi_chatter(permintaan)
        self.assertEqual(len(pertama), 1)
        self.assertIn('Diminta tamu dari TV kamar 101', str(pertama.body))
        self.assertEqual(pertama.author_id, self.env.ref('base.partner_root'))

        permintaan.with_user(self.staf_a).action_proses()
        self._catat()
        permintaan.with_user(self.owner_a).action_selesai()
        self._catat()
        langkah = self._isi_chatter(permintaan)[1:]
        self.assertEqual([(m.author_id, m.tracking_value_ids.new_value_char) for m in langkah],
                         [(self.staf_a.partner_id, 'Diproses'), (self.owner_a.partner_id, 'Selesai')])

    def test_chatter_mencatat_batal_karena_checkout(self):
        self._checkin()
        permintaan = self._minta()
        self._catat()
        self.k101.with_user(self.staf_a).action_checkout()
        self._catat()
        self.assertTrue(any('check-out' in str(m.body) for m in self._isi_chatter(permintaan)))

    def test_staf_bisa_berkomentar_pengelola_tidak(self):
        self._checkin()
        permintaan = self._minta()
        permintaan.with_user(self.staf_a).message_post(body='Handuk diantar 10 menit lagi.')
        for user in (self.pengelola, self.staf_b):
            with self.assertRaises(AccessError):
                permintaan.with_user(user).message_post(body='Tidak boleh')

    # ── Hak akses ──────────────────────────────────────────────────────────
    def test_hak_akses_permintaan(self):
        self._checkin()
        permintaan = self._minta()
        with self.assertRaises(AccessError):
            permintaan.with_user(self.pengelola).action_proses()
        self.assertEqual(permintaan.with_user(self.pengelola).name, 'Handuk tambahan')
        with self.assertRaises(AccessError):
            permintaan.with_user(self.staf_b).action_proses()
        self.assertFalse(self.env['stayloka.permintaan'].with_user(self.staf_b).search(
            [('id', '=', permintaan.id)]))
        with self.assertRaises(UserError):
            permintaan.with_user(self.staf_a).write({'status': 'selesai'})
        with self.assertRaises(AccessError):
            permintaan.with_user(self.staf_a).unlink()
        self.assertEqual(permintaan.status, 'baru')

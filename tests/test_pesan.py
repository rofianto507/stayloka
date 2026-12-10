"""Pesan dari resepsionis ke TV tamu: pengiriman, tujuan, hak akses, kedaluwarsa, dan check-out."""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.stayloka.models.pesan import KEDALUWARSA, TEKS_MAKS

from .test_front_desk_e import IP, FrontDeskDasar


@tagged('post_install', '-at_install', 'stayloka')
class TestPesan(FrontDeskDasar, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()

    def _checkin(self, kamar, nama='Budi Santoso', user=None):
        return self.env['stayloka.inap'].with_user(user or self.staf_a).create(
            {'kamar_id': kamar.id, 'nama_tamu': nama})

    def _kirim(self, user=None, **nilai):
        return self.env['stayloka.pesan'].with_user(user or self.staf_a).create(
            dict({'tujuan': 'terisi', 'teks': 'Air mati pukul 10.00 sampai 12.00.'}, **nilai))

    def _detak(self, token=None):
        return self.api.detak(token or self.token_a, IP, {})

    def _pesan_di_tv(self, token=None):
        return [p for p in self._detak(token)['perintah'] if p['jenis'] == 'pesan']

    # ── Satu kamar ─────────────────────────────────────────────────────────
    def test_kirim_ke_satu_kamar(self):
        self._checkin(self.k101)
        pesan = self._kirim(tujuan='kamar', kamar_id=self.k101.id, teks='  Tamu menunggu di lobi.  ')
        self.assertEqual(pesan.teks, 'Tamu menunggu di lobi.')
        self.assertEqual(pesan.properti_id, self.hotel_a)
        perintah = pesan.perintah_ids
        self.assertEqual((len(perintah), perintah.jenis, perintah.tv_id), (1, 'pesan', self.k101.tv_id))
        self.assertEqual(perintah.status, 'antre')
        selisih = perintah.kedaluwarsa - fields.Datetime.now()
        self.assertTrue(KEDALUWARSA - timedelta(minutes=1) < selisih <= KEDALUWARSA)

        terkirim = self._pesan_di_tv()
        self.assertEqual(len(terkirim), 1)
        self.assertEqual(terkirim[0]['isi']['teks'], 'Tamu menunggu di lobi.')
        self.assertEqual(terkirim[0]['isi']['kamar'], '101')
        self.assertEqual(pesan.ringkasan, '0 dari 1 TV sudah menampilkan')
        self.api.lapor_perintah(self.token_a, terkirim[0]['id'], {'berhasil': True})
        pesan.invalidate_recordset()
        self.assertEqual(pesan.ringkasan, '1 dari 1 TV sudah menampilkan')
        self.assertFalse(self._pesan_di_tv())

    def test_kamar_kosong_atau_tanpa_tv_ditolak(self):
        with self.assertRaisesRegex(UserError, 'sedang kosong'):
            self._kirim(tujuan='kamar', kamar_id=self.k101.id)
        self._checkin(self.k102, 'Tamu Tanpa TV')
        with self.assertRaisesRegex(UserError, 'belum punya TV'):
            self._kirim(tujuan='kamar', kamar_id=self.k102.id)

    def test_satu_kamar_wajib_memilih_kamar(self):
        with self.assertRaisesRegex(UserError, 'Pilih kamarnya'):
            self._kirim(tujuan='kamar')

    # ── Semua kamar terisi ─────────────────────────────────────────────────
    def test_semua_kamar_terisi_hanya_yang_terisi_dan_punya_tv(self):
        self._checkin(self.k101)
        self._checkin(self.k102, 'Tamu Tanpa TV')
        pesan = self._kirim()
        self.assertEqual(pesan.perintah_ids.tv_id, self.k101.tv_id)
        self.assertEqual(len(self._pesan_di_tv()), 1)

    def test_tidak_ada_kamar_terisi(self):
        with self.assertRaisesRegex(UserError, 'Tidak ada kamar terisi'):
            self._kirim()

    def test_hanya_properti_sendiri(self):
        self._checkin(self.k101)
        self._checkin(self.kamar_b, 'Tamu B', user=self.staf_b)
        pesan = self._kirim(user=self.staf_b)
        self.assertEqual(pesan.properti_id, self.hotel_b)
        self.assertEqual(pesan.perintah_ids.tv_id, self.kamar_b.tv_id)
        self.assertFalse(self._pesan_di_tv(self.token_a), 'TV hotel A tidak ikut menerima')
        with self.assertRaises(AccessError):
            self._kirim(user=self.staf_b, tujuan='kamar', kamar_id=self.k101.id)

    # ── Hak akses ──────────────────────────────────────────────────────────
    def test_owner_boleh_kirim(self):
        self._checkin(self.k101)
        pesan = self._kirim(user=self.owner_a)
        self.assertEqual(pesan.properti_id, self.hotel_a)

    def test_pengelola_hanya_membaca(self):
        self._checkin(self.k101)
        pesan = self._kirim()
        with self.assertRaises(AccessError):
            self._kirim(user=self.pengelola)
        self.assertEqual(pesan.with_user(self.pengelola).teks, pesan.teks)

    def test_properti_lain_tidak_membaca(self):
        self._checkin(self.k101)
        pesan = self._kirim()
        self.assertFalse(self.env['stayloka.pesan'].with_user(self.staf_b).search([('id', '=', pesan.id)]))

    def test_pesan_tidak_bisa_diubah(self):
        self._checkin(self.k101)
        pesan = self._kirim()
        with self.assertRaises(UserError):
            pesan.with_user(self.staf_a).write({'teks': 'Diubah'})
        with self.assertRaises(AccessError):
            pesan.with_user(self.staf_a).unlink()

    def test_chatter_mencatat_dan_bisa_dikomentari(self):
        self._checkin(self.k101)
        pesan = self._kirim()
        catatan = pesan.sudo().message_ids.mapped('body')
        self.assertTrue(any('dikirim ke 1 TV' in str(b) and '101' in str(b) for b in catatan), catatan)
        # staf pengirim dan pengelola (hanya baca) bisa berkomentar; isi pesan tetap terkunci
        pesan.with_user(self.staf_a).message_post(body='TV sudah menampilkan.')
        pesan.with_user(self.pengelola).message_post(body='Dicek pengelola.')
        self.assertEqual(len(pesan.sudo().message_ids.filtered(lambda m: m.message_type == 'comment')), 2)
        with self.assertRaises(UserError):
            pesan.with_user(self.staf_a).write({'teks': 'Diubah'})
        # properti lain tidak bisa membaca maupun berkomentar
        with self.assertRaises(AccessError):
            pesan.with_user(self.staf_b).message_post(body='Mengintip')

    # ── Isi ────────────────────────────────────────────────────────────────
    def test_isi_pesan(self):
        self._checkin(self.k101)
        with self.assertRaisesRegex(UserError, 'Isi pesannya'):
            self._kirim(teks='   ')
        with self.assertRaisesRegex(UserError, 'terlalu panjang'):
            self._kirim(teks='a' * (TEKS_MAKS + 1))
        self.assertTrue(self._kirim(teks='a' * TEKS_MAKS))

    # ── Layanan properti ───────────────────────────────────────────────────
    def test_properti_ditangguhkan_tidak_bisa_kirim(self):
        self._checkin(self.k101)
        self.hotel_a._ubah_status('ditangguhkan')
        with self.assertRaisesRegex(UserError, 'ditangguhkan'):
            self._kirim()

    # ── Kedaluwarsa dan check-out ──────────────────────────────────────────
    def test_pesan_basi_tidak_dikirim_dan_dibatalkan(self):
        self._checkin(self.k101)
        pesan = self._kirim()
        pesan.perintah_ids.kedaluwarsa = fields.Datetime.now() - timedelta(minutes=1)
        self.assertFalse(self._pesan_di_tv())
        self.assertEqual(pesan.perintah_ids.status, 'batal')
        self.assertIn('Kedaluwarsa', pesan.perintah_ids.hasil)

    def test_cron_membatalkan_yang_basi(self):
        self._checkin(self.k101)
        basi = self._kirim()
        segar = self._kirim(teks='Masih berlaku.')
        basi.perintah_ids.kedaluwarsa = fields.Datetime.now() - timedelta(minutes=1)
        self.env['stayloka.tv.perintah']._batalkan_kedaluwarsa()
        self.assertEqual(basi.perintah_ids.status, 'batal')
        self.assertEqual(segar.perintah_ids.status, 'antre')

    def test_perintah_lain_tanpa_batas_tidak_tersentuh(self):
        inap = self._checkin(self.k101)
        sambut = inap.perintah_ids
        self.assertFalse(sambut.kedaluwarsa)
        self.env['stayloka.tv.perintah']._batalkan_kedaluwarsa()
        self.assertEqual(sambut.status, 'antre')

    def test_checkout_membatalkan_pesan_yang_belum_sampai(self):
        self._checkin(self.k101)
        pesan = self._kirim()
        self.k101.with_user(self.staf_a).action_checkout()
        self.assertEqual(pesan.perintah_ids.status, 'batal')
        self.assertFalse(self._pesan_di_tv())

    # ── Dialog di kartu kamar ──────────────────────────────────────────────
    def test_dialog_kartu_kamar(self):
        self._checkin(self.k101)
        aksi = self.k101.with_user(self.staf_a).action_kirim_pesan()
        Pesan = self.env['stayloka.pesan'].with_user(self.staf_a).with_context(**aksi['context'])
        with Form(Pesan, view=aksi['views'][0][0]) as dialog:
            dialog.teks = 'Selamat datang kembali.'
        pesan = dialog.record
        self.assertEqual((pesan.tujuan, pesan.kamar_id, pesan.properti_id), ('kamar', self.k101, self.hotel_a))
        self.assertEqual(len(pesan.perintah_ids), 1)

    def test_tombol_kartu_kamar_kosong_ditolak(self):
        with self.assertRaisesRegex(UserError, 'sedang kosong'):
            self.k101.with_user(self.staf_a).action_kirim_pesan()

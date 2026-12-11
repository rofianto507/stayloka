"""Cuaca BMKG di TV. Tes tidak menghubungi BMKG: jawabannya ditiru."""
from datetime import timedelta
from unittest.mock import patch

import requests

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged

from ..models.cuaca import FORMAT_WAKTU, KodeTidakDikenal, ikon_cuaca
from .test_front_desk_e import IP, FrontDeskDasar

KODE = '35.09.19.1001'


def hasil_bmkg(sekarang=None, suhu=26):
    sekarang = sekarang or fields.Datetime.now()
    return {'wilayah': 'Mangli, Kaliwates, Jember', 'prakiraan': [
        {'waktu': (sekarang + timedelta(hours=jam)).strftime(FORMAT_WAKTU), 'suhu': suhu + jam,
         'teks': 'Berawan', 'teks_en': 'Mostly Cloudy'}
        for jam in (1, 4, 7)]}


@tagged('post_install', '-at_install', 'stayloka')
class TestCuaca(FrontDeskDasar, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()
        # Cron tidak boleh ikut mengambil properti lain yang sudah ada di database
        cls.env['stayloka.branding'].search([('kode_wilayah', '!=', False)]).write({'kode_wilayah': False})
        cls.branding = cls.hotel_a.branding_ids[:1]

    def _bmkg(self, **kwargs):
        return patch.object(type(self.env['stayloka.branding']), '_unduh_bmkg', **kwargs)

    def _isi_kode(self, **kwargs):
        with self._bmkg(**(kwargs or {'return_value': hasil_bmkg()})):
            self.branding.with_user(self.owner_a).kode_wilayah = ' %s ' % KODE

    def _cuaca_di_tv(self):
        return self.api.detak(self.token_a, IP, {})['cuaca']

    def test_owner_isi_kode_lalu_sampai_ke_tv(self):
        self.assertIsNone(self._cuaca_di_tv())
        self._isi_kode()
        self.assertEqual(self.branding.kode_wilayah, KODE)
        self.assertEqual(self.branding.wilayah_cuaca, 'Mangli, Kaliwates, Jember')
        self.assertEqual(self.branding.cuaca_sekarang, '27° Berawan')
        cuaca = self._cuaca_di_tv()
        self.assertEqual((cuaca['suhu'], cuaca['teks'], cuaca['teks_en'], cuaca['ikon']),
                         (27, 'Berawan', 'Mostly Cloudy', 'berawan'))

    def test_tidak_ikut_snapshot(self):
        sebelum = self.hotel_a._snapshot()
        self._isi_kode()
        self.assertEqual(self.hotel_a._snapshot(), sebelum)

    def test_kode_salah_bentuk_atau_tidak_dikenal_ditolak(self):
        with self.assertRaisesRegex(ValidationError, 'berbentuk'), self._bmkg(return_value=None), self.cr.savepoint():
            self.branding.kode_wilayah = '3509191001'
        self.env.invalidate_all()
        with self.assertRaisesRegex(ValidationError, 'tidak dikenal'), self.cr.savepoint():
            self._isi_kode(side_effect=KodeTidakDikenal(KODE))

    def test_bmkg_tidak_terjangkau_tetap_tersimpan_lalu_diambil_cron(self):
        self._isi_kode(return_value=None)
        self.assertEqual(self.branding.kode_wilayah, KODE)
        self.assertIsNone(self._cuaca_di_tv())
        with self._bmkg(return_value=hasil_bmkg()):
            self.env['stayloka.branding']._cron_cuaca()
        self.assertEqual(self._cuaca_di_tv()['suhu'], 27)

    def test_cron_hanya_mengambil_yang_sudah_lama(self):
        self._isi_kode()
        with self._bmkg(return_value=hasil_bmkg()) as unduh:
            self.env['stayloka.branding']._cron_cuaca()
            unduh.assert_not_called()
            self.branding.sudo().cuaca_diambil = fields.Datetime.now() - timedelta(hours=3)
            self.env['stayloka.branding']._cron_cuaca()
            unduh.assert_called_once_with(KODE)

    def test_gagal_ambil_tidak_menghapus_data_lama(self):
        self._isi_kode()
        self.branding.sudo().cuaca_diambil = False
        with self._bmkg(return_value=None):
            self.env['stayloka.branding']._cron_cuaca()
        self.assertEqual(self._cuaca_di_tv()['suhu'], 27)

    def test_data_kedaluwarsa_tidak_ditampilkan(self):
        self._isi_kode(return_value=hasil_bmkg(fields.Datetime.now() - timedelta(days=4)))
        self.assertIsNone(self._cuaca_di_tv())

    def test_mengosongkan_kode_menghapus_cuaca(self):
        self._isi_kode()
        self.branding.with_user(self.owner_a).kode_wilayah = False
        self.assertFalse(self.branding.wilayah_cuaca)
        self.assertIsNone(self._cuaca_di_tv())

    def test_membaca_jawaban_bmkg(self):
        isi = {'lokasi': {'desa': 'Mangli', 'kecamatan': 'Kaliwates', 'kotkab': 'Jember'},
               'data': [{'cuaca': [[{'utc_datetime': '2026-12-11 10:00:00', 't': 25.6, 'weather_desc': 'Hujan Ringan',
                                     'weather_desc_en': 'Light Rain'}]]}]}
        jawaban = requests.Response()
        jawaban.status_code = 200
        with patch.object(requests, 'get', return_value=jawaban), patch.object(jawaban, 'json', return_value=isi):
            hasil = self.env['stayloka.branding']._unduh_bmkg(KODE)
        self.assertEqual(hasil['wilayah'], 'Mangli, Kaliwates, Jember')
        self.assertEqual(hasil['prakiraan'], [
            {'waktu': '2026-12-11 10:00:00', 'suhu': 26, 'teks': 'Hujan Ringan', 'teks_en': 'Light Rain'}])
        jawaban.status_code = 404
        with patch.object(requests, 'get', return_value=jawaban), self.assertRaises(KodeTidakDikenal):
            self.env['stayloka.branding']._unduh_bmkg(KODE)

    def test_ikon(self):
        for teks, ikon in (('Cerah', 'cerah'), ('Cerah Berawan', 'cerah_berawan'), ('Berawan Tebal', 'berawan'),
                           ('Hujan Ringan', 'hujan'), ('Hujan Petir', 'petir'), ('Udara Kabur', 'kabut')):
            self.assertEqual(ikon_cuaca(teks), ikon, teks)

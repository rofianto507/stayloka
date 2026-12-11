"""Cuaca di TV, dari data terbuka BMKG (https://data.bmkg.go.id/prakiraan-cuaca/). Sumbernya wajib
ditampilkan bersama datanya.

- Owner mengisi kode wilayah (desa/kelurahan) di Branding. Kode yang tidak dikenal BMKG ditolak.
- Odoo menyimpan prakiraan 3 hari (per 3 jam) dan memperbaruinya tiap 3 jam; TV tidak menghubungi BMKG.
- Yang dikirim ke TV adalah prakiraan yang jamnya paling dekat dengan sekarang. Bila data tersimpan
  sudah tidak mencakup jam ini, TV tidak menampilkan cuaca.
- Tidak ikut snapshot: berlaku tanpa Terbitkan ke TV.
"""
import logging
import re
from datetime import datetime, timedelta

import pytz
import requests

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .properti import STATUS_BOLEH_TERBIT

_logger = logging.getLogger(__name__)

ALAMAT_BMKG = 'https://api.bmkg.go.id/publik/prakiraan-cuaca'
# BMKG menolak (403) identitas bawaan pustaka requests
KEPALA_BMKG = {'User-Agent': 'weather-client/1.0'}
POLA_WILAYAH = re.compile(r'[0-9]{2}\.[0-9]{2}\.[0-9]{2}\.[0-9]{4}')
FORMAT_WAKTU = '%Y-%m-%d %H:%M:%S'
# Sedikit di bawah 3 jam, supaya cron tiap jam tidak menggesernya menjadi 4 jam
UMUR_SEGAR = timedelta(hours=2, minutes=55)
# Prakiraan per 3 jam: yang lebih jauh dari ini bukan lagi gambaran cuaca sekarang
JARAK_MAKS = timedelta(hours=3)
# BMKG membatasi 60 permintaan per menit
MAKS_SEKALI_JALAN = 50


class KodeTidakDikenal(Exception):
    pass


def ikon_cuaca(teks):
    """Kunci ikon untuk TV, dari keterangan BMKG berbahasa Indonesia."""
    teks = (teks or '').lower()
    for kata, ikon in (('petir', 'petir'), ('hujan', 'hujan'), ('kabut', 'kabut'), ('kabur', 'kabut'),
                       ('asap', 'kabut'), ('cerah berawan', 'cerah_berawan'), ('berawan', 'berawan'),
                       ('cerah', 'cerah')):
        if kata in teks:
            return ikon
    return 'berawan'


class Branding(models.Model):
    _inherit = 'stayloka.branding'

    kode_wilayah = fields.Char('Kode Wilayah BMKG',
                               help='Kode desa/kelurahan tempat properti, contoh 35.09.19.1001. Bila diisi, TV '
                                    'menampilkan cuaca. Berlaku tanpa perlu Terbitkan ke TV.')
    wilayah_cuaca = fields.Char('Wilayah', readonly=True, copy=False)
    cuaca_prakiraan = fields.Json('Prakiraan Cuaca', readonly=True, copy=False)
    cuaca_diambil = fields.Datetime('Cuaca Diperbarui', readonly=True, copy=False)
    cuaca_sekarang = fields.Char('Cuaca Sekarang', compute='_compute_cuaca_sekarang')

    @api.depends('cuaca_prakiraan', 'zona_waktu')
    def _compute_cuaca_sekarang(self):
        for rec in self:
            cuaca = rec._cuaca_tv()
            rec.cuaca_sekarang = '%d° %s' % (cuaca['suhu'], cuaca['teks']) if cuaca else False

    @api.constrains('kode_wilayah')
    def _check_kode_wilayah(self):
        for rec in self:
            if rec.kode_wilayah and not POLA_WILAYAH.fullmatch(rec.kode_wilayah):
                raise ValidationError('Kode wilayah BMKG berbentuk seperti 35.09.19.1001 (sampai desa/kelurahan).')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('kode_wilayah'):
                vals['kode_wilayah'] = vals['kode_wilayah'].strip()
        records = super().create(vals_list)
        records.filtered('kode_wilayah')._ganti_wilayah()
        return records

    def write(self, vals):
        if 'kode_wilayah' not in vals:
            return super().write(vals)
        kode = (vals['kode_wilayah'] or '').strip() or False
        berubah = self.filtered(lambda r: (r.kode_wilayah or False) != kode)
        res = super().write(dict(vals, kode_wilayah=kode))
        berubah._ganti_wilayah()
        return res

    def _ganti_wilayah(self):
        """Buang cuaca wilayah lama, lalu ambil yang baru. BMKG yang tidak terjangkau tidak menghalangi
        penyimpanan: cron mencobanya lagi."""
        self.sudo().write({'wilayah_cuaca': False, 'cuaca_prakiraan': False, 'cuaca_diambil': False})
        for rec in self.filtered('kode_wilayah'):
            try:
                rec._ambil_cuaca()
            except KodeTidakDikenal:
                raise ValidationError('Kode wilayah %s tidak dikenal BMKG.' % rec.kode_wilayah)

    @api.model
    def _unduh_bmkg(self, kode):
        """{'wilayah': str, 'prakiraan': [...]}, atau None bila BMKG sedang tidak bisa dipakai."""
        try:
            jawaban = requests.get(ALAMAT_BMKG, params={'adm4': kode}, headers=KEPALA_BMKG, timeout=10)
            if jawaban.status_code == 404:
                raise KodeTidakDikenal(kode)
            jawaban.raise_for_status()
            isi = jawaban.json()
            lokasi = isi['lokasi']
            prakiraan = [
                {'waktu': s['utc_datetime'], 'suhu': round(s['t']), 'teks': s['weather_desc'],
                 'teks_en': s['weather_desc_en']}
                for hari in isi['data'][0]['cuaca'] for s in hari
            ]
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as galat:
            _logger.warning('Cuaca BMKG untuk %s tidak bisa diambil: %s', kode, galat)
            return None
        wilayah = ', '.join(lokasi[k] for k in ('desa', 'kecamatan', 'kotkab') if lokasi.get(k))
        return {'wilayah': wilayah, 'prakiraan': prakiraan} if prakiraan else None

    def _ambil_cuaca(self):
        self.ensure_one()
        hasil = self._unduh_bmkg(self.kode_wilayah)
        if hasil is None:
            return False  # data lama tetap dipakai selama masih mencakup jam sekarang
        self.sudo().write({'wilayah_cuaca': hasil['wilayah'], 'cuaca_prakiraan': hasil['prakiraan'],
                           'cuaca_diambil': fields.Datetime.now()})
        return True

    @api.model
    def _cron_cuaca(self):
        calon = self.sudo().search(
            [('kode_wilayah', '!=', False), ('properti_id.status', 'in', STATUS_BOLEH_TERBIT),
             '|', ('cuaca_diambil', '=', False), ('cuaca_diambil', '<', fields.Datetime.now() - UMUR_SEGAR)],
            order='cuaca_diambil', limit=MAKS_SEKALI_JALAN)
        for rec in calon:
            try:
                rec._ambil_cuaca()
            except KodeTidakDikenal:
                _logger.warning('Kode wilayah %s (%s) tidak dikenal BMKG.', rec.kode_wilayah, rec.properti_id.name)

    def _cuaca_tv(self, sekarang=None):
        """Cuaca untuk jam ini, atau None."""
        if not self:
            return None
        self.ensure_one()
        sekarang = sekarang or fields.Datetime.now()
        prakiraan = self.sudo().cuaca_prakiraan or []
        jarak = lambda s: abs(datetime.strptime(s['waktu'], FORMAT_WAKTU) - sekarang)
        terdekat = min(prakiraan, key=jarak, default=None)
        if terdekat is None or jarak(terdekat) > JARAK_MAKS:
            return None
        zona = pytz.timezone(self.zona_waktu or 'Asia/Jakarta')
        jam = pytz.utc.localize(sekarang).astimezone(zona).hour
        return {'suhu': terdekat['suhu'], 'teks': terdekat['teks'], 'teks_en': terdekat['teks_en'],
                'ikon': ikon_cuaca(terdekat['teks']), 'malam': not 6 <= jam < 18}

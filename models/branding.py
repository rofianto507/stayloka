"""Branding properti yang tampil di TV kamar. Satu per properti, dibuat otomatis bersama properti.

Model terpisah dari properti supaya owner bisa mengubah branding tanpa punya hak tulis
di properti (paket, kuota, masa aktif, dan status tetap di tangan Pengelola Stayloka).
"""
import re
from string import Formatter

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .gambar import validasi_gambar

WARNA_UTAMA = '#17224D'   # Malam (brand kit)
WARNA_AKSEN = '#FF6B4A'   # Sambut (brand kit)
POLA_WARNA = re.compile(r'#[0-9A-Fa-f]{6}')
SALAM_BAWAAN = 'Selamat datang, {nama_tamu}'
ISIAN_SALAM = {'nama_tamu'}
BAHASA = [('id', 'Indonesia'), ('en', 'English')]
ZONA_WAKTU = [
    ('Asia/Jakarta', 'WIB (Asia/Jakarta)'),
    ('Asia/Makassar', 'WITA (Asia/Makassar)'),
    ('Asia/Jayapura', 'WIT (Asia/Jayapura)'),
]
FIELD_GAMBAR = ('logo', 'gambar_latar')


class Branding(models.Model):
    _name = 'stayloka.branding'
    _description = 'Branding Properti'
    _inherit = ['stayloka.data.properti']
    _rec_name = 'properti_id'

    logo = fields.Image('Logo', max_width=512, max_height=512)
    gambar_latar = fields.Image('Gambar Latar', max_width=1920, max_height=1080)
    warna_utama = fields.Char('Warna Utama', required=True, default=WARNA_UTAMA)
    warna_aksen = fields.Char('Warna Aksen', required=True, default=WARNA_AKSEN)
    salam_sambutan = fields.Char('Salam Sambutan', required=True, default=SALAM_BAWAAN,
                                 help='Gunakan {nama_tamu} untuk menyebut nama tamu.')
    bahasa = fields.Selection(BAHASA, string='Bahasa Tampilan', required=True, default='id')
    zona_waktu = fields.Selection(ZONA_WAKTU, string='Zona Waktu', required=True, default='Asia/Jakarta')
    wifi_nama = fields.Char('Nama Wi-Fi Tamu')
    wifi_sandi = fields.Char('Sandi Wi-Fi Tamu')

    _properti_unik = models.Constraint('unique(properti_id)', 'Setiap properti hanya punya satu branding.')

    @api.constrains('warna_utama', 'warna_aksen')
    def _check_warna(self):
        for rec in self:
            for warna in (rec.warna_utama, rec.warna_aksen):
                if not POLA_WARNA.fullmatch(warna or ''):
                    raise ValidationError('Warna "%s" harus berupa kode hex, contoh #17224D.' % (warna or ''))

    @api.constrains('salam_sambutan')
    def _check_salam(self):
        for rec in self:
            try:
                isian = {nama for _, nama, _, _ in Formatter().parse(rec.salam_sambutan or '') if nama is not None}
            except ValueError:
                isian = None
            if isian is None or isian - ISIAN_SALAM:
                raise ValidationError('Salam sambutan hanya boleh memakai isian {nama_tamu}. '
                                      'Contoh: Selamat datang, {nama_tamu}')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            validasi_gambar(vals, FIELD_GAMBAR)
        return super().create(vals_list)

    def write(self, vals):
        validasi_gambar(vals, FIELD_GAMBAR)
        return super().write(vals)

    @api.model
    def action_buka(self):
        """Menu Branding: owner langsung ke form branding propertinya, pengelola ke daftar."""
        aksi = {
            'type': 'ir.actions.act_window',
            'name': 'Branding',
            'res_model': self._name,
            'view_mode': 'list,form',
        }
        if not self.env.user.has_group('stayloka.group_pengelola'):
            milik = self.search([], limit=1)
            if milik:
                aksi.update(view_mode='form', views=[(False, 'form')], res_id=milik.id)
        return aksi

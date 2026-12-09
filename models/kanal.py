"""Kanal TV per properti. Sumbernya beragam; yang benar-benar bisa diputar ditentukan aplikasi TV
dan hasil uji perangkat (brand kit: "dukungan perangkat mengikuti hasil uji")."""
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .gambar import validasi_gambar

SUMBER = [
    ('iptv', 'IPTV / Streaming'),
    ('tuner', 'Tuner TV (antena/kabel)'),
    ('hdmi', 'HDMI'),
    ('aplikasi', 'Aplikasi Android'),
]
# sumber: (pola nilai, contoh untuk pesan galat). Tuner tidak ada di sini: TV hanya membuka
# aplikasi siaran bawaannya, jadi tidak ada alamat yang perlu diisi.
ATURAN_NILAI = {
    'iptv': (re.compile(r'(https?|udp|rtp|rtsp|rtmp)://\S+', re.I), 'udp://239.1.1.1:5000 atau https://contoh.id/kanal.m3u8'),
    'hdmi': (re.compile(r'[1-4]'), '1 sampai 4'),
    'aplikasi': (re.compile(r'[a-zA-Z]\w*(\.[a-zA-Z]\w*)+'), 'com.google.android.youtube.tv'),
}


class Kanal(models.Model):
    _name = 'stayloka.kanal'
    _description = 'Kanal TV'
    _inherit = ['stayloka.data.properti']
    _order = 'properti_id, nomor, id'

    nomor = fields.Integer('Nomor', required=True, compute='_compute_nomor', store=True, readonly=False,
                           precompute=True, help='Nomor urut kanal di TV.')
    name = fields.Char('Nama Kanal', required=True)
    logo = fields.Image('Logo', max_width=256, max_height=256)
    sumber = fields.Selection(SUMBER, string='Sumber', required=True, default='iptv')
    nilai = fields.Char('Alamat / Input',
                        help='IPTV: URL stream. HDMI: nomor input 1-4. Aplikasi: nama paket Android.')
    simpan_akun = fields.Boolean(
        'Menyimpan Akun Tamu', default=True,
        help='Hanya untuk aplikasi. Hilangkan tanda bila aplikasi ini tidak pernah menyimpan akun tamu, '
             'supaya check-out tidak ditandai "Perlu dicek" hanya karena aplikasi ini.')
    active = fields.Boolean('Aktif', default=True)

    _nomor_unik = models.Constraint('unique(properti_id, nomor)', 'Nomor kanal sudah dipakai di properti ini.')
    _nomor_positif = models.Constraint('CHECK(nomor >= 1)', 'Nomor kanal paling kecil 1.')

    @api.depends('properti_id')
    def _compute_nomor(self):
        """Kanal baru mendapat nomor sesudah yang terbesar di propertinya, termasuk yang diarsipkan."""
        terakhir = {}
        for rec in self:
            if rec._origin.nomor:
                rec.nomor = rec._origin.nomor
                continue
            properti = rec.properti_id._origin.id
            if properti not in terakhir:
                terakhir[properti] = self.with_context(active_test=False).search(
                    [('properti_id', '=', properti)], order='nomor desc', limit=1).nomor
            terakhir[properti] += 1
            rec.nomor = terakhir[properti]

    @api.onchange('sumber')
    def _onchange_sumber(self):
        if self.sumber == 'tuner':
            self.nilai = False  # kolomnya disembunyikan; jangan menyimpan sisa alamat

    @api.constrains('sumber', 'nilai')
    def _check_nilai(self):
        for rec in self:
            if rec.sumber == 'tuner':
                continue
            pola, contoh = ATURAN_NILAI[rec.sumber]
            if not pola.fullmatch((rec.nilai or '').strip()):
                raise ValidationError('%s: isian untuk sumber %s tidak sesuai. Contoh: %s'
                                      % (rec.name, dict(SUMBER)[rec.sumber], contoh))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            validasi_gambar(vals, ('logo',))
            if isinstance(vals.get('nilai'), str):
                vals['nilai'] = vals['nilai'].strip()
        return super().create(vals_list)

    def write(self, vals):
        validasi_gambar(vals, ('logo',))
        if isinstance(vals.get('nilai'), str):
            vals = dict(vals, nilai=vals['nilai'].strip())
        return super().write(vals)

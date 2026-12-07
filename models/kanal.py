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
# sumber: (pola nilai, contoh untuk pesan galat)
ATURAN_NILAI = {
    'iptv': (re.compile(r'(https?|udp|rtp|rtsp|rtmp)://\S+', re.I), 'udp://239.1.1.1:5000 atau https://contoh.id/kanal.m3u8'),
    'tuner': (re.compile(r'\S.{0,49}'), 'LCN 21 atau 474 MHz'),
    'hdmi': (re.compile(r'[1-4]'), '1 sampai 4'),
    'aplikasi': (re.compile(r'[a-zA-Z]\w*(\.[a-zA-Z]\w*)+'), 'com.google.android.youtube.tv'),
}


class Kanal(models.Model):
    _name = 'stayloka.kanal'
    _description = 'Kanal TV'
    _inherit = ['stayloka.data.properti']
    _order = 'properti_id, nomor, id'

    nomor = fields.Integer('Nomor', required=True, help='Nomor urut kanal di TV.')
    name = fields.Char('Nama Kanal', required=True)
    logo = fields.Image('Logo', max_width=256, max_height=256)
    sumber = fields.Selection(SUMBER, string='Sumber', required=True, default='iptv')
    nilai = fields.Char('Alamat / Input', required=True,
                        help='IPTV: URL stream. Tuner: nomor kanal atau frekuensi. HDMI: nomor input 1-4. '
                             'Aplikasi: nama paket Android.')
    active = fields.Boolean('Aktif', default=True)

    _nomor_unik = models.Constraint('unique(properti_id, nomor)', 'Nomor kanal sudah dipakai di properti ini.')
    _nomor_positif = models.Constraint('CHECK(nomor >= 1)', 'Nomor kanal paling kecil 1.')

    @api.constrains('sumber', 'nilai')
    def _check_nilai(self):
        for rec in self:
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

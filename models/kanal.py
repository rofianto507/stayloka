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
# Aplikasi yang sering dipasang di TV: kunci -> (nama, nama paket Android). Selain ini pakai "Lainnya".
# Nama paket yang dikirim ke TV tetap `nilai`, jadi API dan aplikasi TV tidak berubah.
APLIKASI = {
    'youtube': ('YouTube', 'com.google.android.youtube.tv'),
    'youtube_music': ('YouTube Music', 'com.google.android.youtube.tvmusic'),
    'netflix': ('Netflix', 'com.netflix.ninja'),
    'spotify': ('Spotify', 'com.spotify.tv.android'),
    'prime': ('Prime Video', 'com.amazon.amazonvideo.livingroom'),
    'disney': ('Disney+', 'com.disney.disneyplus'),
    'vidio': ('Vidio', 'com.vidio.android.tv'),
    'viu': ('Viu', 'com.vuclip.viu'),
    'apple_tv': ('Apple TV', 'com.apple.atve.androidtv.appletv'),
    'twitch': ('Twitch', 'tv.twitch.android.app'),
    'plex': ('Plex', 'com.plexapp.android'),
    'kodi': ('Kodi', 'org.xbmc.kodi'),
}
PILIHAN_APLIKASI = [(k, v[0]) for k, v in APLIKASI.items()] + [('lainnya', 'Lainnya (isi nama paket)')]
PAKET_KE_APLIKASI = {v[1]: k for k, v in APLIKASI.items()}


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
    aplikasi = fields.Selection(
        PILIHAN_APLIKASI, string='Aplikasi', compute='_compute_aplikasi', inverse='_inverse_aplikasi',
        readonly=False, help='Pilih aplikasinya; nama paket Android terisi sendiri. Pilih "Lainnya" '
                             'untuk aplikasi yang tidak ada di daftar.')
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

    @api.depends('nilai')
    def _compute_aplikasi(self):
        for rec in self:
            nilai = (rec.nilai or '').strip()
            rec.aplikasi = PAKET_KE_APLIKASI.get(nilai) or ('lainnya' if nilai else False)

    def _inverse_aplikasi(self):
        for rec in self:
            if rec.aplikasi in APLIKASI:
                rec.nilai = APLIKASI[rec.aplikasi][1]

    @api.onchange('aplikasi')
    def _onchange_aplikasi(self):
        if self.aplikasi in APLIKASI:
            self.nilai = APLIKASI[self.aplikasi][1]
            if not self.name:
                self.name = APLIKASI[self.aplikasi][0]

    @api.onchange('sumber')
    def _onchange_sumber(self):
        if self.sumber == 'tuner':
            self.nilai = False  # kolomnya disembunyikan; jangan menyimpan sisa alamat
        elif self.nilai and not ATURAN_NILAI[self.sumber][0].fullmatch(self.nilai.strip()):
            self.nilai = False  # sisa isian sumber lain (mis. URL) tidak cocok untuk sumber ini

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

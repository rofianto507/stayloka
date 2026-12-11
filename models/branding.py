"""Branding properti yang tampil di TV kamar. Satu per properti, dibuat otomatis bersama properti.

Model terpisah dari properti supaya owner bisa mengubah branding tanpa punya hak tulis
di properti (paket, kuota, masa aktif, dan status tetap di tangan Pengelola Stayloka).
"""
import re
import secrets
from string import Formatter

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .gambar import validasi_gambar, validasi_video

WARNA_UTAMA = '#17224D'   # Malam (brand kit)
WARNA_AKSEN = '#FF6B4A'   # Sambut (brand kit)
POLA_WARNA = re.compile(r'#[0-9A-Fa-f]{6}')
POLA_PIN = re.compile(r'[0-9]{4,8}')
SALAM_BAWAAN = 'Selamat datang, {nama_tamu}'
ISIAN_SALAM = {'nama_tamu'}
BAHASA = [('id', 'Indonesia'), ('en', 'English')]
ZONA_WAKTU = [
    ('Asia/Jakarta', 'WIB (Asia/Jakarta)'),
    ('Asia/Makassar', 'WITA (Asia/Makassar)'),
    ('Asia/Jayapura', 'WIT (Asia/Jayapura)'),
]
FIELD_GAMBAR = ('logo', 'gambar_latar')
FIELD_VIDEO = ('video_latar',)
JENIS_LATAR = [('gambar', 'Gambar'), ('video', 'Video')]
PANJANG_TEKS_BERJALAN = 300
MAKS_GAMBAR_TAMBAHAN = 4  # selain gambar pertama; lama tampil dan animasinya diatur aplikasi TV


class Branding(models.Model):
    _name = 'stayloka.branding'
    _description = 'Branding Properti'
    _inherit = ['stayloka.data.properti']
    _rec_name = 'properti_id'

    # Terisi awal dari alamat properti; sesudah itu milik owner (properti tidak bisa ditulis owner)
    alamat_tv = fields.Char('Alamat di TV', compute='_compute_alamat_tv', store=True, readonly=False,
                            help='Tampil di bawah nama properti pada layar TV. Kosongkan bila tidak ingin tampil.')
    logo = fields.Image('Logo', max_width=512, max_height=512)
    gambar_latar = fields.Image('Gambar Latar', max_width=1920, max_height=1080)
    slide_ids = fields.One2many('stayloka.branding.gambar', 'branding_id', string='Gambar Tambahan',
                                help='Bila diisi, TV menampilkan gambar latar bergantian sebagai slide. '
                                     'Paling banyak 4 selain gambar pertama.')
    jenis_latar = fields.Selection(JENIS_LATAR, string='Jenis Latar', required=True, default='gambar')
    video_latar = fields.Binary('Video Latar', attachment=True,
                                help='MP4 dengan kodek H.264, paling besar 25 MB. Disarankan 1080p, 10-30 detik, '
                                     'tanpa suara. Gambar latar tetap wajib sebagai cadangan.')
    video_nama = fields.Char('Nama Berkas Video')
    warna_utama = fields.Char('Warna Utama', required=True, default=WARNA_UTAMA)
    warna_aksen = fields.Char('Warna Aksen', required=True, default=WARNA_AKSEN)
    salam_sambutan = fields.Char('Salam Sambutan', required=True, default=SALAM_BAWAAN,
                                 help='Gunakan {nama_tamu} untuk menyebut nama tamu.')
    salam_sambutan_en = fields.Char('Salam Sambutan (Inggris)',
                                    help='Untuk tamu berbahasa Inggris. Bila kosong, salam biasa yang tampil.')
    teks_berjalan = fields.Char('Teks Berjalan',
                                help='Pengumuman yang berjalan di Beranda TV, misalnya jam sarapan. '
                                     'Kosongkan bila tidak ada.')
    teks_berjalan_en = fields.Char('Teks Berjalan (Inggris)',
                                   help='Untuk tamu berbahasa Inggris. Bila kosong, teks berjalan biasa yang tampil.')
    bahasa = fields.Selection(BAHASA, string='Bahasa Tampilan', required=True, default='id',
                              help='Bahasa bawaan TV. Saat check-in bisa dipilih lain untuk tiap tamu.')
    zona_waktu = fields.Selection(ZONA_WAKTU, string='Zona Waktu', required=True, default='Asia/Jakarta')
    jam_checkout = fields.Float('Jam Check-out', required=True, default=12.0,
                                help='Disebut dalam pengingat check-out di TV pada hari tamu pulang. '
                                     'Berlaku tanpa perlu Terbitkan ke TV.')
    wifi_nama = fields.Char('Nama Wi-Fi Tamu')
    wifi_sandi = fields.Char('Sandi Wi-Fi Tamu')
    # Dihitung per record, supaya properti lama pun mendapat PIN acak masing-masing saat upgrade
    pin_tv = fields.Char('PIN Setelan TV', compute='_compute_pin_tv', store=True, readonly=False, copy=False,
                         help='Diminta TV sebelum layar setelan server dibuka. 4 sampai 8 angka. '
                              'Berlaku tanpa perlu Terbitkan ke TV.')
    # Untuk peringatan dan tombol Terbitkan ke TV di halaman Branding
    status_properti = fields.Selection(related='properti_id.status', string='Status Properti')
    perlu_terbit = fields.Boolean(related='properti_id.perlu_terbit')

    _properti_unik = models.Constraint('unique(properti_id)', 'Setiap properti hanya punya satu branding.')

    @api.depends('properti_id')
    def _compute_alamat_tv(self):
        for rec in self:
            properti = rec.properti_id
            bagian = [b.strip(' ,') for b in (properti.alamat or '').splitlines()]
            kota = (properti.kota or '').strip()
            if kota and kota.lower() not in (properti.alamat or '').lower():
                bagian.append(kota)
            rec.alamat_tv = ', '.join(b for b in bagian if b) or False

    @api.depends('properti_id')
    def _compute_pin_tv(self):
        for rec in self:
            rec.pin_tv = rec.pin_tv or '%06d' % secrets.randbelow(10 ** 6)

    @api.constrains('jam_checkout')
    def _check_jam_checkout(self):
        for rec in self:
            if not 8 <= rec.jam_checkout < 24:
                raise ValidationError('Jam check-out harus antara 08.00 dan 23.59.')

    @api.constrains('pin_tv')
    def _check_pin(self):
        for rec in self:
            if not POLA_PIN.fullmatch(rec.pin_tv or ''):
                raise ValidationError('PIN setelan TV harus 4 sampai 8 angka.')

    @api.constrains('warna_utama', 'warna_aksen')
    def _check_warna(self):
        for rec in self:
            for warna in (rec.warna_utama, rec.warna_aksen):
                if not POLA_WARNA.fullmatch(warna or ''):
                    raise ValidationError('Warna "%s" harus berupa kode hex, contoh #17224D.' % (warna or ''))

    @api.constrains('jenis_latar', 'video_latar', 'gambar_latar')
    def _check_latar(self):
        for rec in self.with_context(bin_size=True):  # cukup tahu ada/tidaknya, tanpa memuat 25 MB
            if rec.jenis_latar == 'video' and not (rec.video_latar and rec.gambar_latar):
                raise ValidationError('Latar video membutuhkan berkas video dan gambar latar '
                                      '(gambar dipakai sebagai cadangan).')

    @api.constrains('teks_berjalan', 'teks_berjalan_en')
    def _check_teks_berjalan(self):
        for rec in self:
            if max(len(rec.teks_berjalan or ''), len(rec.teks_berjalan_en or '')) > PANJANG_TEKS_BERJALAN:
                raise ValidationError('Teks berjalan paling panjang %d karakter.' % PANJANG_TEKS_BERJALAN)

    @api.constrains('gambar_latar', 'slide_ids')
    def _check_slide(self):
        for rec in self.with_context(bin_size=True):
            if len(rec.slide_ids) > MAKS_GAMBAR_TAMBAHAN:
                raise ValidationError('Gambar latar paling banyak %d, termasuk gambar pertama.'
                                      % (MAKS_GAMBAR_TAMBAHAN + 1))
            if rec.slide_ids and not rec.gambar_latar:
                raise ValidationError('Isi gambar latar pertama sebelum menambah gambar tambahan.')

    @api.constrains('salam_sambutan', 'salam_sambutan_en')
    def _check_salam(self):
        for rec in self:
            for salam in (rec.salam_sambutan, rec.salam_sambutan_en):
                try:
                    isian = {nama for _, nama, _, _ in Formatter().parse(salam or '') if nama is not None}
                except ValueError:
                    isian = None
                if isian is None or isian - ISIAN_SALAM:
                    raise ValidationError('Salam sambutan hanya boleh memakai isian {nama_tamu}. '
                                          'Contoh: Selamat datang, {nama_tamu}')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            validasi_gambar(vals, FIELD_GAMBAR)
            validasi_video(vals, FIELD_VIDEO)
        return super().create(vals_list)

    def write(self, vals):
        validasi_gambar(vals, FIELD_GAMBAR)
        validasi_video(vals, FIELD_VIDEO)
        return super().write(vals)

    def action_terbitkan(self):
        # Wewenang dan status diperiksa oleh properti
        self.ensure_one()
        return self.properti_id.action_terbitkan()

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


class BrandingGambar(models.Model):
    """Gambar latar tambahan untuk slide di TV."""
    _name = 'stayloka.branding.gambar'
    _description = 'Gambar Latar Tambahan'
    _inherit = ['stayloka.data.properti']
    _order = 'urutan, id'

    branding_id = fields.Many2one('stayloka.branding', string='Branding', required=True, index=True,
                                  ondelete='cascade')
    # Selalu mengikuti branding-nya; tanpa isian bawaan supaya tidak menimpa properti branding
    properti_id = fields.Many2one(related='branding_id.properti_id', store=True, readonly=True, default=None,
                                  required=False)
    urutan = fields.Integer('Urutan', default=10)
    gambar = fields.Image('Gambar', required=True, max_width=1920, max_height=1080)

    @api.constrains('branding_id')
    def _check_branding(self):
        self.branding_id._check_slide()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            validasi_gambar(vals, ('gambar',))
        return super().create(vals_list)

    def write(self, vals):
        validasi_gambar(vals, ('gambar',))
        return super().write(vals)

    def unlink(self):
        self._cek_boleh_diubah()
        return super().unlink()

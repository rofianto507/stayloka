"""Konten info hotel yang tampil di TV: fasilitas, restoran, promo, wisata, dan sejenisnya.

Isi berupa teks biasa (bukan HTML) supaya aman dan mudah ditampilkan aplikasi TV.
Nama kategori, judul, dan isi boleh punya versi Inggris; bila kosong, TV memakai teks Indonesianya.
Masa tayang opsional; aplikasi TV menyaring berdasarkan tanggal.
"""
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .gambar import validasi_gambar

POLA_TAUTAN = re.compile(r'https?://\S+', re.I)
PANJANG_TAUTAN = 300  # makin panjang, makin rapat kode QR-nya dan makin sulit dipindai


class KontenKategori(models.Model):
    _name = 'stayloka.konten.kategori'
    _description = 'Kategori Konten'
    _inherit = ['stayloka.data.properti']
    _order = 'properti_id, sequence, name'

    name = fields.Char('Nama Kategori', required=True)
    nama_en = fields.Char('Nama (Inggris)')
    sequence = fields.Integer('Urutan', default=10)
    active = fields.Boolean('Aktif', default=True)
    konten_ids = fields.One2many('stayloka.konten', 'kategori_id', string='Konten')
    jumlah_konten = fields.Integer('Jumlah Konten', compute='_compute_jumlah_konten')

    _nama_unik = models.Constraint('unique(properti_id, name)', 'Nama kategori sudah dipakai di properti ini.')

    @api.depends('konten_ids')
    def _compute_jumlah_konten(self):
        for rec in self:
            rec.jumlah_konten = len(rec.konten_ids)


class Konten(models.Model):
    _name = 'stayloka.konten'
    _description = 'Konten Info'
    _inherit = ['stayloka.data.properti']
    _order = 'properti_id, kategori_id, sequence, id'
    _rec_name = 'judul'

    kategori_id = fields.Many2one('stayloka.konten.kategori', string='Kategori', required=True, index=True,
                                  ondelete='restrict', domain="[('properti_id', '=', properti_id)]")
    judul = fields.Char('Judul', required=True)
    gambar = fields.Image('Gambar', max_width=1280, max_height=720)
    isi = fields.Text('Isi')
    judul_en = fields.Char('Judul (Inggris)')
    isi_en = fields.Text('Isi (Inggris)')
    tautan = fields.Char('Tautan QR', help='Bila diisi, TV menampilkan kode QR ke alamat ini, misalnya '
                                          'WhatsApp resepsionis, menu restoran, atau peta lokasi.')
    sequence = fields.Integer('Urutan', default=10)
    tayang_mulai = fields.Date('Tayang Mulai')
    tayang_selesai = fields.Date('Tayang Sampai')
    active = fields.Boolean('Aktif', default=True)
    status_tayang = fields.Selection(
        [('tayang', 'Tayang'), ('terjadwal', 'Terjadwal'), ('berakhir', 'Berakhir')],
        string='Status Tayang', compute='_compute_status_tayang')

    @api.depends('tayang_mulai', 'tayang_selesai')
    @api.depends_context('tz')
    def _compute_status_tayang(self):
        hari_ini = fields.Date.context_today(self)
        for rec in self:
            if rec.tayang_mulai and rec.tayang_mulai > hari_ini:
                rec.status_tayang = 'terjadwal'
            elif rec.tayang_selesai and rec.tayang_selesai < hari_ini:
                rec.status_tayang = 'berakhir'
            else:
                rec.status_tayang = 'tayang'

    @api.constrains('kategori_id', 'properti_id')
    def _check_kategori_properti(self):
        for rec in self.sudo():
            if rec.kategori_id.properti_id != rec.properti_id:
                raise ValidationError('Kategori %s milik properti lain.' % rec.kategori_id.name)

    @api.constrains('tautan')
    def _check_tautan(self):
        for rec in self:
            if rec.tautan and not (POLA_TAUTAN.fullmatch(rec.tautan) and len(rec.tautan) <= PANJANG_TAUTAN):
                raise ValidationError('%s: tautan QR harus diawali http:// atau https://, tanpa spasi, '
                                      'paling panjang %d karakter. Contoh: https://wa.me/6281234567890'
                                      % (rec.judul, PANJANG_TAUTAN))

    @api.constrains('tayang_mulai', 'tayang_selesai')
    def _check_masa_tayang(self):
        for rec in self:
            if rec.tayang_mulai and rec.tayang_selesai and rec.tayang_selesai < rec.tayang_mulai:
                raise ValidationError('%s: tanggal tayang sampai tidak boleh sebelum tanggal mulai.' % rec.judul)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            validasi_gambar(vals, ('gambar',))
            if isinstance(vals.get('tautan'), str):
                vals['tautan'] = vals['tautan'].strip()
        return super().create(vals_list)

    def write(self, vals):
        validasi_gambar(vals, ('gambar',))
        if isinstance(vals.get('tautan'), str):
            vals = dict(vals, tautan=vals['tautan'].strip())
        return super().write(vals)

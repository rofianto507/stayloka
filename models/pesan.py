"""Pesan dari resepsionis ke TV tamu.

- Dibuat staf, owner, atau admin properti untuk satu kamar yang terisi, atau semua kamar terisi.
  Pengelola Stayloka hanya membaca. Tiap TV tujuan menerima satu perintah "pesan" lewat antrean yang sudah ada.
- Perintah memuat tamu yang sedang menginap, jadi check-out membatalkan pesan yang belum sampai.
- Pesan yang tidak diterima TV dalam KEDALUWARSA dibatalkan.
- Pesan tidak bisa diubah atau dihapus sesudah dikirim; riwayat tetap ada.
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from .properti import PESAN_TIDAK_TERBIT, STATUS_BOLEH_TERBIT

TEKS_MAKS = 300
KEDALUWARSA = timedelta(hours=12)
TUJUAN = [
    ('kamar', 'Satu kamar'),
    ('terisi', 'Semua kamar yang terisi'),
]


class Pesan(models.Model):
    _name = 'stayloka.pesan'
    _description = 'Pesan ke TV Tamu'
    _inherit = ['stayloka.data.properti', 'mail.thread']
    # Semua yang boleh membaca pesan boleh mengomentari (staf/owner tidak punya hak tulis pada pesan)
    _mail_post_access = 'read'
    _order = 'id desc'
    _rec_name = 'teks'

    tujuan = fields.Selection(TUJUAN, string='Tujuan', required=True, default='terisi')
    kamar_id = fields.Many2one('stayloka.kamar', string='Kamar', ondelete='restrict',
                               domain="[('properti_id', '=', properti_id)]")
    teks = fields.Text('Pesan', required=True)
    perintah_ids = fields.One2many('stayloka.tv.perintah', 'pesan_id', string='Pengiriman ke TV')
    jumlah_tv = fields.Integer('TV Tujuan', compute='_compute_ringkasan')
    jumlah_tampil = fields.Integer('Sudah Tampil', compute='_compute_ringkasan')
    ringkasan = fields.Char('Status', compute='_compute_ringkasan')

    @api.depends('perintah_ids.status')
    def _compute_ringkasan(self):
        for rec in self:
            semua = rec.sudo().perintah_ids
            tampil = len(semua.filtered(lambda p: p.status == 'selesai'))
            gagal = len(semua.filtered(lambda p: p.status == 'gagal'))
            batal = len(semua.filtered(lambda p: p.status == 'batal'))
            rec.jumlah_tv = len(semua)
            rec.jumlah_tampil = tampil
            teks = '%d dari %d TV sudah menampilkan' % (tampil, len(semua))
            if gagal:
                teks += ', %d gagal' % gagal
            if batal:
                teks += ', %d dibatalkan' % batal
            rec.ringkasan = teks

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            teks = (vals.get('teks') or '').strip()
            if not teks:
                raise UserError('Isi pesannya dulu.')
            if len(teks) > TEKS_MAKS:
                raise UserError('Pesan terlalu panjang (%d karakter). Paling banyak %d karakter.'
                                % (len(teks), TEKS_MAKS))
            vals['teks'] = teks
            if vals.get('tujuan', 'terisi') == 'kamar':
                kamar = self.env['stayloka.kamar'].browse(vals.get('kamar_id')).exists()
                if not kamar:
                    raise UserError('Pilih kamarnya.')
                # Dengan hak pengguna dulu: kamar properti lain tidak boleh terungkap
                kamar.check_access('read')
            else:
                vals['kamar_id'] = False
        records = super().create(vals_list)
        for rec in records:
            rec._kirim()
            rec._message_log(body=rec._catatan_kirim())
        return records

    def write(self, vals):
        if set(vals) <= {'message_main_attachment_id'}:  # tulisan teknis chatter
            return super().write(vals)
        raise UserError('Pesan yang sudah dikirim tidak bisa diubah.')

    def _catatan_kirim(self):
        self.ensure_one()
        perintah = self.sudo().perintah_ids
        kamar = ', '.join(sorted(perintah.mapped('tv_id.kamar_id.nomor')))
        return 'Pesan dikirim ke %d TV (kamar %s).' % (len(perintah), kamar)

    def _kirim(self):
        self.ensure_one()
        properti = self.properti_id.sudo()
        if properti.status not in STATUS_BOLEH_TERBIT:
            raise UserError(PESAN_TIDAK_TERBIT.get(properti.status, 'Layanan properti belum aktif.'))
        Kamar = self.env['stayloka.kamar'].sudo()
        if self.tujuan == 'kamar':
            kamar = self.kamar_id.sudo()
            if kamar.properti_id != properti:
                raise UserError('Kamar tidak ditemukan.')
            if not kamar.inap_aktif_id:
                raise UserError('Kamar %s sedang kosong, jadi tidak ada tamu yang menerima pesan.' % kamar.nomor)
            if not kamar.tv_id:
                raise UserError('Kamar %s belum punya TV terpasang.' % kamar.nomor)
            tujuan = kamar
        else:
            tujuan = Kamar.search([('properti_id', '=', properti.id)]).filtered(
                lambda k: k.inap_aktif_id and k.tv_id)
            if not tujuan:
                raise UserError('Tidak ada kamar terisi yang punya TV terpasang.')
        batas = fields.Datetime.now() + KEDALUWARSA
        for kamar in tujuan:
            # inap_id memasang pesan pada tamu yang sedang menginap: check-out membatalkan yang belum sampai
            self.env['stayloka.tv.perintah']._buat(
                kamar.tv_id, 'pesan', kamar.inap_aktif_id,
                {'pesan_id': self.id, 'teks': self.teks, 'kamar': kamar.nomor},
                pesan=self, kedaluwarsa=batas)

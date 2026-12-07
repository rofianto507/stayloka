"""Tamu menginap: check-in dan check-out oleh front desk (tahap E).

- Check-in: nama tamu + kamar. Bila kamar punya TV, TV menerima perintah "sambut".
- Check-out: TV menerima perintah "hapus_tamu" dan harus melapor. Bila gagal, atau tidak melapor dalam
  BATAS_LAPOR_HAPUS, kamar ditandai "Perlu dicek" supaya staf memeriksa TV-nya.
- Satu kamar hanya satu tamu menginap. Data yang tercatat hanya nama tamu.
- Status hanya berubah lewat tombol. Sesudah check-in, yang bisa diubah langsung hanya nama tamu.
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

BATAS_LAPOR_HAPUS = timedelta(minutes=10)
STATUS_INAP = [('menginap', 'Menginap'), ('selesai', 'Sudah Check-out')]
STATUS_HAPUS_TV = [
    ('tanpa_tv', 'Kamar Tanpa TV'),
    ('menunggu', 'Menunggu Laporan TV'),
    ('berhasil', 'Terhapus di TV'),
    ('gagal', 'Gagal Dihapus'),
    ('dicek', 'Sudah Dicek Staf'),
]
KONTEKS_UBAH = 'stayloka_ubah_inap'
BOLEH_DIUBAH = {'nama_tamu'}


class Inap(models.Model):
    _name = 'stayloka.inap'
    _description = 'Tamu Menginap'
    _inherit = ['stayloka.data.properti']
    _order = 'waktu_checkin desc, id desc'

    kamar_id = fields.Many2one('stayloka.kamar', string='Kamar', required=True, index=True, ondelete='restrict',
                               domain="[('properti_id', '=', properti_id)]")
    nama_tamu = fields.Char('Nama Tamu', required=True)
    waktu_checkin = fields.Datetime('Check-in', required=True, readonly=True, default=fields.Datetime.now)
    waktu_checkout = fields.Datetime('Check-out', readonly=True)
    status = fields.Selection(STATUS_INAP, string='Status', required=True, default='menginap', readonly=True,
                              index=True)
    checkout_oleh = fields.Many2one('res.users', string='Check-out Oleh', readonly=True, ondelete='set null')
    status_hapus_tv = fields.Selection(STATUS_HAPUS_TV, string='Data Tamu di TV', readonly=True)
    hapus_diminta = fields.Datetime('Hapus Diminta', readonly=True)
    perlu_dicek = fields.Boolean('Perlu Dicek', compute='_compute_perlu_dicek', search='_search_perlu_dicek')
    perintah_ids = fields.One2many('stayloka.tv.perintah', 'inap_id', string='Perintah ke TV')

    _satu_tamu_per_kamar = models.UniqueIndex("(kamar_id) WHERE status = 'menginap'",
                                              'Kamar ini masih ditempati tamu lain. Check-out dulu.')

    @api.depends('nama_tamu', 'kamar_id')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s (kamar %s)' % (rec.nama_tamu or '', rec.kamar_id.nomor or '-')

    @api.depends('status_hapus_tv', 'hapus_diminta')
    def _compute_perlu_dicek(self):
        batas = fields.Datetime.now() - BATAS_LAPOR_HAPUS
        for rec in self:
            rec.perlu_dicek = rec.status_hapus_tv == 'gagal' or (
                rec.status_hapus_tv == 'menunggu' and bool(rec.hapus_diminta) and rec.hapus_diminta < batas)

    def _search_perlu_dicek(self, operator, value):
        if operator != 'in':
            return NotImplemented
        batas = fields.Datetime.now() - BATAS_LAPOR_HAPUS
        return ['|', ('status_hapus_tv', '=', 'gagal'),
                '&', ('status_hapus_tv', '=', 'menunggu'), ('hapus_diminta', '<', batas)]

    # ── Check-in ──────────────────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        # Check-out yang baru terjadi di transaksi ini harus sudah tertulis, supaya indeks unik
        # "satu tamu per kamar" tidak menolak tamu baru di kamar yang sama (urutan flush ORM)
        self.flush_model(['status'])
        for vals in vals_list:
            for kunci in ('status', 'waktu_checkout', 'status_hapus_tv', 'hapus_diminta', 'checkout_oleh'):
                vals.pop(kunci, None)
            vals['waktu_checkin'] = fields.Datetime.now()
            kamar = self.env['stayloka.kamar'].browse(vals.get('kamar_id')).exists()
            if not kamar:
                raise UserError('Kamar tidak ditemukan.')
            # Dengan hak pengguna dulu: kamar properti lain tidak boleh terungkap terisi atau tidak
            kamar.check_access('read')
            kamar = kamar.sudo()
            if not kamar.active:
                raise UserError('Kamar tidak ditemukan.')
            if kamar.inap_aktif_id:
                raise UserError('Kamar %s masih ditempati tamu lain. Check-out dulu.' % kamar.nomor)
            # Properti mengikuti kamar; rule pembuat diperiksa mixin sesudah create
            vals['properti_id'] = kamar.properti_id.id
            if isinstance(vals.get('nama_tamu'), str):
                vals['nama_tamu'] = vals['nama_tamu'].strip()
            if not vals.get('nama_tamu'):
                raise UserError('Isi nama tamu.')
        records = super().create(vals_list)
        for rec in records:
            tv = rec.kamar_id.sudo().tv_id
            if tv:
                rec._kirim_sambut(tv)
        return records

    def _kirim_sambut(self, tv):
        self.ensure_one()
        self.env['stayloka.tv.perintah']._buat(tv, 'sambut', self, {
            'inap_id': self.id, 'nama_tamu': self.nama_tamu, 'kamar': self.kamar_id.nomor})

    def write(self, vals):
        if not self.env.context.get(KONTEKS_UBAH) and not set(vals) <= BOLEH_DIUBAH:
            raise UserError('Data menginap hanya bisa diubah lewat tombol Check-in dan Check-out.')
        if 'nama_tamu' in vals:
            if self.filtered(lambda r: r.status != 'menginap'):
                raise UserError('Tamu yang sudah check-out tidak bisa diubah.')
            nama = (vals['nama_tamu'] or '').strip()
            if not nama:
                raise UserError('Isi nama tamu.')
            vals = dict(vals, nama_tamu=nama)
        return super().write(vals)

    def _ubah(self, vals):
        # Hak tulis diperiksa dengan akun pemanggil (staf/owner propertinya); lalu ditulis lewat konteks
        self.check_access('write')
        self.with_context(**{KONTEKS_UBAH: True}).write(vals)

    # ── Check-out dan laporan TV ──────────────────────────────────────────
    def _minta_hapus(self):
        """Batalkan perintah lama yang belum selesai, lalu kirim hapus_tamu ke TV kamar (bila ada)."""
        sekarang = fields.Datetime.now()
        for rec in self:
            rec.perintah_ids._batalkan()
            tv = rec.kamar_id.sudo().tv_id
            if tv:
                self.env['stayloka.tv.perintah']._buat(tv, 'hapus_tamu', rec, {'inap_id': rec.id})
                rec._ubah({'status_hapus_tv': 'menunggu', 'hapus_diminta': sekarang})
            else:
                rec._ubah({'status_hapus_tv': 'tanpa_tv', 'hapus_diminta': False})

    def action_checkout(self):
        for rec in self:
            if rec.status != 'menginap':
                raise UserError('%s sudah check-out.' % rec.display_name)
        self._ubah({'status': 'selesai', 'waktu_checkout': fields.Datetime.now(), 'checkout_oleh': self.env.uid})
        self._minta_hapus()

    def action_kirim_ulang(self):
        for rec in self:
            if rec.status != 'selesai' or rec.status_hapus_tv not in ('menunggu', 'gagal'):
                raise UserError('Perintah hapus hanya bisa dikirim ulang untuk tamu yang sudah check-out '
                                'dan belum terhapus di TV.')
        self._minta_hapus()

    def action_tandai_dicek(self):
        for rec in self:
            if rec.status != 'selesai' or rec.status_hapus_tv not in ('menunggu', 'gagal'):
                raise UserError('Hanya tamu yang data TV-nya belum terhapus yang bisa ditandai sudah dicek.')
        self.perintah_ids._batalkan()
        self._ubah({'status_hapus_tv': 'dicek'})

    def _terima_laporan(self, perintah, berhasil):
        """Laporan TV atas perintah hapus_tamu terakhir (dipanggil API dengan sudo)."""
        self.ensure_one()
        if perintah.jenis == 'hapus_tamu' and self.status_hapus_tv == 'menunggu':
            self.with_context(**{KONTEKS_UBAH: True}).write(
                {'status_hapus_tv': 'berhasil' if berhasil else 'gagal'})

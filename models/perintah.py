"""Antrean perintah ke TV (tahap E, muat_ulang tahap F).

- Dibuat oleh check-in (sambut), check-out (hapus_tamu), dan tombol Muat Ulang TV (muat_ulang),
  selalu lewat sudo sesudah pemeriksaan wewenang.
- TV mengambil perintah lewat /detak (antre -> terkirim) dan melaporkan hasilnya lewat
  /perintah/<id>/selesai (selesai/gagal). TV harus bisa menerima perintah yang sama lebih dari sekali:
  perintah terkirim tetap dikirim ulang sampai dilaporkan.
- Semua peran hanya membaca. Tidak ada yang bisa menghapus.
"""
from odoo import api, fields, models

JENIS_PERINTAH = [
    ('sambut', 'Sambut Tamu'),
    ('hapus_tamu', 'Hapus Data Tamu'),
    ('muat_ulang', 'Muat Ulang'),
]
STATUS_PERINTAH = [
    ('antre', 'Antre'),
    ('terkirim', 'Terkirim'),
    ('selesai', 'Selesai'),
    ('gagal', 'Gagal'),
    ('batal', 'Dibatalkan'),
]
STATUS_TERBUKA = ('antre', 'terkirim')
HASIL_MAKS = 500


class TvPerintah(models.Model):
    _name = 'stayloka.tv.perintah'
    _description = 'Perintah ke TV'
    _order = 'id desc'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', required=True, index=True,
                                  readonly=True, ondelete='restrict')
    tv_id = fields.Many2one('stayloka.tv', string='TV', required=True, index=True, readonly=True,
                            ondelete='restrict')
    inap_id = fields.Many2one('stayloka.inap', string='Tamu Menginap', index=True, readonly=True,
                              ondelete='restrict')
    jenis = fields.Selection(JENIS_PERINTAH, string='Jenis', required=True, readonly=True)
    payload = fields.Json('Isi', readonly=True)
    status = fields.Selection(STATUS_PERINTAH, string='Status', required=True, default='antre', readonly=True,
                              index=True)
    waktu_kirim = fields.Datetime('Dikirim ke TV', readonly=True)
    waktu_selesai = fields.Datetime('Dilaporkan', readonly=True)
    hasil = fields.Char('Pesan dari TV', readonly=True)

    @api.model
    def _buat(self, tv, jenis, inap, payload):
        return self.sudo().create({
            'properti_id': tv.properti_id.id, 'tv_id': tv.id, 'inap_id': inap.id,
            'jenis': jenis, 'payload': payload,
        })

    def _batalkan(self):
        self.sudo().filtered(lambda p: p.status in STATUS_TERBUKA).write({'status': 'batal'})

    def _data_api(self):
        return [{'id': p.id, 'jenis': p.jenis, 'isi': p.payload or {}} for p in self]

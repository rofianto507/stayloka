"""Publikasi: snapshot konfigurasi TV satu properti. TV hanya membaca versi terbit, bukan draf.

- Dibuat hanya lewat stayloka.properti.action_terbitkan (owner propertinya atau pengelola),
  saat properti Aktif atau Masa Tenggang.
- Tidak bisa diubah atau dihapus siapa pun; versi naik setiap terbit.
- Gambar dicatat di snapshot sebagai rujukan + sha1. Saat terbit, berkas gambarnya disalin menjadi
  lampiran milik publikasi, supaya TV tetap bisa mengunduh gambar versi terbit walaupun gambar aslinya
  sudah diganti (belum diterbitkan). Filestore Odoo menyimpan berkas per checksum, jadi salinan ini
  tidak menggandakan isi berkas.
"""
from odoo import api, fields, models

SKEMA = 1  # naikkan bila bentuk snapshot berubah, supaya aplikasi TV bisa menyesuaikan


def media_di(data):
    """Semua rujukan gambar ({'rujukan', 'sha1'}) di dalam snapshot."""
    if isinstance(data, dict):
        if 'rujukan' in data and 'sha1' in data:
            yield data
            return
        for nilai in data.values():
            yield from media_di(nilai)
    elif isinstance(data, list):
        for nilai in data:
            yield from media_di(nilai)


class Publikasi(models.Model):
    _name = 'stayloka.publikasi'
    _description = 'Publikasi ke TV'
    _order = 'properti_id, versi desc'
    _rec_name = 'versi'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', required=True, index=True,
                                  ondelete='restrict', readonly=True)
    versi = fields.Integer('Versi', required=True, readonly=True)
    data = fields.Json('Snapshot', readonly=True)
    ringkasan = fields.Char('Ringkasan', readonly=True)
    diterbitkan_oleh = fields.Many2one('res.users', string='Diterbitkan Oleh', readonly=True)

    _versi_unik = models.Constraint('unique(properti_id, versi)', 'Versi publikasi sudah ada.')

    def _simpan_media(self):
        """Salin gambar yang dirujuk snapshot menjadi lampiran publikasi ini. Idempoten."""
        Lampiran = self.env['ir.attachment'].sudo()
        for pub in self.sudo():
            ada = set(Lampiran.search([('res_model', '=', self._name), ('res_id', '=', pub.id)]).mapped('checksum'))
            for rujukan in media_di(pub.data):
                sha1 = rujukan['sha1']
                if sha1 in ada:
                    continue
                model, rec_id, nama_field = rujukan['rujukan'].split('/')
                sumber = Lampiran.search([('res_model', '=', model), ('res_id', '=', int(rec_id)),
                                          ('res_field', '=', nama_field), ('checksum', '=', sha1)], limit=1)
                if not sumber:
                    # Publikasi lama yang gambar aslinya sudah diganti sebelum tahap F: tidak bisa dipulihkan
                    continue
                Lampiran.create({'name': sha1, 'res_model': self._name, 'res_id': pub.id,
                                 'raw': sumber.raw, 'mimetype': sumber.mimetype})
                ada.add(sha1)

    @api.model
    def _pastikan_media_semua(self):
        self.sudo().search([])._simpan_media()

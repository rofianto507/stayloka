"""Dasar untuk data milik satu properti (branding, tipe kamar, kamar, kanal, konten, ...).

- properti_id terisi otomatis dari akun pengguna (owner/staf).
- Cakupan dijaga record rule per grup: [('properti_id', '=', user.stayloka_properti_id.id)].
- Pindah properti diperiksa ulang sesudah write, karena rule hanya memeriksa data sebelum diubah.
- Mitra tidak bisa mengubah data properti yang sudah Berhenti. Pengelola tetap bisa.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError


class DataProperti(models.AbstractModel):
    _name = 'stayloka.data.properti'
    _description = 'Data Milik Properti'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', required=True, index=True,
                                  ondelete='restrict',
                                  default=lambda self: self.env.user.stayloka_properti_id)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # Data baru harus cocok dengan rule pembuatnya (tidak boleh untuk properti lain)
        records.check_access('create')
        records._cek_boleh_diubah()
        return records

    def write(self, vals):
        self._cek_boleh_diubah()
        res = super().write(vals)
        if 'properti_id' in vals:
            self.check_access('write')
            self._cek_boleh_diubah()
        return res

    def _cek_boleh_diubah(self):
        if self.env.su or self.env.user.has_group('stayloka.group_pengelola'):
            return
        for properti in self.sudo().properti_id:
            if properti.status == 'berhenti':
                raise UserError('%s sudah berhenti berlangganan, jadi datanya tidak bisa diubah. '
                                'Hubungi Stayloka untuk mengaktifkan kembali.' % properti.name)

"""Tipe kamar dan kamar per properti. Dikelola owner; staf front desk membaca (persiapan check-in tahap E)."""
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class KamarTipe(models.Model):
    _name = 'stayloka.kamar.tipe'
    _description = 'Tipe Kamar'
    _inherit = ['stayloka.data.properti']
    _order = 'properti_id, sequence, name'

    name = fields.Char('Nama Tipe', required=True)
    sequence = fields.Integer('Urutan', default=10)
    active = fields.Boolean('Aktif', default=True)
    kamar_ids = fields.One2many('stayloka.kamar', 'tipe_id', string='Kamar')
    jumlah_kamar = fields.Integer('Jumlah Kamar', compute='_compute_jumlah_kamar')

    _nama_unik = models.Constraint('unique(properti_id, name)', 'Nama tipe kamar sudah dipakai di properti ini.')

    @api.depends('kamar_ids')
    def _compute_jumlah_kamar(self):
        for rec in self:
            rec.jumlah_kamar = len(rec.kamar_ids)


class Kamar(models.Model):
    _name = 'stayloka.kamar'
    _description = 'Kamar'
    _inherit = ['stayloka.data.properti']
    _order = 'properti_id, lantai, nomor'
    _rec_name = 'nomor'

    nomor = fields.Char('Nomor Kamar', required=True)
    lantai = fields.Char('Lantai')
    tipe_id = fields.Many2one('stayloka.kamar.tipe', string='Tipe', ondelete='restrict', index=True,
                              domain="[('properti_id', '=', properti_id)]")
    keterangan = fields.Char('Keterangan')
    active = fields.Boolean('Aktif', default=True)
    tv_ids = fields.One2many('stayloka.tv', 'kamar_id', string='Riwayat TV')
    tv_id = fields.Many2one('stayloka.tv', string='TV', compute='_compute_tv')
    status_tv = fields.Selection([('tanpa', 'Belum Ada TV'), ('online', 'Online'), ('offline', 'Offline')],
                                 string='Status TV', compute='_compute_tv')

    _nomor_unik = models.Constraint('unique(properti_id, nomor)', 'Nomor kamar sudah dipakai di properti ini.')

    @api.depends('tv_ids.status_pasang', 'tv_ids.terakhir_terlihat')
    def _compute_tv(self):
        # sudo: dibaca semua peran yang bisa membaca kamar; TV-nya pasti di properti yang sama
        for rec in self:
            tv = rec.sudo().tv_ids.filtered(lambda t: t.status_pasang == 'terpasang')[:1]
            rec.tv_id = tv
            rec.status_tv = ('online' if tv.online else 'offline') if tv else 'tanpa'

    @api.constrains('tipe_id', 'properti_id')
    def _check_tipe_properti(self):
        # sudo: tipe milik properti lain tidak bisa dibaca mitra, tetapi pesannya harus tetap jelas
        for rec in self.sudo():
            if rec.tipe_id and rec.tipe_id.properti_id != rec.properti_id:
                raise ValidationError('Tipe kamar %s milik properti lain.' % rec.tipe_id.name)

    def _rapikan(self, vals):
        for kunci in ('nomor', 'lantai'):
            if isinstance(vals.get(kunci), str):
                vals[kunci] = vals[kunci].strip()
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._rapikan(dict(vals)) for vals in vals_list])

    def write(self, vals):
        if vals.get('active') is False or 'properti_id' in vals:
            ber_tv = self.filtered('tv_id')
            if ber_tv:
                raise UserError('Kamar %s masih punya TV terpasang. Lepas TV-nya dulu.'
                                % ', '.join(ber_tv.mapped('nomor')))
        return super().write(self._rapikan(dict(vals)))

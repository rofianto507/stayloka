"""Riwayat periode langganan properti. Penagihan manual: sistem hanya mencatat.

Periode dibuat oleh tombol Aktifkan (periode pertama) dan wizard Perpanjang.
Hanya Pengelola Stayloka yang bisa melihat dan mengelolanya.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

STATUS_TAGIHAN = [
    ('ditagih', 'Ditagih'),
    ('lunas', 'Lunas'),
    ('batal', 'Batal'),
]


class Langganan(models.Model):
    _name = 'stayloka.langganan'
    _description = 'Periode Langganan'
    _inherit = ['mail.thread']
    _order = 'tanggal_mulai desc, id desc'
    _rec_name = 'properti_id'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', required=True, index=True,
                                  ondelete='restrict', readonly=True)
    paket_id = fields.Many2one('stayloka.paket', string='Paket', required=True, ondelete='restrict', readonly=True)
    kuota_tv = fields.Integer('Kuota TV', readonly=True)
    tanggal_mulai = fields.Date('Mulai', required=True, readonly=True)
    tanggal_berakhir = fields.Date('Berakhir', required=True, readonly=True)
    currency_id = fields.Many2one('res.currency', string='Mata Uang', required=True,
                                  default=lambda self: self.env.company.currency_id)
    nominal = fields.Monetary('Nominal', currency_field='currency_id', tracking=True)
    tanggal_tagih = fields.Date('Tanggal Tagih', default=fields.Date.context_today, tracking=True)
    tanggal_lunas = fields.Date('Tanggal Lunas', readonly=True, tracking=True)
    status = fields.Selection(STATUS_TAGIHAN, string='Status', required=True, default='ditagih',
                              readonly=True, tracking=True, index=True)
    catatan = fields.Text('Catatan')

    _nominal_tidak_negatif = models.Constraint('CHECK(nominal >= 0)', 'Nominal tidak boleh negatif.')
    _periode_urut = models.Constraint('CHECK(tanggal_berakhir >= tanggal_mulai)',
                                      'Tanggal berakhir tidak boleh sebelum tanggal mulai.')

    @api.constrains('properti_id', 'tanggal_mulai', 'tanggal_berakhir', 'status')
    def _check_tidak_tumpang_tindih(self):
        for rec in self.filtered(lambda r: r.status != 'batal'):
            bentrok = self.search_count([
                ('id', '!=', rec.id),
                ('properti_id', '=', rec.properti_id.id),
                ('status', '!=', 'batal'),
                ('tanggal_mulai', '<=', rec.tanggal_berakhir),
                ('tanggal_berakhir', '>=', rec.tanggal_mulai),
            ])
            if bentrok:
                raise ValidationError('%s: periode %s s.d. %s bertumpuk dengan periode lain.'
                                      % (rec.properti_id.name, rec.tanggal_mulai, rec.tanggal_berakhir))

    def action_lunas(self):
        self.check_access('write')
        for rec in self:
            if rec.status != 'ditagih':
                raise UserError('Hanya tagihan berstatus Ditagih yang bisa ditandai lunas.')
        self.write({'status': 'lunas', 'tanggal_lunas': fields.Date.context_today(self)})

    def action_batalkan(self):
        """Batalkan periode terakhir; paket, kuota, dan tanggal berakhir properti kembali ke periode sebelumnya."""
        self.check_access('write')
        for rec in self:
            if rec.status == 'batal':
                raise UserError('Periode ini sudah dibatalkan.')
            berlaku = rec.properti_id.langganan_ids.filtered(lambda l: l.status != 'batal').sorted('tanggal_mulai')
            if rec != berlaku[-1:]:
                raise UserError('Hanya periode terakhir yang bisa dibatalkan.')
            sebelumnya = berlaku[:-1][-1:]
            if not sebelumnya:
                raise UserError('Periode pertama tidak bisa dibatalkan. '
                                'Bila mitra berhenti berlangganan, gunakan tombol Berhentikan di properti.')
            rec.status = 'batal'
            properti = rec.properti_id
            properti.write({
                'paket_id': sebelumnya.paket_id.id,
                'kuota_tv': sebelumnya.kuota_tv,
                'tanggal_berakhir': sebelumnya.tanggal_berakhir,
            })
            properti._sesuaikan_status()
            properti.message_post(body='Perpanjangan %s s.d. %s dibatalkan. Masa aktif kembali sampai %s.' % (
                rec.tanggal_mulai.strftime('%d-%m-%Y'), rec.tanggal_berakhir.strftime('%d-%m-%Y'),
                sebelumnya.tanggal_berakhir.strftime('%d-%m-%Y')))

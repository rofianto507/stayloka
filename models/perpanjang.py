"""Wizard Perpanjang: tambah masa aktif properti dan catat tagihan manual.

Periode baru dimulai sehari setelah tanggal berakhir lama, jadi keterlambatan bayar
tidak menambah masa aktif. Hanya Pengelola Stayloka.
"""
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .langganan import STATUS_TAGIHAN
from .properti import STATUS_BERLANGGANAN


class Perpanjang(models.TransientModel):
    _name = 'stayloka.perpanjang'
    _description = 'Perpanjang Langganan'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', required=True, ondelete='cascade')
    berakhir_lama = fields.Date('Berakhir Saat Ini', related='properti_id.tanggal_berakhir')
    # precompute: nilai bawaan dihitung sebelum INSERT, karena sebagian field wajib (NOT NULL)
    paket_id = fields.Many2one('stayloka.paket', string='Paket', required=True,
                               compute='_compute_dari_properti', store=True, readonly=False, precompute=True)
    kuota_tv = fields.Integer('Kuota TV', compute='_compute_dari_paket', store=True, readonly=False,
                              precompute=True)
    tanggal_mulai = fields.Date('Mulai', required=True, compute='_compute_dari_properti', store=True,
                                readonly=False, precompute=True)
    tanggal_berakhir = fields.Date('Berakhir', required=True, compute='_compute_berakhir', store=True,
                                   readonly=False, precompute=True)
    currency_id = fields.Many2one('res.currency', string='Mata Uang', compute='_compute_dari_paket',
                                  store=True, readonly=False, precompute=True)
    nominal = fields.Monetary('Nominal', currency_field='currency_id', compute='_compute_dari_paket',
                              store=True, readonly=False, precompute=True)
    tanggal_tagih = fields.Date('Tanggal Tagih', default=fields.Date.context_today)
    status = fields.Selection([s for s in STATUS_TAGIHAN if s[0] != 'batal'], string='Pembayaran',
                              required=True, default='ditagih')
    catatan = fields.Text('Catatan')

    @api.depends('properti_id')
    def _compute_dari_properti(self):
        for rec in self:
            rec.paket_id = rec.properti_id.paket_id
            berakhir = rec.properti_id.tanggal_berakhir
            hari_ini = fields.Date.context_today(rec)
            mulai = berakhir + timedelta(days=1) if berakhir else hari_ini
            # Uji coba tidak dibayar: periode berbayar dimulai paling cepat hari ini,
            # jadi calon mitra yang baru memutuskan sesudah uji coba habis tidak kehilangan harinya
            rec.tanggal_mulai = max(mulai, hari_ini) if rec.properti_id.uji_coba else mulai

    @api.depends('paket_id')
    def _compute_dari_paket(self):
        for rec in self:
            rec.kuota_tv = rec.paket_id.kuota_tv
            rec.currency_id = rec.paket_id.currency_id or self.env.company.currency_id
            rec.nominal = rec.paket_id.harga

    @api.depends('paket_id', 'tanggal_mulai')
    def _compute_berakhir(self):
        for rec in self:
            if rec.paket_id and rec.tanggal_mulai:
                rec.tanggal_berakhir = rec.tanggal_mulai + relativedelta(months=rec.paket_id.durasi_bulan, days=-1)
            else:
                rec.tanggal_berakhir = False

    def action_perpanjang(self):
        self.ensure_one()
        properti = self.properti_id
        if self.env.su or not self.env.user.has_group('stayloka.group_pengelola'):
            raise AccessError('Anda tidak berwenang memperpanjang langganan.')
        properti.check_access('write')
        if properti.status not in STATUS_BERLANGGANAN:
            raise UserError('Hanya properti Aktif, Masa Tenggang, atau Ditangguhkan yang bisa diperpanjang.')
        if self.paket_id.uji_coba:
            raise UserError('Pilih paket berbayar, bukan paket uji coba.')
        if self.kuota_tv < 1:
            raise UserError('Kuota TV paling sedikit 1.')
        if properti.tanggal_berakhir and self.tanggal_berakhir <= properti.tanggal_berakhir:
            raise UserError('Tanggal berakhir baru harus setelah %s.'
                            % properti.tanggal_berakhir.strftime('%d-%m-%Y'))
        if self.tanggal_berakhir < self.tanggal_mulai:
            raise UserError('Tanggal berakhir tidak boleh sebelum tanggal mulai.')

        self.env['stayloka.langganan'].create({
            'properti_id': properti.id,
            'paket_id': self.paket_id.id,
            'kuota_tv': self.kuota_tv,
            'tanggal_mulai': self.tanggal_mulai,
            'tanggal_berakhir': self.tanggal_berakhir,
            'currency_id': self.currency_id.id,
            'nominal': self.nominal,
            'tanggal_tagih': self.tanggal_tagih,
            'status': self.status,
            'tanggal_lunas': fields.Date.context_today(self) if self.status == 'lunas' else False,
            'catatan': self.catatan,
        })
        properti.write({
            'paket_id': self.paket_id.id,
            'kuota_tv': self.kuota_tv,
            'tanggal_berakhir': self.tanggal_berakhir,
        })
        properti._sesuaikan_status()
        berakhir = self.tanggal_berakhir.strftime('%d-%m-%Y')
        properti._tutup_pengingat('Diperpanjang sampai %s.' % berakhir)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Langganan diperpanjang',
                'message': '%s aktif sampai %s.' % (properti.name, berakhir),
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

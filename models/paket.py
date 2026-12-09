from odoo import api, fields, models


class Paket(models.Model):
    """Paket langganan yang disepakati dengan mitra. Nilainya menjadi bawaan saat properti dibuat."""
    _name = 'stayloka.paket'
    _description = 'Paket Langganan'
    _order = 'sequence, id'

    name = fields.Char('Nama Paket', required=True)
    sequence = fields.Integer('Urutan', default=10)
    kuota_tv = fields.Integer('Kuota TV', required=True, default=10)
    durasi_bulan = fields.Integer('Masa Aktif (bulan)', required=True, default=12)
    currency_id = fields.Many2one('res.currency', string='Mata Uang', required=True,
                                  default=lambda self: self.env.company.currency_id)
    harga = fields.Monetary('Harga per Masa Aktif', currency_field='currency_id')
    uji_coba = fields.Boolean('Paket Uji Coba', help='Dipakai tombol Buat Uji Coba. Masa aktifnya dihitung dalam hari.')
    durasi_hari = fields.Integer('Masa Uji Coba (hari)')
    keterangan = fields.Text('Keterangan')
    active = fields.Boolean('Aktif', default=True)
    properti_ids = fields.One2many('stayloka.properti', 'paket_id', string='Properti')
    jumlah_properti = fields.Integer('Jumlah Properti', compute='_compute_jumlah_properti')

    _nama_unik = models.Constraint('unique(name)', 'Nama paket sudah dipakai.')
    _kuota_positif = models.Constraint('CHECK(kuota_tv >= 1)', 'Kuota TV paling sedikit 1.')
    _durasi_positif = models.Constraint('CHECK(durasi_bulan >= 1)', 'Masa aktif paling sedikit 1 bulan.')
    _harga_positif = models.Constraint('CHECK(harga >= 0)', 'Harga tidak boleh negatif.')
    _uji_coba_punya_hari = models.Constraint('CHECK(NOT uji_coba OR durasi_hari >= 1)',
                                             'Paket uji coba harus punya masa uji coba paling sedikit 1 hari.')

    @api.depends('properti_ids')
    def _compute_jumlah_properti(self):
        for rec in self:
            rec.jumlah_properti = len(rec.properti_ids)

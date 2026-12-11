"""Tipe kamar dan kamar per properti. Dikelola owner; staf front desk membaca dan melakukan check-in/out
lewat tombol di kartu Status Kamar (tahap E)."""
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .layanan import STATUS_BELUM_SELESAI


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
    inap_ids = fields.One2many('stayloka.inap', 'kamar_id', string='Riwayat Tamu')
    inap_aktif_id = fields.Many2one('stayloka.inap', string='Tamu Sekarang', compute='_compute_hunian')
    nama_tamu = fields.Char('Nama Tamu', compute='_compute_hunian')
    # Disimpan supaya bisa dikelompokkan, digrafikkan, dan dipivot
    status_hunian = fields.Selection([('kosong', 'Kosong'), ('terisi', 'Terisi')], string='Hunian',
                                     compute='_compute_status_hunian', store=True)
    tanggal_pulang = fields.Date('Tanggal Pulang', compute='_compute_pulang')
    pulang_hari_ini = fields.Boolean('Pulang Hari Ini', compute='_compute_pulang',
                                     search='_search_pulang_hari_ini')
    permintaan_ids = fields.One2many('stayloka.permintaan', 'kamar_id', string='Permintaan Tamu')
    permintaan_terbuka = fields.Char('Permintaan Belum Selesai', compute='_compute_permintaan_terbuka')
    perlu_dicek = fields.Boolean('Perlu Dicek', compute='_compute_hunian', search='_search_perlu_dicek',
                                 help='Data tamu sebelumnya belum dipastikan terhapus dari TV.')

    _nomor_unik = models.Constraint('unique(properti_id, nomor)', 'Nomor kamar sudah dipakai di properti ini.')

    @api.depends('tv_ids.status_pasang', 'tv_ids.terakhir_terlihat')
    def _compute_tv(self):
        # sudo: dibaca semua peran yang bisa membaca kamar; TV-nya pasti di properti yang sama
        for rec in self:
            tv = rec.sudo().tv_ids.filtered(lambda t: t.status_pasang == 'terpasang')[:1]
            rec.tv_id = tv
            rec.status_tv = ('online' if tv.online else 'offline') if tv else 'tanpa'

    @api.depends('inap_ids.status')
    def _compute_status_hunian(self):
        for rec in self:
            rec.status_hunian = 'terisi' if any(i.status == 'menginap' for i in rec.inap_ids) else 'kosong'

    @api.depends('inap_ids.status', 'inap_ids.nama_tamu', 'inap_ids.status_hapus_tv', 'inap_ids.hapus_diminta')
    def _compute_hunian(self):
        for rec in self:
            inap = rec.inap_ids
            aktif = inap.filtered(lambda i: i.status == 'menginap')[:1]
            rec.inap_aktif_id = aktif
            rec.nama_tamu = aktif.nama_tamu
            rec.perlu_dicek = any(inap.mapped('perlu_dicek'))

    def _search_perlu_dicek(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return [('inap_ids', 'any', [('perlu_dicek', '=', True)])]

    # ── Front desk ────────────────────────────────────────────────────────
    def action_checkin(self):
        self.ensure_one()
        if self.inap_aktif_id:
            raise UserError('Kamar %s masih ditempati %s. Check-out dulu.' % (self.nomor, self.nama_tamu))
        return {
            'type': 'ir.actions.act_window',
            'name': 'Check-in Kamar %s' % self.nomor,
            'res_model': 'stayloka.inap',
            'view_mode': 'form',
            'views': [(self.env.ref('stayloka.view_stayloka_inap_checkin_form').id, 'form')],
            'target': 'new',
            'context': {'default_kamar_id': self.id, 'default_properti_id': self.properti_id.id,
                        'default_bahasa_tamu': self.env['stayloka.inap']._branding(self.properti_id).bahasa},
        }

    def action_kirim_pesan(self):
        self.ensure_one()
        if not self.inap_aktif_id:
            raise UserError('Kamar %s sedang kosong, jadi tidak ada tamu yang menerima pesan.' % self.nomor)
        return {
            'type': 'ir.actions.act_window',
            'name': 'Pesan untuk Kamar %s' % self.nomor,
            'res_model': 'stayloka.pesan',
            'view_mode': 'form',
            'views': [(self.env.ref('stayloka.view_stayloka_pesan_kirim_form').id, 'form')],
            'target': 'new',
            'context': {'default_tujuan': 'kamar', 'default_kamar_id': self.id,
                        'default_properti_id': self.properti_id.id},
        }

    def action_checkout(self):
        self.ensure_one()
        if not self.inap_aktif_id:
            raise UserError('Kamar %s sedang kosong.' % self.nomor)
        self.inap_aktif_id.action_checkout()

    @api.depends('inap_ids.status', 'inap_ids.tanggal_pulang')
    def _compute_pulang(self):
        for rec in self:
            aktif = rec.inap_ids.filtered(lambda i: i.status == 'menginap')[:1]
            rec.tanggal_pulang = aktif.tanggal_pulang
            rec.pulang_hari_ini = aktif.pulang_hari_ini

    def _search_pulang_hari_ini(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return [('inap_ids', 'any', [('pulang_hari_ini', '=', True)])]

    def action_ubah_pulang(self):
        self.ensure_one()
        if not self.inap_aktif_id:
            raise UserError('Kamar %s sedang kosong.' % self.nomor)
        return {
            'type': 'ir.actions.act_window',
            'name': 'Jadwal Pulang Kamar %s' % self.nomor,
            'res_model': 'stayloka.inap',
            'res_id': self.inap_aktif_id.id,
            'views': [(self.env.ref('stayloka.view_stayloka_inap_pulang_form').id, 'form')],
            'target': 'new',
        }

    @api.depends('permintaan_ids.status')
    def _compute_permintaan_terbuka(self):
        for rec in self:
            terbuka = rec.permintaan_ids.filtered(lambda p: p.status in STATUS_BELUM_SELESAI)
            rec.permintaan_terbuka = ', '.join(terbuka.sorted('id').mapped('name')) or False

    def action_lihat_permintaan(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Permintaan Kamar %s' % self.nomor,
            'res_model': 'stayloka.permintaan',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('kamar_id', '=', self.id)],
            'context': {'search_default_f_terbuka': 1},
        }

    def _inap_perlu_dicek(self):
        return self.inap_ids.filtered('perlu_dicek')

    def action_kirim_ulang(self):
        self.ensure_one()
        self._inap_perlu_dicek().action_kirim_ulang()

    def action_tandai_dicek(self):
        self.ensure_one()
        self._inap_perlu_dicek().action_tandai_dicek()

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
            berisi = self.filtered('inap_aktif_id')
            if berisi:
                raise UserError('Kamar %s masih ditempati tamu. Check-out dulu.'
                                % ', '.join(berisi.mapped('nomor')))
        return super().write(self._rapikan(dict(vals)))

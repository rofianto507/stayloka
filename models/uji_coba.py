"""Wizard Buat Uji Coba: membuat properti uji coba gratis untuk calon mitra dengan satu langkah.

Properti langsung Aktif dengan paket uji coba (kuota dan lama hari dari paket). Tidak ada tagihan.
Isi (kamar, konten) dan akun mitra dibuat pengelola sendiri sesudahnya. Hanya Pengelola Stayloka.
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .properti import JENIS


class UjiCoba(models.TransientModel):
    _name = 'stayloka.uji.coba'
    _description = 'Buat Uji Coba'

    nama = fields.Char('Nama Properti', required=True)
    jenis = fields.Selection(JENIS, string='Jenis', required=True, default='hotel')
    kota = fields.Char('Kota')
    kontak_nama = fields.Char('Nama Kontak')
    telepon = fields.Char('Telepon')
    email = fields.Char('Email')
    peringatan = fields.Char('Peringatan', compute='_compute_peringatan')

    @api.depends('email')
    def _compute_peringatan(self):
        Properti = self.env['stayloka.properti'].with_context(active_test=False)
        for rec in self:
            email = (rec.email or '').strip()
            ada = Properti.search([('email', '=ilike', email)], limit=1) if email else Properti
            rec.peringatan = ('Email ini sudah dipakai properti %s (%s). Pastikan bukan uji coba berulang.'
                              % (ada.name, ada.kode)) if ada else False

    @api.model
    def _paket_uji_coba(self):
        paket = self.env['stayloka.paket'].search([('uji_coba', '=', True)], limit=1)
        if not paket:
            raise UserError('Belum ada paket uji coba. Buat paket dengan tanda Paket Uji Coba di menu Paket.')
        return paket

    def action_buat(self):
        self.ensure_one()
        if self.env.su or not self.env.user.has_group('stayloka.group_pengelola'):
            raise AccessError('Anda tidak berwenang membuat uji coba.')
        paket = self._paket_uji_coba()
        hari_ini = fields.Date.context_today(self)
        properti = self.env['stayloka.properti'].create({
            'name': self.nama,
            'kode': self.env['ir.sequence'].sudo().next_by_code('stayloka.uji_coba'),
            'jenis': self.jenis,
            'kota': self.kota,
            'kontak_nama': self.kontak_nama,
            'telepon': self.telepon,
            'email': self.email,
            'paket_id': paket.id,
            'kuota_tv': paket.kuota_tv,
            'tanggal_mulai': hari_ini,
            # Hari pertama ikut dihitung: 14 hari = hari ini sampai 13 hari lagi
            'tanggal_berakhir': hari_ini + timedelta(days=paket.durasi_hari - 1),
        })
        properti.action_aktifkan()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Properti',
            'res_model': 'stayloka.properti',
            'view_mode': 'form',
            'res_id': properti.id,
        }

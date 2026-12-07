"""Wizard pembuatan akun mitra (owner/admin properti atau staf front desk).

Membuat res.users biasanya butuh hak admin sistem Odoo. Di sini akun dibuat dengan sudo,
tetapi hanya setelah pemanggil terbukti berwenang:
- Pengelola Stayloka: owner atau staf untuk properti mana pun.
- Owner/admin properti: hanya staf, hanya untuk properti miliknya, dan properti belum Berhenti.
"""
import re

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .res_users import PERAN_BERPROPERTI

PILIHAN_PERAN = [
    ('group_admin_properti', 'Owner / Admin Properti'),
    ('group_staf', 'Staf Front Desk'),
]
SANDI_MIN = 8


class BuatAkun(models.TransientModel):
    _name = 'stayloka.buat.akun'
    _description = 'Buat Akun Mitra'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', required=True, ondelete='cascade')
    peran = fields.Selection(PILIHAN_PERAN, string='Peran', required=True,
                             default=lambda self: 'group_admin_properti'
                             if self.env.user.has_group('stayloka.group_pengelola') else 'group_staf')
    pemanggil_pengelola = fields.Boolean(compute='_compute_pemanggil_pengelola')
    nama = fields.Char('Nama', required=True)
    login = fields.Char('Login (email)', required=True)
    # Tidak required di model: sesudah akun dibuat nilainya dikosongkan (NOT NULL akan menggagalkan transaksi).
    # Wajib diisi lewat view dan diperiksa di action_buat.
    kata_sandi = fields.Char('Kata Sandi Awal')

    def _compute_pemanggil_pengelola(self):
        pengelola = self.env.user.has_group('stayloka.group_pengelola')
        for rec in self:
            rec.pemanggil_pengelola = pengelola

    @api.model
    def _boleh_membuat(self, properti, peran):
        user = self.env.user
        if self.env.su or peran not in PERAN_BERPROPERTI or not properti:
            return False
        if user.has_group('stayloka.group_pengelola'):
            return True
        # Owner: hanya staf, hanya properti miliknya (bukan sekadar id yang dikirim klien)
        return (user.has_group('stayloka.group_admin_properti')
                and peran == 'group_staf'
                and properti == user.stayloka_properti_id
                and properti.sudo().status != 'berhenti')

    def action_buat(self):
        self.ensure_one()
        if not self._boleh_membuat(self.properti_id, self.peran):
            raise AccessError('Anda tidak berwenang membuat akun ini.')
        login = (self.login or '').strip().lower()
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', login):
            raise UserError('Login harus berupa alamat email.')
        if len(self.kata_sandi or '') < SANDI_MIN:
            raise UserError('Kata sandi paling sedikit %d karakter.' % SANDI_MIN)
        Users = self.env['res.users'].sudo().with_context(active_test=False, no_reset_password=True)
        if Users.search_count([('login', '=', login)]):
            raise UserError('Login %s sudah dipakai.' % login)
        Users.create({
            'name': self.nama.strip(),
            'login': login,
            'email': login,
            'password': self.kata_sandi,
            'stayloka_properti_id': self.properti_id.id,
            # Bahasa dan zona waktu mengikuti pembuat akun (bawaan Odoo: English, tanpa zona waktu)
            'lang': self.env.user.lang,
            'tz': self.env.user.tz or 'Asia/Jakarta',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id,
                                  self.env.ref('stayloka.%s' % self.peran).id])],
        })
        # Kata sandi tidak dibiarkan tersimpan di tabel wizard
        self.kata_sandi = False
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Akun dibuat',
                'message': '%s (%s) untuk %s. Sampaikan kata sandi awal langsung ke pemilik akun.'
                           % (self.nama, login, self.properti_id.name),
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

# Satu akun hanya boleh punya satu peran Stayloka
PERAN = ('group_staf', 'group_admin_properti', 'group_pengelola')
# Peran yang cakupan datanya ditentukan properti akun
PERAN_BERPROPERTI = ('group_staf', 'group_admin_properti')


class ResUsers(models.Model):
    _inherit = 'res.users'

    # Awalan stayloka_ mencegah tabrakan dengan modul lain di database yang sama
    stayloka_properti_id = fields.Many2one('stayloka.properti', string='Properti (Stayloka)', index=True,
                                           ondelete='restrict')
    stayloka_peran = fields.Selection([
        ('group_staf', 'Staf Front Desk'),
        ('group_admin_properti', 'Owner / Admin Properti'),
        ('group_pengelola', 'Pengelola Stayloka'),
    ], string='Peran Stayloka', compute='_compute_stayloka_peran')

    @api.depends('all_group_ids')
    def _compute_stayloka_peran(self):
        peran = [(nama, self.env.ref('stayloka.%s' % nama, raise_if_not_found=False)) for nama in PERAN]
        for user in self:
            grup = user.sudo().all_group_ids
            user.stayloka_peran = next((nama for nama, g in peran if g and g in grup), False)

    # ── Arsip akun mitra (owner untuk stafnya, pengelola untuk semua akun mitra) ──
    def _stayloka_cek_kelola_akun(self):
        pemanggil = self.env.user
        if self.env.su:
            raise AccessError('Akun mitra hanya dikelola lewat akun pengguna, bukan sudo.')
        pengelola = pemanggil.has_group('stayloka.group_pengelola')
        owner = pemanggil.has_group('stayloka.group_admin_properti')
        for user in self.sudo().with_context(active_test=False):
            if user == pemanggil:
                raise UserError('Anda tidak bisa mengarsipkan atau mengaktifkan akun sendiri.')
            if user.stayloka_peran not in PERAN_BERPROPERTI:
                raise AccessError('%s bukan akun mitra Stayloka.' % user.name)
            if pengelola:
                continue
            if not (owner and user.stayloka_peran == 'group_staf'
                    and user.stayloka_properti_id == pemanggil.stayloka_properti_id):
                raise AccessError('Anda hanya bisa mengelola akun staf di properti Anda sendiri.')
            if user.stayloka_properti_id.status == 'berhenti':
                raise UserError('%s sudah berhenti berlangganan.' % user.stayloka_properti_id.name)

    def action_stayloka_arsipkan(self):
        self._stayloka_cek_kelola_akun()
        self.sudo().write({'active': False})

    def action_stayloka_aktifkan(self):
        self._stayloka_cek_kelola_akun()
        self.sudo().with_context(active_test=False).write({'active': True})

    # Menentukan cakupan data, jadi sengaja TIDAK masuk SELF_WRITEABLE_FIELDS
    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + ['stayloka_properti_id']

    def _get_invalidation_fields(self):
        # Record rule bergantung pada properti akun dan hasilnya disimpan di cache per pengguna
        return super()._get_invalidation_fields() | {'stayloka_properti_id'}

    @api.constrains('group_ids', 'stayloka_properti_id')
    def _stayloka_check_peran(self):
        self._stayloka_cek_peran()

    def _stayloka_cek_peran(self):
        def grup(nama):
            # Saat instalasi, sebagian grup bisa jadi belum dibuat
            return self.env.ref('stayloka.%s' % nama, raise_if_not_found=False) or self.env['res.groups']

        peran = {nama: grup(nama) for nama in PERAN}
        for user in self.sudo():
            dimiliki = [nama for nama, g in peran.items() if g and g in user.all_group_ids]
            if len(dimiliki) > 1:
                raise ValidationError('%s: satu pengguna hanya boleh punya satu peran Stayloka.' % user.name)
            if set(dimiliki) & set(PERAN_BERPROPERTI) and not user.stayloka_properti_id:
                raise ValidationError('%s: peran ini wajib punya properti Stayloka.' % user.name)

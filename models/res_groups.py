from odoo import api, models


class ResGroups(models.Model):
    _inherit = 'res.groups'

    # Peran juga bisa diberikan dari sisi grup, yang tidak memicu constraint res.users
    @api.constrains('user_ids', 'implied_ids')
    def _stayloka_check_peran_anggota(self):
        self.sudo().all_user_ids._stayloka_cek_peran()

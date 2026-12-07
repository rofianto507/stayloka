"""Tes akses silang bila satu database juga memuat modul lain (Peta Taktikal, PetaPantau, Guyub).

Ini satu-satunya tempat modul ini menyebut modul lain. Tidak ada dependensi:
bila modul itu tidak terpasang, pemeriksaannya dilewati.
"""
from odoo.tests import TransactionCase, new_test_user, tagged

OPERASI = ('read', 'write', 'create', 'unlink')
PERAN_STAYLOKA = ('group_staf', 'group_admin_properti', 'group_pengelola')
# modul: (awalan model, grup-grup modul itu yang bisa dipasang tanpa isian tambahan)
MODUL_LAIN = {
    'peta_taktikal': ('taktikal.', ('group_admin',)),
    'petapantau': ('petapantau.', ('group_admin', 'group_polres', 'group_polsek', 'group_subdit', 'group_viewer')),
    'jogja_guyub': ('guyub.', ('group_admin',)),
}


@tagged('post_install', '-at_install', 'stayloka')
class TestBerdampingan(TransactionCase):

    def _terpasang(self):
        nama = self.env['ir.module.module'].sudo().search(
            [('name', 'in', list(MODUL_LAIN)), ('state', '=', 'installed')]).mapped('name')
        if not nama:
            self.skipTest('Tidak ada modul lain yang terpasang di database ini.')
        return nama

    def _model(self, awalan):
        """Model berdata (bukan abstrak/transient) milik satu modul."""
        return sorted(name for name in self.env.registry
                      if name.startswith(awalan) and not self.env[name]._abstract
                      and not self.env[name]._transient)

    def _pelanggaran(self, user, daftar_model):
        return ['%s: %s' % (model, operasi)
                for model in daftar_model for operasi in OPERASI
                if self.env[model].with_user(user).has_access(operasi)]

    def test_peran_stayloka_tidak_mengakses_data_modul_lain(self):
        properti = self.env['stayloka.properti'].create({'name': 'Hotel Berdampingan', 'kode': 'UJI-DAMPING'})
        for modul in self._terpasang():
            daftar = self._model(MODUL_LAIN[modul][0])
            self.assertTrue(daftar, modul)
            for peran in PERAN_STAYLOKA:
                user = new_test_user(self.env, login='uji.sl.%s.%s' % (modul, peran),
                                     groups='base.group_user,stayloka.%s' % peran,
                                     stayloka_properti_id=properti.id)
                self.assertEqual(self._pelanggaran(user, daftar), [], '%s / %s' % (modul, peran))

    def test_peran_modul_lain_tidak_mengakses_data_stayloka(self):
        daftar = self._model('stayloka.')
        self.assertTrue(daftar)
        for modul in self._terpasang():
            for peran in MODUL_LAIN[modul][1]:
                if not self.env.ref('%s.%s' % (modul, peran), raise_if_not_found=False):
                    continue
                user = new_test_user(self.env, login='uji.lain.%s.%s' % (modul, peran),
                                     groups='base.group_user,%s.%s' % (modul, peran))
                self.assertEqual(self._pelanggaran(user, daftar), [], '%s / %s' % (modul, peran))

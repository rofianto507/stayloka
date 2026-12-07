"""Tahap H: data demo lengkap dan aman diulang."""
from odoo.exceptions import AccessDenied
from odoo.tests import TransactionCase, tagged

MODEL = ['stayloka.paket', 'stayloka.properti', 'stayloka.kamar', 'stayloka.kanal', 'stayloka.konten',
         'stayloka.tv', 'stayloka.inap', 'res.users']
STATUS = {'HTL-SAMUDRA': 'aktif', 'VLA-UBUD': 'aktif', 'GH-MALIOBORO': 'aktif', 'HTL-BRAGA': 'tenggang',
          'APT-SUDIRMAN': 'ditangguhkan', 'HTL-TOBA': 'draf', 'VLA-SENGGIGI': 'berhenti'}


@tagged('post_install', '-at_install', 'stayloka')
class TestDemo(TransactionCase):

    def _hitung(self):
        return {m: self.env[m].with_context(active_test=False).search_count([]) for m in MODEL}

    def test_demo_lengkap_dan_idempoten(self):
        Demo = self.env['stayloka.demo']
        Demo.muat()  # bila database dibuat tanpa data demo, ini memuatnya (dibatalkan sesudah tes)
        sesudah = self._hitung()
        Demo.muat()
        self.assertEqual(self._hitung(), sesudah, 'memuat dua kali tidak boleh menggandakan data')

        Properti = self.env['stayloka.properti'].with_context(active_test=False)
        for kode, status in STATUS.items():
            properti = Properti.search([('kode', '=', kode)])
            self.assertEqual(len(properti), 1, kode)
            self.assertEqual(properti.status, status, kode)
        samudra = Properti.search([('kode', '=', 'HTL-SAMUDRA')])
        self.assertEqual(samudra.jumlah_tv, 6)
        self.assertEqual(self.env['stayloka.kanal'].search_count([('properti_id', '=', samudra.id)]), 8)
        self.assertTrue(samudra.perlu_terbit, 'ada perubahan sesudah terbit')
        self.assertEqual(self.env['stayloka.inap'].search_count(
            [('properti_id', '=', samudra.id), ('status', '=', 'menginap')]), 4)
        self.assertEqual(self.env['stayloka.inap'].search_count([('perlu_dicek', '=', True)]), 1)

    def test_akun_demo_tanpa_kata_sandi_tersimpan(self):
        """Akun demo punya kata sandi acak: tidak ada yang bisa login dengan kata sandi tebakan."""
        self.env['stayloka.demo'].muat()
        akun = self.env['res.users'].search([('login', '=like', 'stayloka.%@demo.test')])
        self.assertGreaterEqual(len(akun), 8)
        for user in akun:
            self.assertTrue(user.stayloka_properti_id, user.login)
            for tebakan in ('admin', 'demo', 'stayloka', user.login):
                with self.assertRaises(AccessDenied, msg=user.login):
                    user._check_credentials({'type': 'password', 'password': tebakan}, {'interactive': False})

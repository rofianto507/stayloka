"""PIN layar setelan TV: acak per properti, dikirim ke TV terpasang, hanya owner dan pengelola."""
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, tagged

from .test_api_f import IP, ApiDasar


@tagged('post_install', '-at_install', 'stayloka')
class TestPinTv(ApiDasar, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()

    def test_pin_acak_per_properti_dan_dikirim_ke_tv_propertinya(self):
        pin_a = self.hotel_a.branding_ids.pin_tv
        self.assertRegex(pin_a, r'^[0-9]{6}$')
        self.hotel_b.branding_ids.pin_tv = '2468'
        api = self.env['stayloka.api']
        self.assertEqual(api.status(self.token_a, IP, None)['pin_setelan'], pin_a)
        self.assertEqual(api.detak(self.token_b, IP, {})['pin_setelan'], '2468')
        # TV yang belum dipasang tidak mendapat PIN siapa pun
        baru = api.daftar({}, IP)
        self.assertNotIn('pin_setelan', api.status(baru['token'], IP, None))

    def test_ganti_pin_tanpa_terbit_ulang(self):
        self.hotel_a.branding_ids.with_user(self.owner_a).pin_tv = '97531'
        self.assertEqual(self.env['stayloka.api'].status(self.token_a, IP, None)['pin_setelan'], '97531')

    def test_pin_harus_angka(self):
        for salah in ('123', '123456789', '12ab', False):
            with self.assertRaises(ValidationError):
                self.hotel_a.branding_ids.pin_tv = salah

    def test_staf_tidak_bisa_membaca_pin(self):
        with self.assertRaises(AccessError):
            self.hotel_a.branding_ids.with_user(self.staf_a).read(['pin_tv'])
        with self.assertRaises(AccessError):
            self.hotel_b.branding_ids.with_user(self.owner_a).read(['pin_tv'])

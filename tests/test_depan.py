"""Halaman depan di alamat utama."""
from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'stayloka')
class TestHalamanDepan(HttpCase):

    def test_pengunjung_melihat_halaman_depan(self):
        jawaban = self.url_open('/', allow_redirects=False)
        self.assertEqual(jawaban.status_code, 200)
        self.assertIn('text/html', jawaban.headers['Content-Type'])
        self.assertIn('Sambut tamu di', jawaban.text)
        self.assertIn('href="/web/login"', jawaban.text)

    def test_halaman_privasi_dan_ketentuan(self):
        for alamat, isi in (('/privasi', 'Kebijakan Privasi'), ('/privacy', 'Privacy Policy'),
                            ('/ketentuan', 'Syarat &amp; Ketentuan'), ('/terms', 'Terms &amp; Conditions')):
            jawaban = self.url_open(alamat, allow_redirects=False)
            self.assertEqual(jawaban.status_code, 200, alamat)
            self.assertIn('text/html', jawaban.headers['Content-Type'], alamat)
            self.assertIn(isi, jawaban.text, alamat)
        self.assertEqual(self.url_open('/stayloka/static/landing/halaman.css').status_code, 200)

    def test_footer_menautkan_halaman_legal(self):
        jawaban = self.url_open('/')
        self.assertIn('href="/privasi"', jawaban.text)
        self.assertIn('href="/ketentuan"', jawaban.text)

    def test_landing_memuat_bagian_faq(self):
        jawaban = self.url_open('/')
        self.assertIn('id="faq"', jawaban.text)
        self.assertIn('href="#faq"', jawaban.text)
        self.assertGreaterEqual(jawaban.text.count('class="tanya"'), 8)

    def test_landing_memuat_empat_paket(self):
        jawaban = self.url_open('/')
        for nama in ('Mulai', 'Villa', 'Hotel', 'Premium'):
            self.assertIn('<h3>%s</h3>' % nama, jawaban.text)
        self.assertIn('data-wa="Mulai"', jawaban.text)
        self.assertIn('Rp 300.000', jawaban.text)

    def test_berkas_yang_dipakai_halaman_tersedia(self):
        for berkas in ('Regular', 'SemiBold', 'Bold', 'ExtraBold'):
            jawaban = self.url_open('/stayloka/static/landing/fonts/PlusJakartaSans-%s.ttf' % berkas)
            self.assertEqual(jawaban.status_code, 200, berkas)
        for gambar in (
                'tv-id.jpg', 'tv-en.jpg', 'tv-layanan-id.jpg', 'tv-layanan-en.jpg',
                'tv-sambutan-id.jpg', 'tv-sambutan-en.jpg', 'tv-detail-id.jpg', 'tv-detail-en.jpg', 'tv-pesan-id.jpg', 'tv-pesan-en.jpg',
                'qr-contoh.svg', 'pratinjau.jpg'):
            jawaban = self.url_open('/stayloka/static/landing/gambar/%s' % gambar)
            self.assertEqual(jawaban.status_code, 200, gambar)

    def test_yang_sudah_masuk_langsung_ke_aplikasi(self):
        new_test_user(self.env, login='uji.depan', password='uji.depan.sandi', groups='base.group_user')
        self.authenticate('uji.depan', 'uji.depan.sandi')
        jawaban = self.url_open('/', allow_redirects=False)
        self.assertEqual(jawaban.status_code, 303)
        self.assertIn('/odoo', jawaban.headers['Location'])

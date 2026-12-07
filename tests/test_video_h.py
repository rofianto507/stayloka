"""Tahap H: latar belakang TV berupa video (MP4/H.264, maks 25 MB) dengan gambar sebagai cadangan."""
import base64
import hashlib

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, tagged

from .test_api_f import ApiDasar, png


def mp4(isi=b'', merek=b'isom', kodek=b'avc1', ukuran=2048):
    """Berkas MP4 palsu: kepala 'ftyp' yang sah + penanda kodek, cukup untuk pemeriksaan jenis berkas."""
    kepala = b'\x00\x00\x00\x18ftyp' + merek + b'\x00\x00\x02\x00' + merek + kodek
    return base64.b64encode((kepala + isi).ljust(ukuran, b'\x00'))


@tagged('post_install', '-at_install', 'stayloka')
class TestVideoLatar(ApiDasar, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._siapkan()
        cls.branding = cls.hotel_a.branding_ids

    def _pasang_video(self, **tambahan):
        vals = {'jenis_latar': 'video', 'video_latar': mp4(b'video-satu'), 'video_nama': 'latar.mp4',
                'gambar_latar': png('navy')}
        vals.update(tambahan)
        self.branding.with_user(self.owner_a).write(vals)

    def _get(self, jalur, token):
        return self.opener.get(self.base_url() + jalur, timeout=60, headers={
            'X-Odoo-Database': self.env.cr.dbname, 'Authorization': 'Bearer %s' % token})

    def test_hanya_mp4_h264_dan_maks_25mb(self):
        Branding = self.branding.with_user(self.owner_a)
        Branding.write({'video_latar': mp4(b'ok', merek=b'mp42')})  # sah
        salah = {
            'png': png('red'),
            'webm': base64.b64encode(b'\x1a\x45\xdf\xa3' + b'\x00' * 100),
            'quicktime': mp4(merek=b'qt  '),
            'hevc': mp4(kodek=b'hvc1'),
            'teks': base64.b64encode(b'bukan video'),
            'terlalu besar': mp4(ukuran=25 * 1024 * 1024 + 1),
        }
        for nama, isi in salah.items():
            with self.assertRaises(UserError, msg=nama):
                Branding.write({'video_latar': isi})

    def test_latar_video_wajib_ada_video_dan_gambar_cadangan(self):
        Branding = self.branding.with_user(self.owner_a)
        Branding.write({'gambar_latar': False})
        with self.assertRaises(ValidationError):  # tanpa video
            Branding.write({'jenis_latar': 'video'})
        with self.assertRaises(ValidationError):  # video ada, gambar cadangan kosong
            Branding.write({'jenis_latar': 'video', 'video_latar': mp4(b'x')})
        self._pasang_video()
        self.assertEqual(self.branding.jenis_latar, 'video')

    def test_staf_tidak_bisa_mengubah_latar(self):
        with self.assertRaises(AccessError):
            self.branding.with_user(self.staf_a).write({'video_latar': mp4(b'x')})

    def test_video_sampai_ke_tv_dan_tetap_untuk_versi_terbit(self):
        self._pasang_video()
        self.hotel_a.with_user(self.owner_a).action_terbitkan()
        konf = self._get('/stayloka/api/tv/konfigurasi?versi=0', self.token_a).json()['data']['konfigurasi']
        latar = konf['branding']
        self.assertEqual(latar['latar_jenis'], 'video')
        self.assertTrue(latar['gambar_latar'], 'gambar tetap ada sebagai cadangan')
        video = latar['latar_video']
        jawab = self._get(video['url'], self.token_a)
        self.assertEqual(jawab.status_code, 200)
        self.assertEqual(jawab.headers['Content-Type'], 'video/mp4')
        self.assertEqual(hashlib.sha1(jawab.content).hexdigest(), video['sha1'])
        self.assertEqual(self._get(video['url'], self.token_b).status_code, 404, 'milik properti lain')

        # Video diganti di draf, belum diterbitkan: TV masih mendapat video versi terbit
        self._pasang_video(video_latar=mp4(b'video-dua'))
        jawab = self._get(video['url'], self.token_a)
        self.assertEqual(jawab.status_code, 200)
        self.assertEqual(hashlib.sha1(jawab.content).hexdigest(), video['sha1'])

        # Terbit lagi: video baru; beralih ke gambar: tidak ada video di konfigurasi
        self.hotel_a.with_user(self.owner_a).action_terbitkan()
        baru = self._get('/stayloka/api/tv/konfigurasi?versi=1', self.token_a).json()['data']['konfigurasi']
        self.assertNotEqual(baru['branding']['latar_video']['sha1'], video['sha1'])
        self.branding.with_user(self.owner_a).write({'jenis_latar': 'gambar'})
        self.hotel_a.with_user(self.owner_a).action_terbitkan()
        akhir = self._get('/stayloka/api/tv/konfigurasi?versi=2', self.token_a).json()['data']['konfigurasi']
        self.assertEqual(akhir['branding']['latar_jenis'], 'gambar')
        self.assertIsNone(akhir['branding']['latar_video'])

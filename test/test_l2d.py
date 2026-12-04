"""Unit tests for scripts/l2d.py. Run: python -m unittest discover -s test -p 'test_*.py'"""
import hashlib
import importlib.util
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))
import l2d  # noqa: E402

FIXTURES = HERE / 'fixtures'


def row(image):
    """The pixels of a one-row image."""
    return [image.getpixel((x, 0)) for x in range(image.width)]
NAMES = json.loads((FIXTURES / 'names.json').read_text('utf-8'))


class Naming(unittest.TestCase):
    def test_shared_naming_table(self):
        for row in NAMES:
            self.assertEqual(l2d.slug_for(row['skinId']), row['slug'])
            self.assertEqual(l2d.folder_for(row['skinId'], row['md5']), row['folder'])
            self.assertEqual(l2d.bundle_name_for(row['dynIllustId']), row['bundle'])
            self.assertEqual(l2d.download_name(row['bundle']), row['download'])

    def test_bad_names_are_refused(self):
        for bad in ['', 'char_1/2#3', 'char_x@y', '../char#1', 'char x#1']:
            with self.assertRaises(l2d.SyncError):
                l2d.slug_for(bad)
        with self.assertRaises(l2d.SyncError):
            l2d.folder_for('char_1044_hsgma2#2', 'B1259EDB8FFF5A0A56F0B01FE29DC6D9')
        with self.assertRaises(l2d.SyncError):
            l2d.bundle_name_for('dyn_portrait_char_1044_hsgma2')

    def test_download_url(self):
        self.assertEqual(
            l2d.download_url('https://cdn.example/assetbundle/official/', 'Android', '26-09-23', 'arts/dynchars/char_113_cqbw_epoque#7.ab'),
            'https://cdn.example/assetbundle/official/Android/assets/26-09-23/arts_dynchars_char_113_cqbw_epoque__7.dat')
        # The shared shader bundle's brackets are percent-encoded, as the CDN expects.
        self.assertEqual(l2d.download_url('https://cdn.example/a', 'Android', 'r', l2d.SHADER_BUNDLE),
                         'https://cdn.example/a/Android/assets/r/%5Buc%5Dshaders.dat')
        self.assertEqual(l2d.download_url('https://cdn.example/a', 'Android', 'r', '[uc]shaders.e9507f.ab'),
                         'https://cdn.example/a/Android/assets/r/%5Buc%5Dshaders.e9507f.dat')

    def test_shared_bundle_comes_from_the_list(self):
        listing = {'abInfos': [{'name': '[uc]shaders.ab', 'md5': 'BB6EF923F727530ACBCE13830F54500A', 'totalSize': 734409, 'abSize': 927045}]}
        self.assertEqual(l2d.shared_bundle(listing, '[UC]shaders.ab'),
                         l2d.SharedBundle('[uc]shaders.ab', 'bb6ef923f727530acbce13830f54500a', 734409, 927045))
        self.assertIsNone(l2d.shared_bundle(listing, 'shaders/other.ab'))
        with self.assertRaises(l2d.SyncError):
            l2d.shared_bundle({'abInfos': [{'name': '[uc]shaders.ab', 'md5': 'x'}]}, '[uc]shaders.ab')

    def test_shared_bundle_matches_cn_content_hashed_names(self):
        cn_listing = {'abInfos': [
            {'name': '[uc]shaders.e9507f.ab', 'md5': '72c1d12680865806ef3367cc7ae8ba64', 'totalSize': 1010519, 'abSize': 1286301},
            {'name': 'refs/fx/texture/flow.f40408.ab', 'md5': 'a' * 32, 'totalSize': 11436767, 'abSize': 12000000},
        ]}
        self.assertEqual(l2d.shared_bundle(cn_listing, '[uc]shaders.ab'),
                         l2d.SharedBundle('[uc]shaders.e9507f.ab', '72c1d12680865806ef3367cc7ae8ba64', 1010519, 1286301))
        self.assertEqual(l2d.shared_bundle(cn_listing, 'refs/fx/texture/flow.ab'),
                         l2d.SharedBundle('refs/fx/texture/flow.f40408.ab', 'a' * 32, 11436767, 12000000))
        exact_and_hashed = {'abInfos': [
            cn_listing['abInfos'][0],
            {'name': '[uc]shaders.ab', 'md5': 'b' * 32, 'totalSize': 1, 'abSize': 2},
        ]}
        self.assertEqual(l2d.shared_bundle(exact_and_hashed, '[uc]shaders.ab').bundle, '[uc]shaders.ab')
        ambiguous = {'abInfos': [
            cn_listing['abInfos'][0],
            {'name': '[uc]shaders.deadbe.ab', 'md5': 'c' * 32, 'totalSize': 1, 'abSize': 2},
        ]}
        with self.assertRaises(l2d.SyncError):
            l2d.shared_bundle(ambiguous, '[uc]shaders.ab')


class Planning(unittest.TestCase):
    skin_table = {'charSkins': {
        'char_1044_hsgma2#2': {'dynIllustId': 'dyn_illust_char_1044_hsgma2_2'},
        'char_1046_sbell2@ambienceSynesthesia#8': {'dynIllustId': 'dyn_illust_char_1046_sbell2_ambienceSynesthesia#8'},
        'char_9999_new@sale#1': {'dynIllustId': 'dyn_illust_char_9999_new_sale#1'},
        'char_1044_hsgma2#1': {'dynIllustId': None},
    }}
    hot_update_list = {'abInfos': [
        {'name': 'arts/dynchars/char_1044_hsgma2_2.ab', 'md5': 'b1259edb8fff5a0a56f0b01fe29dc6d9', 'totalSize': 5387485, 'abSize': 5977591},
        {'name': 'arts/dynchars/char_1046_sbell2_ambiencesynesthesia#8.ab', 'md5': 'f' * 32, 'totalSize': 10, 'abSize': 20},
        {'name': 'arts/dynchars/effect.ab', 'md5': 'e' * 32, 'totalSize': 1, 'abSize': 1},
    ]}

    def test_picks_listed_dynamic_skins_only(self):
        plan = l2d.plan_models(self.skin_table, self.hot_update_list)
        self.assertEqual([m.skin_id for m in plan.models], ['char_1044_hsgma2#2', 'char_1046_sbell2@ambienceSynesthesia#8'])
        self.assertEqual(plan.unlisted, ['char_9999_new@sale#1'])
        self.assertEqual(plan.models[0].folder, 'models/char_1044_hsgma2_2/b1259edb8fff')
        self.assertEqual(plan.models[1].bundle, 'arts/dynchars/char_1046_sbell2_ambiencesynesthesia#8.ab')

    def test_special_illustration_is_planned_from_its_native_tag(self):
        table = {'charSkins': {'char_1044_hsgma2#2': {'dynIllustId': 'dyn_illust_char_1044_hsgma2_2'}},
                 'spDynSkins': {'char_1044_hsgma2#2': {'spDynIllustId': 'sp_dyn_illust_char_1044_hsgma2_2'}}}
        plan = l2d.plan_models(table, self.hot_update_list)
        self.assertEqual([m.skin_id for m in plan.models], ['char_1044_hsgma2#2', 'char_1044_hsgma2#2^sp_dyn'])
        self.assertEqual(plan.models[1].folder, 'models/char_1044_hsgma2_2_sp_dyn/b1259edb8fff')
        self.assertEqual(plan.models[0].bundle, plan.models[1].bundle)
        self.assertIsNone(plan.models[1].dyn_entrance_id)

    def test_folder_name_collisions_are_refused(self):
        table = {'charSkins': {'char_1@a#1': {'dynIllustId': 'dyn_illust_char_1_a#1'}, 'char_1_a#1': {'dynIllustId': 'dyn_illust_char_1_a_1'}}}
        hul = {'abInfos': [{'name': 'arts/dynchars/char_1_a#1.ab', 'md5': 'a' * 32}, {'name': 'arts/dynchars/char_1_a_1.ab', 'md5': 'b' * 32}]}
        with self.assertRaises(l2d.SyncError):
            l2d.plan_models(table, hul)


class Atlas(unittest.TestCase):
    def test_two_page_atlas_is_rewritten_byte_for_byte(self):
        original = (FIXTURES / 'two-page.atlas').read_text('utf-8')
        rewritten, names = l2d.rewrite_atlas(original, 'page')
        self.assertEqual(rewritten, (FIXTURES / 'two-page.rewritten.atlas').read_text('utf-8'))
        self.assertEqual(names, ['dyn_illust_char_2014_nian.png', 'dyn_illust_char_2014_nian2.png'])
        self.assertEqual(l2d.atlas_page_sizes(original), [(2048, 2048), (2048, 1024)])

    def test_hash_in_page_names_crlf_and_bom_survive(self):
        text = '﻿dyn_illust_char_1012_skadi2_iteration#2.png\r\nsize: 4,4\r\nformat: RGBA8888\r\nfilter: Linear,Linear\r\nrepeat: none\r\nregion#1\r\n  rotate: false\r\n'
        rewritten, names = l2d.rewrite_atlas(text, 'page')
        self.assertEqual(names, ['dyn_illust_char_1012_skadi2_iteration#2.png'])
        self.assertEqual(rewritten, '﻿page0.webp\r\nsize: 4,4\r\nformat: RGBA8888\r\nfilter: Linear,Linear\r\nrepeat: none\r\nregion#1\r\n  rotate: false\r\n')

    def test_region_names_that_look_like_files_are_not_pages(self):
        text = 'a.png\nsize: 4,4\nformat: RGBA8888\nfilter: Linear,Linear\nrepeat: none\nhair.png\n  rotate: false\n  xy: 0, 0\n'
        self.assertEqual(l2d.atlas_page_names(text), ['a.png'])

    def test_repeated_or_missing_pages_are_refused(self):
        page = 'p.png\nsize: 1,1\nformat: RGBA8888\nfilter: Linear,Linear\nrepeat: none\n'
        with self.assertRaises(l2d.SyncError):
            l2d.rewrite_atlas(page + '\n' + page, 'page')
        with self.assertRaises(l2d.SyncError):
            l2d.rewrite_atlas('just text\nno header\n', 'page')

    def test_texture_name_for_page(self):
        self.assertEqual(l2d.texture_name_for_page('dyn_illust_char_2014_nian2.png'), 'dyn_illust_char_2014_nian2')
        self.assertEqual(l2d.texture_name_for_page('page'), 'page')


class Textures(unittest.TestCase):
    def test_premultiply_rounds_like_rgb_times_alpha_over_255(self):
        image = Image.new('RGBA', (4, 1))
        image.putdata([(255, 128, 0, 128), (200, 100, 50, 0), (10, 20, 30, 255), (255, 255, 255, 1)])
        self.assertEqual(row(l2d.premultiply(image)), [(128, 64, 0, 128), (0, 0, 0, 0), (10, 20, 30, 255), (1, 1, 1, 1)])

    def test_mask_join_uses_the_blue_channel_and_resizes(self):
        page = Image.new('RGBA', (4, 4), (100, 150, 200, 255))
        mask = Image.new('RGB', (2, 2), (0, 0, 77))
        joined = l2d.join_alpha(page, mask)
        self.assertEqual(joined.size, (4, 4))
        self.assertEqual(joined.getpixel((3, 3)), (100, 150, 200, 77))

    def test_alpha8_mask_uses_its_alpha(self):
        mask = Image.new('RGBA', (2, 1), (0, 0, 0, 0))
        mask.putpixel((1, 0), (0, 0, 0, 90))
        self.assertEqual(row(l2d.mask_channel(mask)), [0, 90])


    def test_webp_is_lossless(self):
        image = l2d.premultiply(Image.effect_noise((64, 48), 80).convert('RGBA'))
        data = l2d.encode_webp(image)
        self.assertEqual(data[12:16], b'VP8L')
        with Image.open(io.BytesIO(data)) as back:
            self.assertEqual(back.convert('RGBA').tobytes(), image.tobytes())


PAGES = FIXTURES / 'pages'


def fixture_image(name):
    with Image.open(PAGES / name) as image:
        return image.convert('RGBA') if image.mode == 'RGBA' else image.convert('RGB')


def semi_colour(image):
    """Mean max(r, g, b) of the texels with alpha 16-63."""
    data = image.convert('RGBA').tobytes()
    values = [max(data[i:i + 3]) for i in range(0, len(data), 4) if 16 <= data[i + 3] < 64]
    return sum(values) / len(values)


class PageAlpha(unittest.TestCase):
    """64x64 crops of real Global page textures (test/fixtures/pages, see README there):
    masked-rgb.png + masked-alpha.png from chen2#2 (ETC RGB plus a separate [alpha] mask, RGB already
    premultiplied by the game) and straight-rgba.png from hsgma2#2 (one ASTC RGBA texture, straight
    alpha with colour bleed). Each crop holds alpha-0 texels and texels with alpha 16-63."""

    def setUp(self):
        self.masked_rgb = fixture_image('masked-rgb.png')
        self.masked_alpha = fixture_image('masked-alpha.png')
        self.straight = fixture_image('straight-rgba.png')
        self.joined = l2d.join_alpha(self.masked_rgb, self.masked_alpha)

    def test_fixtures_hold_both_alpha_bands(self):
        for image in (self.joined, self.straight):
            histogram = image.getchannel('A').histogram()
            self.assertGreaterEqual(histogram[0], 1000)
            self.assertGreaterEqual(sum(histogram[16:64]), 500)

    def test_classifies_the_real_crops(self):
        masked = l2d.classify_alpha(self.joined)
        self.assertEqual(masked['alpha'], 'premultiplied', masked)
        self.assertLess(masked['transparentColour'], 1)
        straight = l2d.classify_alpha(self.straight)
        self.assertEqual(straight['alpha'], 'straight', straight)
        self.assertGreater(straight['transparentColour'], 50)
        self.assertEqual(l2d.classify_alpha(l2d.premultiply(self.straight))['alpha'], 'premultiplied')

    def test_masked_page_keeps_the_shipped_colour(self):
        page, info = l2d.prepare_page(self.masked_rgb, self.masked_alpha)
        self.assertEqual(page.tobytes(), self.joined.tobytes())
        self.assertTrue(info['mask'])
        self.assertEqual(info['alpha'], 'premultiplied')
        # The bug this guards against: premultiplying the already premultiplied RGB again
        # darkens the semi-transparent texels (glows, soft edges) to a fraction of their colour.
        self.assertNotEqual(page.tobytes(), l2d.premultiply(self.joined).tobytes())
        self.assertGreater(semi_colour(page), 10)
        self.assertLess(semi_colour(l2d.premultiply(self.joined)), semi_colour(page) / 4)

    def test_straight_page_is_premultiplied(self):
        page, info = l2d.prepare_page(self.straight)
        self.assertEqual(page.tobytes(), l2d.premultiply(self.straight).tobytes())
        self.assertFalse(info['mask'])
        self.assertEqual(info['alpha'], 'straight')

    def test_an_rgba_page_that_ships_premultiplied_is_kept_as_shipped(self):
        # Goldenglow's summer#12 page: one RGBA texture, already premultiplied (0.01 and 0.7%).
        # Premultiplying it again would darken every soft edge, as with a masked page.
        page, info = l2d.prepare_page(self.joined)
        self.assertEqual(page.tobytes(), self.joined.tobytes())
        self.assertFalse(info['mask'])
        self.assertEqual(info['alpha'], 'premultiplied')

    def test_a_page_that_does_not_match_its_path_fails(self):
        # A straight texture with a mask.
        with self.assertRaisesRegex(l2d.SyncError, 'should be premultiplied alpha but looks straight'):
            l2d.prepare_page(self.straight, self.straight.getchannel('A').convert('RGB'))
        # Nothing to measure (fully opaque, as an ETC RGB page is before its mask joins): unclear.
        with self.assertRaisesRegex(l2d.SyncError, 'looks unclear'):
            l2d.prepare_page(self.masked_rgb)

    def test_measurements_that_disagree_are_unclear(self):
        # Black under alpha 0 (reads premultiplied) but bright colour at alpha 16-63 (reads straight).
        image = Image.new('RGBA', (32, 8), (0, 0, 0, 0))
        for x in range(32):
            for y in range(4, 8):
                image.putpixel((x, y), (200, 200, 200, 30))
        self.assertEqual(l2d.classify_alpha(image)['alpha'], 'unclear')

    def test_page_is_resized_to_the_atlas_size(self):
        page, info = l2d.prepare_page(self.straight, None, (32, 32))
        self.assertEqual(page.size, (32, 32))
        self.assertEqual(info['resizedFrom'], [64, 64])
        _, same = l2d.prepare_page(self.straight, None, (64, 64))
        self.assertNotIn('resizedFrom', same)


class Entrance(unittest.TestCase):
    """The entrance sequence a skin with a dynEntranceId plays before its illustration."""

    def test_planning_carries_the_entrance_id(self):
        table = {'charSkins': {
            'char_1012_skadi2@iteration#2': {'dynIllustId': 'dyn_illust_char_1012_skadi2_iteration#2',
                                             'dynEntranceId': 'dyn_entrance_char_1012_skadi2_iteration#2'},
            'char_1044_hsgma2#2': {'dynIllustId': 'dyn_illust_char_1044_hsgma2_2', 'dynEntranceId': None},
        }}
        hot = {'abInfos': [{'name': 'arts/dynchars/char_1012_skadi2_iteration#2.ab', 'md5': 'a' * 32},
                           {'name': 'arts/dynchars/char_1044_hsgma2_2.ab', 'md5': 'b' * 32}]}
        plan = {p.skin_id: p for p in l2d.plan_models(table, hot).models}
        self.assertEqual(plan['char_1012_skadi2@iteration#2'].dyn_entrance_id, 'dyn_entrance_char_1012_skadi2_iteration#2')
        self.assertIsNone(plan['char_1044_hsgma2#2'].dyn_entrance_id)
        table['charSkins']['char_1044_hsgma2#2']['dynEntranceId'] = '../x'
        with self.assertRaisesRegex(l2d.SyncError, 'unexpected dynEntranceId'):
            l2d.plan_models(table, hot)

    def test_only_the_skins_own_entrance_prefab_counts(self):
        container = {
            'dyn/arts/dynchars/char_1012_skadi2/dyn_illust_char_1012_skadi2_iteration#2.prefab': 1,
            'dyn/arts/dyncharstart/char_1012_skadi2/Dyn_Entrance_char_1012_skadi2_iteration#2.prefab': 2,
            'dyn/arts/dyncharstart/char_1012_skadi2/dyn_entrance_char_1012_skadi2_other#3.prefab': 3,
            'dyn/arts/dynportraits/char_1012_skadi2/dyn_portrait_char_1012_skadi2_iteration#2.prefab': 4,
        }
        self.assertEqual(l2d.entrance_prefab_roots(container, 'dyn_entrance_char_1012_skadi2_iteration#2'), [2])
        self.assertEqual(l2d.entrance_prefab_roots(container, 'dyn_entrance_char_9_none#1'), [])

    def test_the_soundtrack_is_found_by_the_entrance_id(self):
        path = ('dyn/audio/sound_beta_2/dynentrance/dyn_entrance_char_1012_skadi2_iteration#2/'
                'dyn_entrance_char_1012_skadi2_iteration#2.ogg')
        container = {path: 9, 'dyn/audio/sound_beta_2/dynentrance/dyn_entrance_char_2/dyn_entrance_char_2.ogg': 8}
        self.assertEqual(l2d.entrance_audio_path(container, 'dyn_entrance_char_1012_skadi2_iteration#2'), path)
        self.assertIsNone(l2d.entrance_audio_path(container, 'dyn_entrance_char_3#1'))

    def test_wav_becomes_an_mp3_of_the_same_length(self):
        import math
        import struct
        import wave
        rate, seconds = 44100, 1.5
        frames = int(rate * seconds)
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as out:
            out.setnchannels(2)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(b''.join(struct.pack('<hh', v, v) for v in (int(8000 * math.sin(i / 20)) for i in range(frames))))
        mp3, duration = l2d.wav_to_mp3(buffer.getvalue())
        self.assertEqual(duration, 1.5)
        self.assertTrue(mp3[:3] == b'ID3' or (mp3[0] == 0xFF and mp3[1] & 0xE0 == 0xE0), mp3[:4])
        # 160 kbit/s: about 30 KB for 1.5 s, far smaller than the 265 KB of PCM.
        self.assertLess(len(mp3), 60_000)
        self.assertGreater(len(mp3), 15_000)
        with self.assertRaisesRegex(l2d.SyncError, 'not a readable WAV'):
            l2d.wav_to_mp3(b'RIFF nonsense')


class Skeletons(unittest.TestCase):
    def test_format_and_version(self):
        binary = bytes([5]) + b'hash' + bytes([7]) + b'3.8.99' + b'\x00rest'
        self.assertFalse(l2d.is_json_skeleton(binary))
        self.assertEqual(l2d.spine_version(binary), '3.8.99')
        json_skeleton = b'\xef\xbb\xbf  {"skeleton":{"hash":"x","spine":"3.8.99"}}'
        self.assertTrue(l2d.is_json_skeleton(json_skeleton))
        self.assertEqual(l2d.spine_version(json_skeleton), '3.8.99')
        self.assertEqual(l2d.spine_version((FIXTURES / 'tiny' / 'skeleton.json').read_bytes()), '3.8.99')
        with self.assertRaises(l2d.SyncError):
            l2d.spine_version(bytes([5]) + b'hash' + bytes([4]) + b'bad')

    def test_textasset_bytes_survive_surrogateescape(self):
        raw = bytes(range(256))
        self.assertEqual(l2d.script_bytes(raw.decode('utf-8', 'surrogateescape')), raw)
        self.assertEqual(l2d.script_bytes(memoryview(raw)), raw)

    def test_main_skeleton_choice(self):
        names = ['dyn_illust_char_1012_skadi2_iteration#2.skel', 'dyn_illust_char_1012_skadi2_iteration#2_Start.skel',
                 'dyn_portrait_char_1012_skadi2_iteration#2.skel']
        kept = [n for n in names if l2d.is_main_illust_name(n)]
        self.assertEqual(kept, ['dyn_illust_char_1012_skadi2_iteration#2.skel'])
        # Ling's entrance carries the skin number after _Start.
        self.assertFalse(l2d.is_main_illust_name('dyn_illust_char_2023_ling_nian_Start#12.skel'))
        self.assertTrue(l2d.is_main_illust_name('dyn_illust_char_2023_ling_nian#12.skel'))
        self.assertTrue(l2d.is_main_illust_name('dyn_illust_char_9999_restart#3.skel'))
        # Nian's Elite 2 files are not named after the id; a single candidate is taken as is.
        self.assertEqual(l2d.pick_one(['dyn_illust_char_2014_nian2.skel'], str, 'dyn_illust_char_2014_nian_2', 'skeleton'), 'dyn_illust_char_2014_nian2.skel')
        two = ['dyn_illust_char_4087_ines_ambienceSynesthesia#5', 'dyn_illust_char_4087_ines_other']
        self.assertEqual(l2d.pick_one(two, str, 'dyn_illust_char_4087_ines_ambiencesynesthesia#5', 'skeleton'), two[0])
        with self.assertRaises(l2d.SyncError):
            l2d.pick_one(['dyn_illust_a.skel', 'dyn_illust_b.skel'], str, 'dyn_illust_c', 'skeleton')


def ref(path_id):
    return {'m_FileID': 0, 'm_PathID': path_id}


def kalts_boc6_objects():
    """The shape of char_003_kalts@boc#6's bundle (client 26-09-23-17-49-43_b9cc4a), with its real
    path ids: the illustration and the entrance prefab each play a SkeletonDataAsset, and both
    assets and both skeleton TextAssets carry the same name, dyn_illust_char_003_kalts_boc#6."""
    MAIN, ENTRANCE, PORTRAIT = -2096080466811986913, 4579426428020546609, -7379411200760748063
    objects = {
        # dyn/arts/dynchars/...: root GameObject -> Transform -> child GameObject -> SkeletonAnimation
        10: ('GameObject', {'m_Name': 'dyn_illust_char_003_kalts_boc#6', 'm_Component': [{'component': ref(11)}]}),
        11: ('Transform', {'m_GameObject': ref(10), 'm_Father': ref(0), 'm_Children': [ref(13)]}),
        12: ('GameObject', {'m_Name': 'spine', 'm_Component': [{'component': ref(13)}, {'component': ref(14)}, {'component': ref(15)}]}),
        13: ('Transform', {'m_GameObject': ref(12), 'm_Father': ref(11), 'm_Children': []}),
        14: ('MonoBehaviour', {'skeletonDataAsset': ref(MAIN), '_animationName': 'Idle', 'loop': 1}),
        15: ('MonoBehaviour', {'skeletonRenderer': ref(14), 'boneName': 'B_Root'}),  # a BoneFollower: no skeleton
        # dyn/arts/dyncharstart/...
        20: ('GameObject', {'m_Name': 'dyn_entrance_char_003_kalts_boc#6', 'm_Component': [{'component': ref(21)}, {'component': ref(22)}]}),
        21: ('Transform', {'m_GameObject': ref(20), 'm_Father': ref(0), 'm_Children': []}),
        22: ('MonoBehaviour', {'skeletonDataAsset': ref(ENTRANCE), '_animationName': 'Start', 'loop': 0}),
        # dyn/arts/dynportraits/...
        30: ('GameObject', {'m_Name': 'dyn_portrait_char_003_kalts_boc#6', 'm_Component': [{'component': ref(31)}]}),
        31: ('MonoBehaviour', {'skeletonDataAsset': ref(PORTRAIT)}),
        # A SkeletonDataAsset in another file is never followed.
        40: ('MonoBehaviour', {'skeletonDataAsset': {'m_FileID': 1, 'm_PathID': 99}}),
    }
    container = {
        'dyn/arts/dynchars/char_003_kalts/dyn_illust_char_003_kalts_boc#6.prefab': 10,
        'dyn/arts/dyncharstart/char_003_kalts/dyn_entrance_char_003_kalts_boc#6.prefab': 20,
        'dyn/arts/dynportraits/char_003_kalts/dyn_portrait_char_003_kalts_boc#6.prefab': 30,
        'dyn/audio/sound_beta_2/dynentrance/dyn_entrance_char_003_kalts_boc#6/dyn_entrance_char_003_kalts_boc#6.ogg': 50,
    }
    linked = [(MAIN, 'dyn_illust_char_003_kalts_boc#6.skel'), (ENTRANCE, 'dyn_illust_char_003_kalts_boc#6.skel'),
              (PORTRAIT, 'dyn_portrait_char_003_kalts_boc#6.skel')]
    return objects, container, linked, MAIN


class SkeletonChoice(unittest.TestCase):
    def test_kalts_boc6_takes_the_skeleton_its_illustration_prefab_plays(self):
        objects, container, linked, main = kalts_boc6_objects()
        dyn = 'dyn_illust_char_003_kalts_boc#6'
        roots = l2d.illust_prefab_roots(container, dyn)
        self.assertEqual(roots, [10])
        in_prefab = l2d.skeleton_data_in_prefabs(roots, objects.get)
        self.assertEqual(in_prefab, {main})
        self.assertEqual(l2d.choose_illust_skeleton(linked, in_prefab, dyn), (main, 'prefab'))
        # By name alone the two identically named skeletons cannot be told apart.
        with self.assertRaisesRegex(l2d.SyncError, 'found 2'):
            l2d.choose_illust_skeleton(linked, set(), dyn)

    def test_prefab_is_matched_case_insensitively_and_entrance_prefabs_never_count(self):
        objects, container, linked, main = kalts_boc6_objects()
        upper = {path.replace('kalts_boc', 'KALTS_boc'): root for path, root in container.items()}
        self.assertEqual(l2d.illust_prefab_roots(upper, 'dyn_illust_char_003_kalts_boc#6'), [10])
        only_entrance = {path: root for path, root in container.items() if '/dynchars/' not in path}
        self.assertEqual(l2d.illust_prefab_roots(only_entrance, 'dyn_illust_char_003_kalts_boc#6'), [])

    def test_without_a_prefab_names_decide(self):
        # Skadi: illustration, _Start entrance and portrait, all differently named.
        linked = [(1, 'dyn_illust_char_1012_skadi2_iteration#2.skel'), (2, 'dyn_illust_char_1012_skadi2_iteration#2_Start.skel'),
                  (3, 'dyn_portrait_char_1012_skadi2_iteration#2.skel')]
        self.assertEqual(l2d.choose_illust_skeleton(linked, set(), 'dyn_illust_char_1012_skadi2_iteration#2'), (1, 'name'))
        # Ling: the entrance name carries #12 after _Start.
        linked = [(1, 'dyn_illust_char_2023_ling_nian#12.skel'), (2, 'dyn_illust_char_2023_ling_nian_Start#12.skel')]
        self.assertEqual(l2d.choose_illust_skeleton(linked, set(), 'dyn_illust_char_9999_unrelated#1'), (1, 'name'))
        self.assertIsNone(l2d.choose_illust_skeleton([(3, 'dyn_portrait_x.skel')], set(), 'dyn_illust_x'))

    def test_walk_stops_at_missing_objects_and_cycles(self):
        objects = {1: ('GameObject', {'m_Component': [{'component': ref(2)}, {'component': ref(404)}]}),
                   2: ('Transform', {'m_GameObject': ref(1), 'm_Children': [ref(2), ref(3)]}),
                   3: ('Transform', {'m_GameObject': ref(4), 'm_Children': []}),
                   4: ('GameObject', {'m_Component': [{'first': {'m_ClassID': 114}, 'second': ref(5)}]}),
                   5: ('MonoBehaviour', {'skeletonDataAsset': ref(77)})}
        self.assertEqual(l2d.skeleton_data_in_prefabs([1], objects.get), {77})


class FailureMemory(unittest.TestCase):
    planned = l2d.Planned('char_003_kalts@boc#6', 'dyn_illust_char_003_kalts_boc#6', 'dyn_entrance_char_003_kalts_boc#6', 'arts/dynchars/char_003_kalts_boc#6.ab',
                          'c' * 32, 7306466, 7306000)

    def test_a_failed_bundle_is_skipped_until_its_md5_or_the_code_changes(self):
        failures = {self.planned.skin_id: l2d.failure_record(self.planned, 'abcdef012345', 'res-1', 'SyncError: ' + 'x' * 900)}
        entry = failures[self.planned.skin_id]
        self.assertEqual(entry['md5'], 'c' * 32)
        self.assertEqual(len(entry['error']), 500)
        self.assertIs(l2d.known_failure(failures, self.planned, 'abcdef012345'), entry)
        self.assertIsNone(l2d.known_failure(failures, self.planned, '000000000000'))
        changed = l2d.Planned(self.planned.skin_id, self.planned.dyn_illust_id, None, self.planned.bundle, 'd' * 32, 1, 1)
        self.assertIsNone(l2d.known_failure(failures, changed, 'abcdef012345'))
        self.assertIsNone(l2d.known_failure({}, self.planned, 'abcdef012345'))


class Bundles(unittest.TestCase):
    def dat(self, payload: bytes) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('arts/dynchars/x.ab', payload)
        return buffer.getvalue()

    def test_sizes_and_md5_are_checked(self):
        payload = b'UnityFS bundle bytes'
        dat = self.dat(payload)
        planned = l2d.Planned('char_1_x#1', 'dyn_illust_char_1_x_1', None, 'arts/dynchars/x.ab', hashlib.md5(payload).hexdigest(), len(dat), len(payload))
        self.assertEqual(l2d.unpack_dat(dat, planned), payload)
        for broken in [
            l2d.Planned(planned.skin_id, planned.dyn_illust_id, None, planned.bundle, '0' * 32, len(dat), len(payload)),
            l2d.Planned(planned.skin_id, planned.dyn_illust_id, None, planned.bundle, planned.md5, len(dat) + 1, len(payload)),
            l2d.Planned(planned.skin_id, planned.dyn_illust_id, None, planned.bundle, planned.md5, len(dat), len(payload) + 1),
        ]:
            with self.assertRaises(l2d.SyncError):
                l2d.unpack_dat(dat, broken)
        with self.assertRaises(l2d.SyncError):
            l2d.unpack_dat(b'not a zip', l2d.Planned('a#1', 'dyn_illust_a_1', None, 'arts/dynchars/a.ab', 'a' * 32, 0, 0))

    @unittest.skipUnless(importlib.util.find_spec('UnityPy') and importlib.util.find_spec('lz4'), 'UnityPy/lz4 not installed')
    def test_a_local_bundle_is_checked_like_a_download(self):
        import hashlib

        payload = b'local bundle'
        planned = l2d.Planned('a#1', 'dyn_illust_a_1', None, 'arts/dynchars/a.ab', hashlib.md5(payload).hexdigest(), 0, len(payload))
        self.assertEqual(l2d.verify_bundle(payload, planned), payload)
        with self.assertRaisesRegex(l2d.SyncError, 'bytes'):
            l2d.verify_bundle(payload + b'!', planned)
        with self.assertRaisesRegex(l2d.SyncError, 'md5'):
            l2d.verify_bundle(b'local bundlf', planned)

    def test_unitypy_lz4ak_patch_installs(self):
        from UnityPy.enums.BundleFile import CompressionFlags
        from UnityPy.helpers import CompressionHelper
        l2d._patch_unitypy()
        self.assertEqual(CompressionHelper.DECOMPRESSION_MAP[CompressionFlags.LZHAM].__name__, 'decompress_lz4ak')


if __name__ == '__main__':
    unittest.main()

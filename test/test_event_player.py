"""Player media integrity and native curve conversion regression checks."""
import gzip
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from event_player_manifest import mp3_duration, validate_spine_graphics
from build_event_player import ARCHIVE, Builder, animator_clip_owner, apply_static_envelope, legacy_clip_owner


class EventPlayerTest(unittest.TestCase):
    def test_mp3_duration_counts_frames_and_rejects_truncation(self):
        # MPEG-1 Layer III, 192k, 48kHz: 576 bytes, 1152 samples.
        frame = bytes.fromhex('ff fb b4 00') + bytes(572)
        self.assertAlmostEqual(mp3_duration(frame * 250), 6)
        self.assertAlmostEqual(mp3_duration(b'ID3\x04\x00\x00\x00\x00\x00\x00' + frame), .024)
        for corrupt in (frame[:-1], b'not audio', b''):
            with self.assertRaises(AssertionError):
                mp3_duration(corrupt)

    def test_spine_atlas_pack_uses_public_extension(self):
        skeleton = json.dumps({'skeleton': {'spine': '3.8.99'}, 'animations': {'loop': {}}})
        atlas = 'page.png\nsize: 1,1\n'
        graphic = {
            'node': 0, 'loop': True, 'start': 0, 'scale': 1, 'timeScale': 1,
            'skeletonObject': '1', 'skeletonFile': 'spine-0.skel.json',
            'atlasObject': '2', 'atlasFile': 'spine-0.atlas', 'animation': 'loop',
        }
        scene = {
            'source': 'asset.json', 'duration': 1, 'spineGraphics': [graphic],
            'nodes': [{'image': {'texture': 0, 'material': 0}}],
            'materials': [{'shader': 0, 'textures': {'_MainTex': 0}}],
            'shaders': [{'name': 'Spine/SkeletonGraphic'}],
        }
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            original = {'objects': [{'id': id, 'type': 'TextAsset', 'data': {'m_Script': text}}
                                    for id, text in [('1', skeleton), ('2', atlas)]]}
            (folder / 'scene.json.gz').write_bytes(gzip.compress(json.dumps(original).encode()))
            (folder / 'spine-0.skel.json').write_text(skeleton)
            (folder / 'spine-0.atlas').write_text(atlas)
            validate_spine_graphics(scene, folder, folder, {'spine-0.skel.json', 'spine-0.atlas'})
            (folder / 'spine-0.atlas').rename(folder / 'spine-0.atlas.txt')
            graphic['atlasFile'] = 'spine-0.atlas.txt'
            with self.assertRaisesRegex(AssertionError, r'public \.atlas format'):
                validate_spine_graphics(scene, folder, folder, {'spine-0.skel.json', 'spine-0.atlas.txt'})

    def test_original_stepped_and_weighted_curve_keys_are_preserved(self):
        keys = [{'time': .25, 'value': 7, 'inSlope': math.inf, 'outSlope': -math.inf,
                 'weightedMode': 3, 'inWeight': .15, 'outWeight': .7}]
        self.assertEqual(Builder.keys(keys), [[.25, 7, None, None, 3, .15, .7]])
        self.assertEqual(Builder.keys([{'time': 0, 'value': {'x': 2}, 'inSlope': {'x': 3},
                                       'outSlope': {'x': 4}}], 'x'), [[0, 2, 3, 4, 0, 1/3, 1/3]])

    def test_selects_an_exact_local_legacy_owner(self):
        def pointer(path_id, file_id=0):
            return {'m_FileID': file_id, 'm_PathID': path_id}

        day = {'m_GameObject': pointer(1), 'm_Animations': [pointer(7)]}
        night = {'m_GameObject': pointer(2), 'm_Animations': [pointer(7)]}
        external_clip = {'m_GameObject': pointer(2), 'm_Animations': [pointer(7, file_id=1)]}
        objects = {
            '1': ('GameObject', {'m_Name': 'day'}),
            '2': ('GameObject', {'m_Name': 'night'}),
            '3': ('Animation', day),
            '4': ('Animation', night),
            '5': ('Animation', external_clip),
        }
        self.assertIs(legacy_clip_owner(objects, '7', 'day'), day)
        self.assertIs(legacy_clip_owner(objects, '7', 'night'), night)
        with self.assertRaisesRegex(ValueError, 'one local Animation owner'):
            legacy_clip_owner(objects, '7', 'missing')
        objects['6'] = ('Animation', night)
        with self.assertRaisesRegex(ValueError, 'one local Animation owner'):
            legacy_clip_owner(objects, '7', 'night')

    def test_animator_override_uses_the_effective_local_clip(self):
        def pointer(path_id, file_id=0):
            return {'m_FileID': file_id, 'm_PathID': path_id}

        animator = {'m_Controller': pointer(3)}
        pair = {'m_OriginalClip': pointer(1), 'm_OverrideClip': pointer(7)}
        objects = {
            '2': ('AnimatorController', {'m_AnimationClips': [pointer(1)]}),
            '3': ('AnimatorOverrideController', {'m_Controller': pointer(2), 'm_Clips': [pair]}),
            '4': ('Animator', animator),
        }
        self.assertIs(animator_clip_owner(objects, '7'), animator)
        with self.assertRaisesRegex(ValueError, 'unambiguous'):
            animator_clip_owner(objects, '1')
        pair['m_OverrideClip'] = pointer(0)
        self.assertIs(animator_clip_owner(objects, '1'), animator)
        pair['m_OverrideClip'] = pointer(7, file_id=1)
        with self.assertRaisesRegex(ValueError, 'unambiguous'):
            animator_clip_owner(objects, '7')
        pair['m_OverrideClip'] = pointer(7)
        objects['5'] = ('Animator', animator)
        with self.assertRaisesRegex(ValueError, 'unambiguous'):
            animator_clip_owner(objects, '7')

    def test_animating_arc_start_preserves_the_native_angle(self):
        def pointer(path_id):
            return {'m_FileID': 0, 'm_PathID': path_id}

        def axis(value=0):
            return dict.fromkeys('xy', value)

        shape = {'m_Enabled': True, 'm_Sprite': pointer(0), 'm_Material': pointer(0),
                 'm_Color': dict.fromkeys('rgba', 1), '_startAngle': 30, '_angleSpan': 90}
        go = {'m_Name': 'dot', 'm_IsActive': True,
              'm_Component': [{'component': pointer(oid)} for oid in (2, 3, 4)]}
        tr = {'m_GameObject': pointer(1), 'm_Children': [],
              **{name: axis() for name in ('m_AnchoredPosition', 'm_SizeDelta', 'm_Pivot', 'm_AnchorMin', 'm_AnchorMax')},
              'm_LocalPosition': {**axis(), 'z': 0}, 'm_LocalScale': dict.fromkeys('xyz', 1),
              'm_LocalRotation': {**axis(), 'z': 0, 'w': 1}}
        animation = {'m_GameObject': pointer(1), 'm_Animations': [pointer(5)]}
        curve = {'path': '', 'attribute': '_startAngle',
                 'curve': {'m_Curve': [{'time': 0, 'value': 30, 'inSlope': 0, 'outSlope': 0},
                                       {'time': 1, 'value': -20, 'inSlope': 0, 'outSlope': 0}]}}
        empty_size = {'path': '', 'attribute': 'm_SizeDelta.x', 'curve': {'m_Curve': []}}
        empty_depth = {'path': '', 'attribute': 'm_SizeDelta.z', 'curve': {'m_Curve': []}}
        clip = {'m_Name': 'entrance', 'm_Legacy': True, 'm_Events': [],
                'm_FloatCurves': [curve, empty_size, empty_depth],
                'm_PositionCurves': [], 'm_ScaleCurves': [], 'm_RotationCurves': []}
        builder = Builder.__new__(Builder)
        builder.home = SimpleNamespace(folder=ARCHIVE / 'test', asset={'animations': [{'id': '5', 'durationSeconds': 1}]},
                                       objects={'1': ('GameObject', go), '2': ('RectTransform', tr),
                                                '3': ('MonoBehaviour', shape), '4': ('Animation', animation),
                                                '5': ('AnimationClip', clip)})
        builder.textures, builder.materials, builder.shaders = [], [], []

        exported = builder.build('entrance')
        self.assertEqual(exported['nodes'][0]['image']['arc'], [30, 90])
        self.assertEqual(len(exported['curves']), 1)
        self.assertEqual(exported['curves'][0]['property'], 'image.arc.0')
        self.assertEqual([key[:2] for key in exported['curves'][0]['keys']], [[0, 30], [1, -20]])

        empty_depth['curve']['m_Curve'] = curve['curve']['m_Curve']
        with self.assertRaisesRegex(ValueError, 'Unknown curve property m_SizeDelta.z'):
            builder.build('entrance')

    def test_static_envelope_expands_only_the_needed_dimension(self):
        root = {'parent': None, 'size': [0, 0], 'anchorMin': [0, 0], 'anchorMax': [1, 1]}
        panel = {'parent': 0, 'size': [-20, -40], 'anchorMin': [0, 0], 'anchorMax': [1, 1]}
        for ratio, expected in ((2, [100, 0]), (1.5, [0, 160])):
            with self.subTest(ratio=ratio):
                background = {'parent': 1, 'size': [0, 0], 'position': [40, 20],
                              'anchorMin': [0, 0], 'anchorMax': [0, 0]}
                nodes = [root, panel, background]
                apply_static_envelope(nodes, [{'node': 2, 'property': 'alpha'}], 2, ratio, (1280, 720))
                self.assertEqual(background['size'], expected)
                self.assertEqual(background['anchorMin'], [0, 0])
                self.assertEqual(background['anchorMax'], [1, 1])
                self.assertEqual(background['position'], [0, 0])
                for node, property_name in ((0, 'size.1'), (1, 'anchorMax.0'), (2, 'position.0')):
                    with self.assertRaisesRegex(ValueError, 'animated layout'):
                        apply_static_envelope(nodes, [{'node': node, 'property': property_name}], 2, ratio, (1280, 720))

    def test_autoplay_loop_uses_child_relative_paths_and_authored_period(self):
        def pointer(path_id):
            return {'m_FileID': 0, 'm_PathID': path_id}

        def node(name, transform, animation):
            return {'m_Name': name, 'm_IsActive': True, 'm_Component': [
                {'component': pointer(transform)}, {'component': pointer(animation)}]}

        def transform(owner, children=()):
            xy = {'x': 0, 'y': 0}
            return {'m_GameObject': pointer(owner), 'm_Children': [pointer(child) for child in children],
                    **{name: xy for name in ('m_AnchoredPosition', 'm_SizeDelta', 'm_Pivot', 'm_AnchorMin', 'm_AnchorMax')},
                    'm_LocalPosition': {**xy, 'z': 0}, 'm_LocalScale': dict.fromkeys('xyz', 1),
                    'm_LocalRotation': {**xy, 'z': 0, 'w': 1}}

        def animation(owner, clip, autoplay):
            return {'m_GameObject': pointer(owner), 'm_Animation': pointer(clip), 'm_Animations': [pointer(clip)],
                    'm_PlayAutomatically': autoplay, 'm_Enabled': True}

        def clip(name, wrap, curves=()):
            return {'m_Name': name, 'm_Legacy': True, 'm_WrapMode': wrap, 'm_Events': [], 'm_FloatCurves': curves,
                    'm_PositionCurves': [], 'm_ScaleCurves': [], 'm_RotationCurves': []}

        bob = {'path': '', 'attribute': 'm_AnchoredPosition.y',
               'curve': {'m_Curve': [{'time': 0, 'value': 2, 'inSlope': 0, 'outSlope': 0}]}}
        loop = animation(3, 8, True)
        builder = Builder.__new__(Builder)
        builder.home = SimpleNamespace(folder=ARCHIVE / 'test', asset={'animations': [
            {'id': '7', 'durationSeconds': 7}, {'id': '8', 'durationSeconds': 30}]}, objects={
                '1': ('GameObject', node('root', 4, 6)),
                '3': ('GameObject', node('backdrop', 5, 9)),
                '4': ('RectTransform', transform(1, (5,))),
                '5': ('RectTransform', transform(3)),
                '6': ('Animation', animation(1, 7, False)),
                '7': ('AnimationClip', clip('entrance', 0)),
                '8': ('AnimationClip', clip('loop', 2, [bob])),
                '9': ('Animation', loop),
            })
        builder.textures, builder.materials, builder.shaders = [], [], []

        self.assertEqual(builder.build('entrance')['curves'], [])
        exported = builder.build('entrance', loop_paths=['backdrop'])
        self.assertEqual(exported['duration'], 7)
        self.assertEqual(exported['curves'], [
            {'node': 1, 'property': 'position.1', 'keys': [[0, 2, 0, 0, 0, 1/3, 1/3]], 'duration': 30}])
        loop['m_PlayAutomatically'] = False
        with self.assertRaisesRegex(ValueError, 'No event-free native autoplay loop'):
            builder.build('entrance', loop_paths=['backdrop'])


if __name__ == '__main__':
    unittest.main()

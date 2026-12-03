"""Export the reviewed single-atlas Spine 3.8 SkeletonGraphic UI shape."""
import json
import math
import re
from bisect import bisect_right

from l2d import script_bytes


def export_spine_graphic(builder, scene, data, node, index):
    def local(pointer, kind):
        if pointer['m_FileID'] or str(pointer['m_PathID']) == '0':
            raise ValueError(f'Unsupported external Spine {kind}')
        path = str(pointer['m_PathID'])
        actual, record = scene.objects[path]
        if actual != kind:
            raise ValueError(f'Unsupported Spine reference type {actual}')
        return path, record

    unsupported = ('initialFlipX', 'initialFlipY', 'freeze', 'unscaledTime',
                   'allowMultipleCanvasRenderers', 'enableSeparatorSlots', 'canvasRenderers',
                   'separatorSlotNames', 'separatorParts')
    flags = data['meshGenerator']['settings']
    if (any(data.get(name) for name in unsupported) or not data['m_Enabled']
            or not data['startingLoop'] or data['updateWhenInvisible'] != 3
            or not 0 < data['timeScale'] <= 2 or not flags['pmaVertexColors']
            or flags['tintBlack'] or flags['zSpacing'] or not flags['useClipping']):
        raise ValueError('Unsupported native SkeletonGraphic playback or rendering settings')
    _, skeleton_data = local(data['skeletonDataAsset'], 'MonoBehaviour')
    if (len(skeleton_data['atlasAssets']) != 1
            or not math.isclose(skeleton_data['scale'], .01, abs_tol=1e-8)
            or skeleton_data['skeletonDataModifiers']
            or skeleton_data['blendModeMaterials']['requiresBlendModeMaterials']):
        raise ValueError('Unsupported native SkeletonGraphic atlas or skeleton data')
    _, atlas_data = local(skeleton_data['atlasAssets'][0], 'MonoBehaviour')
    if len(atlas_data['materials']) != 1:
        raise ValueError('Unsupported native SkeletonGraphic material count')
    skeleton_id, skeleton_asset = local(skeleton_data['skeletonJSON'], 'TextAsset')
    atlas_id, atlas_asset = local(atlas_data['atlasFile'], 'TextAsset')
    raw_skeleton = script_bytes(skeleton_asset['m_Script'])
    raw_atlas = script_bytes(atlas_asset['m_Script'])
    skeleton = json.loads(raw_skeleton)
    animation = data['startingAnimation']
    skin = data['initialSkinName']
    if (skeleton['skeleton']['spine'] != '3.8.99' or animation not in skeleton['animations']
            or (skin and skin not in {s['name'] for s in skeleton['skins']})
            or skeleton['animations'][animation].get('events')
            or any(slot.get('blend','normal') != 'normal' for slot in skeleton['slots'])):
        raise ValueError('Unsupported native Spine skeleton, animation, skin or slot blend')

    material_id = builder.material(scene, data['m_Material'])
    material = builder.materials[material_id]
    shader = builder.shaders[material['shader']]
    if shader['name'] != 'Spine/SkeletonGraphic' or [b['val'] for b in shader['blend']] != [1, 10]:
        raise ValueError('Unsupported native SkeletonGraphic shader')
    _, atlas_material = local(atlas_data['materials'][0], 'Material')
    mains = [(name, spec) for name, spec in atlas_material['m_SavedProperties']['m_TexEnvs'] if name == '_MainTex']
    if len(mains) != 1 or not mains[0][1]['m_Texture']['m_PathID']:
        raise ValueError('Unsupported native Spine atlas texture')
    local(mains[0][1]['m_Texture'], 'Texture2D')
    # SkeletonGraphic assigns its atlas texture even when the Graphic material
    # has no main texture saved in the prefab. Retain the lossless atlas.
    texture_id = builder.texture(scene, mains[0][1]['m_Texture'], data=True)
    material['textures']['_MainTex'] = texture_id
    texture = builder.textures[texture_id]
    width, height = texture['width'], texture['height']
    pages = re.findall(r'(?m)^([^\r\n]+\.png)\r?\nsize:\s*(\d+),\s*(\d+)', raw_atlas.decode('utf-8'))
    if len(pages) != 1 or (width, height) != tuple(map(int,pages[0][1:])):
        raise ValueError('Unsupported native Spine atlas layout')
    node['image'] = {
        'texture': texture_id, 'rect': {'x': 0, 'y': 0, 'width': width, 'height': height},
        'offset': {'x': 0, 'y': 0}, 'spriteSize': [width, height], 'border': [0, 0, 0, 0],
        'color': [data['m_Color'][component] for component in 'rgba'], 'material': material_id,
        'type': 0, 'preserveAspect': False, 'fill': 1, 'fillMethod': 4, 'clockwise': True, 'origin': 0,
    }
    # The archived material's CanvasRenderer supplies these defaults. The
    # game's parent mask rectangles still run through the player's UI clipping.
    node.setdefault('uniforms', {}).update(_ClipRect=[-32767, -32767, 32767, 32767], _TextureSampleAdd=[0, 0, 0, 0])
    skeleton_file, atlas_file = f'spine-{index}.skel.json', f'spine-{index}.atlas.txt'
    (builder.output / skeleton_file).write_bytes(raw_skeleton)
    (builder.output / atlas_file).write_bytes(raw_atlas)
    return {
        'node': index, 'skeletonFile': skeleton_file, 'skeletonObject': skeleton_id,
        'atlasFile': atlas_file, 'atlasObject': atlas_id, 'atlasPage': pages[0][0],
        'animation': animation, 'skin': skin, 'scale': skeleton_data['scale'] * 100,
        'timeScale': data['timeScale'], 'loop': True,
    }


def spine_start(nodes, curves, index, duration):
    ancestors = []
    while index is not None:
        ancestors.append(index)
        index = nodes[index]['parent']
    steps = {}
    boundaries = {0, duration}
    for curve in curves:
        if curve['node'] not in ancestors or curve['property'] != 'active':
            continue
        keys = curve['keys']
        if ('duration' in curve or curve['node'] in steps or any(key[2:4] != [None, None] for key in keys)):
            raise ValueError('Unsupported native Spine activation curve')
        times = [key[0] for key in keys]
        if times != sorted(set(times)):
            raise ValueError('Native Spine activation keys are out of order or ambiguous')
        steps[curve['node']] = (times, [bool(key[1]) for key in keys])
        boundaries.update(time for time in times if 0 < time < duration)

    def enabled(node, time):
        if node not in steps:
            return nodes[node]['active']
        times, states = steps[node]
        return states[max(bisect_right(times,time)-1,0)]

    starts = []
    active = False
    for time in sorted(boundaries):
        should_draw = all(enabled(node,time) for node in ancestors)
        if should_draw and not active:
            starts.append(time)
        active = should_draw
    if len(starts) != 1 or starts[0] >= duration:
        raise ValueError('Event Spine Graphic needs one native activation during the entrance')
    return starts[0]

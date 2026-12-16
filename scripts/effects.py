"""The game's effect shaders the site reproduces: how a layer material that does more than texture x 2
x vertex colour x tint draws, as data (layers.json `effect` entries and a plain layer's `exact`).

Read line by line from the GLES3 GLSL of the Torappu shaders in the client's shared shader bundle
([uc]shaders.ab). Every shader below computes, in Unity's UV space (v up):

  colour = main(uv_main) x colour x vertex colour [x ramp(uv_ramp)]      (colour already holds the x2)
  alpha  = clamp(colour.a x dissolve_1 x dissolve_2)                     (an edge colour may mix in)

with the main UV moved by a flow distortion: a noise texture's red channel (minus an anchor), times
an intensity and a weight texture's red/green, added to the main UV after its tiling (Disturb,
Ram/Disturb, VertexDisturb: `space` 'main') or to the mesh UV before it (Disturb Anchor, the old
Disturb: 'raw'). A dissolve is clamp((texture.r - amount + border x k) / border), k = 1 -
roundEven(amount + 0.5). VertexDisturb also moves each vertex by a noise texture's rgb - 0.5 times
its weight and intensity, in the mesh's own units.

`describe(material, animated, custom=...)` returns that description with the material's texture references
(resolved to layers.json indices by layers.py) or raises Unsupported with the reason the layer stays out:
UV rotation, custom vertex streams on a mesh (set by particle streams a mesh does not have), grab passes,
3D lighting, shaders not listed here. Disturb2 (two-channel noise, different colour maths) is the 'noise'
family. A particle (scripts/particles.py) passes the properties its custom vertex streams drive per
particle (`custom`, CUSTOM_INPUTS); a mesh layer passes None.

Time: every `speed` is the shader's own scroll, fract(_Time.y x speed) as the GLSL takes it; every
`scroll` is a UV scroll script's (offset += speed x dt, not wrapped). Both are Unity UV units per
second; the site adds them in Unity space and flips v only when it samples. A speed an Animator drives
is not a speed any more: the layer's frames carry its integral over the layer's own time (an `offset`
parameter, parameters()), which the site wraps as the GLSL wraps t x speed. The game itself multiplies
the moving speed by _Time.y, the seconds since the client started, so a speed that changes makes the
texture jump there; the integral is the motion the curve describes.
"""
from __future__ import annotations

PARTICLE = 'particle'
NOISE = 'noise'

L2D = 'Torappu/Particles-L2D/'
DISTURB = {L2D + 'Disturb/Disturb(CustomData)', 'Torappu/Particles/Disturb/Disturb(CustomData)'}
RAM = {L2D + 'Ram/Disturb(CustomData)', 'Torappu/Particles/Ram/Disturb(CustomData)'}
VERTEX = {L2D + 'Ram/VertexDisturb(CustomData)'}
ANCHOR = {L2D + 'Disturb/Disturb Anchor (AlphaBlend)', L2D + 'Disturb/Disturb Anchor (Add)'}
OLD_DISTURB = {L2D + 'Disturb/Disturb (AlphaBlend)', L2D + 'Disturb/Disturb (Add)'}
DISSOLVE = {L2D + 'Dissolve/Dissolve Add', L2D + 'Dissolve/Dissolve AB'}
DISSOLVE_TWEEN = {L2D + 'Dissolve/Dissolve Add UVTween', L2D + 'Dissolve/Dissolve AB UVTween'}
DISSOLVE_DOUBLE = {L2D + 'Dissolve/Dissolve Add Double', L2D + 'Dissolve/Dissolve AB Double'}
# The AB edge shader adds 0.001 to both sides of the edge ratio and keeps the edge at least 0.001.
DISSOLVE_EDGE = {L2D + 'Dissolve/Dissolve Add Double edge': False, L2D + 'Dissolve/Dissolve AB Double edge': True,
                 'Hidden/Particles-L2D/Dissolve/Dissolve AB Double edge': True}
DISSOLVE_CD = {L2D + 'Dissolve/Dissolve(CustomData)'}
# Ram/Add and Ram/AlphaBlend: texture x 2 x vertex colour x _TintColor x the ramp (all four channels, each map at its
# own tiling of the mesh UV), alpha clamped. One program each; Ram/AlphaBlend's other variants need a keyword.
RAM_PLAIN = {L2D + 'Ram/Add', L2D + 'Ram/AlphaBlend', 'Torappu/Particles/Ram/Add', 'Torappu/Particles/Ram/AlphaBlend'}
# The VertexColor Major dissolves: the vertex alpha is the dissolve's amount, not an opacity (below, describe).
DISSOLVE_VERTEX = {L2D + 'Dissolve/Dissolve Add (VertexColor Major)', L2D + 'Dissolve/Dissolve AB (VertexColor Major)',
                   'Torappu/Particles/Dissolve/Dissolve Add (VertexColor Major)', 'Torappu/Particles/Dissolve/Dissolve AB (VertexColor Major)'}
DISTURB2 = {L2D + 'Disturb/Disturb2 (AlphaBlend)': 'default', L2D + 'Disturb/Disturb2 (Add)': 'add'}
SHADERS = (DISTURB | RAM | VERTEX | ANCHOR | OLD_DISTURB | DISSOLVE | DISSOLVE_TWEEN | DISSOLVE_DOUBLE | set(DISSOLVE_EDGE) | DISSOLVE_CD | set(DISTURB2)
           | RAM_PLAIN | DISSOLVE_VERTEX)
# The shaders with a _HGCUSTOMVERTEXSTREAM_ON variant, and what each of the 8 custom vertex inputs a particle
# feeds them (TEXCOORD0.zw, TEXCOORD1.xyzw, TEXCOORD2.xy, in that order) adds to, read from their GLES3 GLSL:
# the main UV (0, 1), the dissolve UV (2, 3), the dissolve amount (4) and the distortion intensities (5), or in
# Dissolve(CustomData) _DissolveIntensity (4) and _BorderWidth (5), and the noise UV (6, 7). A property an input
# drives makes its stage exist, as an animated one does.
CUSTOM_INPUTS = {
    **{name: (('_MainTex_ST',), ('_MainTex_ST',), ('_DissolveTex_ST',), ('_DissolveTex_ST',), ('_Amount',), ('_IntensityU', '_IntensityV'),
              ('_DisturbTex_ST',), ('_DisturbTex_ST',)) for name in DISTURB | RAM | VERTEX},
    **{name: (('_MainTex_ST',), ('_MainTex_ST',), ('_DissolveTex_ST',), ('_DissolveTex_ST',), ('_DissolveIntensity',), ('_BorderWidth',), (), ())
       for name in DISSOLVE_CD},
}


class Unsupported(Exception):
    """The material's shader does something the site does not reproduce; the message is why."""


def round_even(x: float) -> float:
    return float(round(x))  # Python rounds half to even, as GLSL's roundEven


def dissolve_k(amount: float) -> float:
    return 1.0 - round_even(amount + 0.5)


# What a texture property samples when the material binds no texture: Unity's built-in defaults, by the name the
# shader declares (layers.Shader.textures), as the red channel a dissolve reads.
UNBOUND = {'white': 1.0, 'black': 0.0, 'gray': 0.5, 'grey': 0.5}


def unbound_value(m, name: str) -> float:
    """The red channel `name` samples on `m` when nothing is bound: its shader's declared default. Most of the
    game's dissolves default to white; Dissolve(CustomData)'s _DissolveTex defaults to black."""
    default = m.shader.textures.get(name) if m.shader else None
    if default not in UNBOUND:
        raise Unsupported(f'{name} unbound, its default {default!r} unknown')
    return UNBOUND[default]


def dissolve_constant(amount: float, border: float, value: float) -> float:
    """What a dissolve multiplies alpha by when its texture reads `value` everywhere (unbound_value)."""
    border = border or 1e-6
    return max(0.0, min(1.0, (value - amount + border * dissolve_k(amount)) / border))


def _st(m, name: str) -> list:
    env = m.textures.get(name) or {}
    return [*(env.get('scale') or [1.0, 1.0]), *(env.get('offset') or [0.0, 0.0])]


def _map(m, name: str, speed=(0.0, 0.0), speed_names=None, **extra) -> dict:
    """A texture map; `speed_names`: where its speed comes from, [(property, component or None, scale)] for
    u and v, or None when it has no speed property (its offset parameter, parameters())."""
    return {'name': name, 'tex': m.texture(name), 'st': _st(m, name), 'speed': [float(speed[0]), float(speed[1])], 'speed_names': speed_names, **extra}


def _speeds(u: str, v: str) -> list:
    return [(u, None, 1.0), (v, None, 1.0)]


def _tween(first: int) -> list:
    """Two components of _UVTween (a vector: xy the main texture's speed, zw the second map's)."""
    return [('_UVTween', first, 1.0), ('_UVTween', first + 1, 1.0)]


def _colour(m, name: str, default: float = 0.5) -> list:
    return list(m.colors.get(name) or [m.shader.defaults.get(name, default) if m.shader else default] * 4)


def _dissolve(m, texture: str, amount: str, border: str, *, speed=(0.0, 0.0), speed_names=None, fract=False, amount_default=0.5, border_default=0.1,
              animated=frozenset(), custom=frozenset()):
    """(map or None, constant alpha factor): a dissolve with a texture is a map; without one (the shader's
    default, unbound_value) or with nothing to dissolve it is a constant. One whose amount or border an Animator
    drives (or a particle's custom data, `custom`) is always a map (its frames, or the particle, carry the
    values); a particle's without a texture samples one texel of the default (`tex`: {'solid': value})."""
    a = m.float(amount, amount_default)
    b = m.float(border, border_default)
    moving = bool({amount, border, f'{texture}_ST'} & (animated | custom))
    if moving and not m.texture(texture) and {amount, border} & animated:
        raise Unsupported(f'animated dissolve without its texture ({amount})')
    if not moving:
        if a <= 0:
            return None, 1.0
        if not m.texture(texture):
            return None, dissolve_constant(a, b, unbound_value(m, texture))
    if b <= 0:
        raise Unsupported(f'dissolve border {b:g}')
    if a >= 1 and not moving:
        return None, 0.0  # fully dissolved (k = -1 from amount 1 on): nothing shows
    if not m.texture(texture):
        if {amount, border} & custom:
            return {**_map(m, texture, speed, speed_names, fract=fract, amount=a, border=b, amount_name=amount, border_name=border),
                    'tex': {'solid': unbound_value(m, texture)}}, 1.0
        return None, dissolve_constant(a, b, unbound_value(m, texture))  # only its tiling moves: still a constant
    return _map(m, texture, speed, speed_names, fract=fract, amount=a, border=b, amount_name=amount, border_name=border), 1.0


def _keywords(m) -> set:
    return set((m.keywords or '').split())


def describe(m, animated=frozenset(), *, custom) -> dict:
    """The effect a material draws with: {'family', 'color_property', 'rgb_scale', 'alpha_scale',
    'opacity', 'main': {'speed', 'fract'}, 'distort', 'dissolve', 'edge', 'ramp', 'vertex'} (family
    'particle'), or Disturb2's {'family': 'noise', ...}. Texture members are the material's own
    references ({'id', 'w', 'h'} or {'external': CAB, 'id'}), resolved by layers.py. Raises
    Unsupported for anything this does not reproduce. `animated`: the material properties an Animator
    drives on this renderer; a stage they drive exists even where the material's own values switch it
    off (parameters() names where their values go). `custom` (required): None for a mesh layer, which
    has no particle data, so _HGCUSTOMVERTEXSTREAM_ON is refused; for a particle, the properties its
    custom vertex inputs drive (CUSTOM_INPUTS), which make their stages exist as animated ones do (an
    empty set for a material without the keyword)."""
    if m.shader is None:
        raise Unsupported(f'shader not found ({m.shader_ref})')
    name = m.shader.name
    keywords = _keywords(m)
    if '_HG_UV_ROTATION' in keywords:
        raise Unsupported('UV rotation (_HG_UV_ROTATION)')
    if '_HGCUSTOMVERTEXSTREAM_ON' in keywords and (custom is None or name not in CUSTOM_INPUTS):
        raise Unsupported('custom vertex stream (_HGCUSTOMVERTEXSTREAM_ON)')
    if custom and '_HGCUSTOMVERTEXSTREAM_ON' not in keywords:
        raise ValueError('custom inputs for a material without _HGCUSTOMVERTEXSTREAM_ON (its shader reads none)')
    custom = frozenset(custom or ())
    driven = frozenset(animated) | custom
    if 'HG_SPRITE_SHEET' in keywords:
        raise Unsupported('sprite sheet (HG_SPRITE_SHEET)')
    if name not in SHADERS:
        raise Unsupported(f'shader {name}')
    if name in DISTURB2:
        return _noise(m, DISTURB2[name], keywords)
    out = {'family': PARTICLE, 'color_property': '_MainColor', 'rgb_scale': 1.0, 'alpha_scale': 1.0, 'opacity': 1.0,
           'main': {'speed': [0.0, 0.0], 'fract': False, 'speed_names': None}, 'distort': None, 'dissolve': [], 'edge': None, 'ramp': None, 'vertex': None}

    if name in DISTURB or name in RAM or name in VERTEX:
        out['opacity'] = m.float('_Opacity', 1.0)
        out['main']['speed'] = [m.float('_MainUSpeed'), m.float('_MainVSpeed')]
        out['main']['speed_names'] = _speeds('_MainUSpeed', '_MainVSpeed')
        dissolve, constant = _dissolve(m, '_DissolveTex', '_Amount', '_BorderWidth', speed=(m.float('_DissolveUSpeed'), m.float('_DissolveVSpeed')),
                                       speed_names=_speeds('_DissolveUSpeed', '_DissolveVSpeed'), animated=frozenset(animated), custom=custom)
        out['alpha_scale'] *= constant
        if dissolve:
            out['dissolve'].append(dissolve)
        iu, iv = m.float('_IntensityU'), m.float('_IntensityV')
        influence_name = None if name in VERTEX else '_DisturbScale' if name in DISTURB else '_DisturbInfluenceMainUV'
        influence = 1.0 if influence_name is None else m.float(influence_name, 1.0)
        dissolve_influence = m.float('_DisturbInfluenceDissolveUV')
        moving = bool({'_IntensityU', '_IntensityV', '_DisturbTex_ST'} & driven)
        influenced = bool({influence_name, '_DisturbInfluenceDissolveUV'} & driven)
        if m.texture('_DisturbTex') and (iu or iv or moving) and (influence or (dissolve and dissolve_influence) or influenced):
            weight = _map(m, '_WeightTex') if name in DISTURB and m.texture('_WeightTex') else None
            out['distort'] = {'space': 'main', 'main': influence, 'dissolve': dissolve_influence if dissolve else 0.0,
                              'main_name': influence_name, 'dissolve_name': '_DisturbInfluenceDissolveUV' if dissolve else None,
                              'maps': [_map(m, '_DisturbTex', (m.float('_DisturbUSpeed'), m.float('_DisturbVSpeed')), _speeds('_DisturbUSpeed', '_DisturbVSpeed'),
                                            anchor=[0.0, 0.0], intensity=[iu, iv], intensity_names=['_IntensityU', '_IntensityV'])],
                              'weight': weight}
        if name in RAM or name in VERTEX:
            if m.texture('_RamTex'):
                out['ramp'] = _map(m, '_RamTex')
        if name in VERTEX:
            intensity = list((m.colors.get('_VertexDisturbIntensity') or [0.0, 0.0, 0.0, 0.0])[:3])
            if m.texture('_VertexDisturbTex') and (any(intensity) or {'_VertexDisturbIntensity', '_VertexDisturbTex_ST'} & driven):
                out['vertex'] = _map(m, '_VertexDisturbTex', (m.float('_VertexDisturbUSpeed'), m.float('_VertexDisturbVSpeed')),
                                     _speeds('_VertexDisturbUSpeed', '_VertexDisturbVSpeed'), intensity=intensity,
                                     weight=_map(m, '_VertexDisturbWeightTex') if m.texture('_VertexDisturbWeightTex') else None)
        return out

    if name in ANCHOR:
        main_color = _colour(m, '_MainColor')
        gain = m.float('_MainColorACtrl', 1.0) * (main_color[3] - 1) + 1
        out['rgb_scale'] = out['alpha_scale'] = gain
        tween = m.colors.get('_UVTween') or [0.0, 0.0, 0.0, 0.0]
        out['main']['speed'] = [tween[0], tween[1]]
        out['main']['speed_names'] = _tween(0)
        weighted = '_WEIGHT_ON' in keywords and m.texture('_WeightTex')
        maps, constant = [], [0.0, 0.0]
        sources = [('_DisturTex', '_IntensityU', '_IntensityV', '_AnchorU', '_AnchorV', None, (tween[2], tween[3]), _tween(2)),
                   ('_DisturTex_02', '_IntensityU_02', '_IntensityV_02', '_AnchorU_02', '_AnchorV_02', '_ToggleUseDisturb2', (0.0, 0.0), None)]
        for texture, iu_, iv_, au_, av_, toggle, speed, speed_names in sources:
            if toggle and not m.float(toggle) > 0:
                continue
            iu, iv, au, av = m.float(iu_), m.float(iv_), m.float(au_, 0.5), m.float(av_, 0.5)
            moving = bool({iu_, iv_, au_, av_, f'{texture}_ST'} & driven)
            if not (iu or iv or moving):
                continue
            if m.texture(texture):
                maps.append(_map(m, texture, speed, speed_names, anchor=[au, av], intensity=[iu, iv], intensity_names=[iu_, iv_]))
            elif weighted or moving:
                # An unbound noise reads 0: a constant offset, scaled by the weight texture per texel.
                maps.append({'name': texture, 'tex': None, 'st': [1.0, 1.0, 0.0, 0.0], 'speed': [0.0, 0.0], 'speed_names': None, 'anchor': [au, av],
                             'intensity': [iu, iv], 'intensity_names': [iu_, iv_]})
            else:
                constant[0] -= au * iu
                constant[1] -= av * iv
        if m.float('_ToggleUseDissolve'):
            dissolve, factor = _dissolve(m, '_DissolveTex', '_Amount', '_BorderWidth', animated=frozenset(animated), custom=custom)
            out['alpha_scale'] *= factor
            if dissolve:
                out['dissolve'].append(dissolve)
        if maps or any(constant):
            out['distort'] = {'space': 'raw', 'main': 1.0, 'dissolve': 1.0 if out['dissolve'] else 0.0, 'maps': maps,
                              'weight': _map(m, '_WeightTex') if weighted else None, 'constant': constant}
        return out

    if name in OLD_DISTURB:
        main_color = _colour(m, '_MainColor')
        # texture x colour x vertex colour x colour alpha x 2.
        out['rgb_scale'] = out['alpha_scale'] = main_color[3]
        iu, iv = m.float('_IntensityU'), m.float('_IntensityV')
        if m.texture('_DisturTex') and (iu or iv or {'_IntensityU', '_IntensityV', '_DisturTex_ST'} & driven):
            out['distort'] = {'space': 'raw', 'main': 1.0, 'dissolve': 0.0, 'weight': None, 'constant': [0.0, 0.0],
                              'maps': [_map(m, '_DisturTex', anchor=[0.0, 0.0], intensity=[iu, iv], intensity_names=['_IntensityU', '_IntensityV'])]}
        return out

    out['color_property'] = '_TintColor'
    if name in RAM_PLAIN or name in DISSOLVE_VERTEX:
        # Their materials carry no keyword in any bundle; a variant one would select is not described here.
        if keywords:
            raise Unsupported(f'{name.rsplit("/", 1)[-1]} with keywords ({" ".join(sorted(keywords))})')
    if name in RAM_PLAIN:
        if m.texture('_RamTex'):  # unbound: the shader's default, white
            out['ramp'] = _map(m, '_RamTex')
        return out
    if name in DISSOLVE_VERTEX:
        # GLES3: alpha = texture.a x clamp((dissolve.r - (1 - vertex.a) + vertex.a x border) / border) x _TintColor.a,
        # rgb = texture.rgb x 2 x vertex.rgb. The vertex alpha is the amount (and the k of the other dissolves,
        # continuous here); neither it nor _TintColor's rgb multiplies the colour, and the alpha has no x2.
        if '_TintColor' in animated:
            raise Unsupported('animated _TintColor on a vertex-colour dissolve')
        border = m.float('_BorderWidth', 0.1)
        if border <= 0:
            raise Unsupported(f'dissolve border {border:g}')
        if not m.texture('_DissolveTex'):
            raise Unsupported('vertex-colour dissolve without its texture')
        out['dissolve'].append(_map(m, '_DissolveTex', fract=False, amount=0.0, border=border, amount_name=None, border_name='_BorderWidth', by='vertexAlpha'))
        out['color'] = [1.0, 1.0, 1.0, _colour(m, '_TintColor')[3]]
        out['alpha_scale'] = 0.5
        return out
    if name in DISSOLVE or name in DISSOLVE_TWEEN:
        tween = m.colors.get('_UVTween') or [0.0, 0.0, 0.0, 0.0] if name in DISSOLVE_TWEEN else [0.0, 0.0, 0.0, 0.0]
        fract = name in DISSOLVE_TWEEN
        out['main'] = {'speed': [tween[0], tween[1]], 'fract': fract, 'speed_names': _tween(0) if fract else None}
        dissolve, factor = _dissolve(m, '_DissolveTex', '_Amount', '_BorderWidth', speed=(tween[2], tween[3]), speed_names=_tween(2) if fract else None,
                                     fract=fract, animated=frozenset(animated), custom=custom)
        out['alpha_scale'] *= factor
        if dissolve:
            out['dissolve'].append(dissolve)
        return out
    if name in DISSOLVE_DOUBLE or name in DISSOLVE_EDGE:
        for suffix in ('_01', '_02'):
            dissolve, factor = _dissolve(m, '_DissolveTex' + suffix, '_Amount' + suffix, '_BorderWidth' + suffix, animated=frozenset(animated), custom=custom)
            out['alpha_scale'] *= factor
            if dissolve:
                out['dissolve'].append(dissolve)
        if name in DISSOLVE_EDGE:
            edge = _colour(m, '_Edgecolor', 1.0)
            if not DISSOLVE_EDGE[name] and edge[3] <= 0:
                raise Unsupported('dissolve edge with alpha 0')
            out['edge'] = {'color': edge, 'pow': m.float('_pow', 1.0), 'epsilon': DISSOLVE_EDGE[name]}
        return out
    if name in DISSOLVE_CD:
        out['color_property'] = '_MainColor'
        out['opacity'] = m.float('_Opacity', 1.0)
        out['main']['speed'] = [m.float('_MainUSpeed'), m.float('_MainVSpeed')]
        out['main']['speed_names'] = _speeds('_MainUSpeed', '_MainVSpeed')
        use = m.float('_UseDissolveTex')
        if use not in (0.0, 1.0):
            raise Unsupported(f'dissolve blended {use:g}')
        if use:
            dissolve, factor = _dissolve(m, '_DissolveTex', '_DissolveIntensity', '_BorderWidth', speed=(m.float('_DissolveUSpeed'), m.float('_DissolveVSpeed')),
                                         speed_names=_speeds('_DissolveUSpeed', '_DissolveVSpeed'), animated=frozenset(animated), custom=custom)
            out['alpha_scale'] *= factor
            if dissolve:
                out['dissolve'].append(dissolve)
        return out
    raise Unsupported(f'shader {name}')


def _noise(m, mode: str, keywords: set) -> dict:
    """Disturb2: two noise channels (red at noise 1's scale and speed, green at noise 2's) move the main
    UV by 0.1 x their intensities; colour is the texture x _MainColor (no x2) with vertex alpha, or in
    glow mode texture.r x _MainColor + texture.g x _GlowColor. Its noise scrolls with _Time.x
    (seconds / 20)."""
    glow = '_DISTURBMODE_GLOW' in keywords
    if glow:
        mode = 'glow'  # the same in both passes
    n1 = list(m.colors.get('_Noise1Param') or [1.0, 1.0, 1.0, 1.0])
    n2 = list(m.colors.get('_Noise2Param') or [1.0, 1.0, 1.0, 1.0])
    # layers.json colours are the material's x 2 (scripts/layers.py doubles them); Disturb2 has no x2.
    return {'family': NOISE, 'mode': mode, 'color_property': '_MainColor', 'rgb_scale': 0.5, 'alpha_scale': 0.5,
            'noise': _map(m, '_DisturTex') if m.texture('_DisturTex') else None,
            'noise1': n1, 'noise2': n2, 'glow': _colour(m, '_GlowColor') if glow else None}


def parameters(effect: dict) -> dict:
    """Where an animated material property's values go: {layers.json path: (kind, properties)}.
    kind 'float' (one value per property name), 'vector' (a property's x, y, z, w; width given by the
    path), 'color', or 'offset': a map's UV offset, the integral over the layer's own time of the speed
    its properties give ([(property, component or None, scale)] for u and v), which replaces t x speed.
    Paths: main.offset, dissolve.<i>.amount|border|st|offset, distort.main|dissolve,
    distort.maps.<i>.st|intensity|offset, distort.weight.st, ramp.st, vertex.st|intensity|offset,
    vertex.weight.st, edge.color; Disturb2's noise1, noise2, glow and noise.offset. An offset's frames carry
    [u, v, speed u, speed v]: the integral, and the speed that carries it on past the timeline's end."""
    out = {}
    if effect['family'] == NOISE:
        out['noise1'] = ('vector', ['_Noise1Param'])
        out['noise2'] = ('vector', ['_Noise2Param'])
        if effect.get('glow') is not None:
            out['glow'] = ('color', ['_GlowColor'])
        # Disturb2 scrolls each noise channel by _Time.x (seconds / 20) x its param's y.
        out['noise.offset'] = ('offset', [('_Noise1Param', 1, 0.05), ('_Noise2Param', 1, 0.05)])
        return out
    if (effect.get('main') or {}).get('speed_names'):
        out['main.offset'] = ('offset', effect['main']['speed_names'])
    for i, d in enumerate(effect.get('dissolve') or []):
        if d.get('amount_name'):  # a vertex-colour dissolve has no amount property: its vertex alpha is the amount
            out[f'dissolve.{i}.amount'] = ('float', [d['amount_name']])
        out[f'dissolve.{i}.border'] = ('float', [d['border_name']])
        out[f'dissolve.{i}.st'] = ('vector', [d['name'] + '_ST'])
        if d.get('speed_names'):
            out[f'dissolve.{i}.offset'] = ('offset', d['speed_names'])
    distort = effect.get('distort')
    if distort:
        if distort.get('main_name'):
            out['distort.main'] = ('float', [distort['main_name']])
        if distort.get('dissolve_name'):
            out['distort.dissolve'] = ('float', [distort['dissolve_name']])
        for i, d in enumerate(distort['maps']):
            if d.get('tex'):
                out[f'distort.maps.{i}.st'] = ('vector', [d['name'] + '_ST'])
                if d.get('speed_names'):
                    out[f'distort.maps.{i}.offset'] = ('offset', d['speed_names'])
            out[f'distort.maps.{i}.intensity'] = ('float', list(d['intensity_names']))
        if distort.get('weight'):
            out['distort.weight.st'] = ('vector', [distort['weight']['name'] + '_ST'])
    if effect.get('ramp'):
        out['ramp.st'] = ('vector', [effect['ramp']['name'] + '_ST'])
    vertex = effect.get('vertex')
    if vertex:
        out['vertex.st'] = ('vector', [vertex['name'] + '_ST'])
        out['vertex.intensity'] = ('vector', ['_VertexDisturbIntensity'])
        if vertex.get('speed_names'):
            out['vertex.offset'] = ('offset', vertex['speed_names'])
        if vertex.get('weight'):
            out['vertex.weight.st'] = ('vector', [vertex['weight']['name'] + '_ST'])
    if effect.get('edge'):
        out['edge.color'] = ('color', ['_Edgecolor'])
    return out


def property_names(kind: str, props: list) -> list[str]:
    """The material property names a parameter (parameters()) reads."""
    return [p[0] for p in props] if kind == 'offset' else list(props)


# Speeds (and the like) of stages an effect may leave out; when its description has no such stage the
# property changes nothing it draws.
STAGE_PROPERTIES = {'_DisturbUSpeed', '_DisturbVSpeed', '_DissolveUSpeed', '_DissolveVSpeed', '_VertexDisturbUSpeed', '_VertexDisturbVSpeed',
                    '_DisturbScale', '_DisturbInfluenceMainUV', '_DisturbInfluenceDissolveUV'}
# Properties a family's GLSL never reads although its shader declares them (Disturb2 samples its noise
# at the main UV scaled by its params, never with _DisturTex_ST).
UNREAD = {NOISE: {'_DisturTex_ST'}}
# Components of a vector the GLSL never reads (VertexDisturb moves vertices by _VertexDisturbIntensity.xyz).
UNREAD_COMPONENTS = {'_VertexDisturbIntensity': {3}}


def inert(effect: dict | None, prop: str, component: int | None = None) -> bool:
    """Whether an animated property (or one component of it) changes nothing this effect draws: a stage's
    speed or influence where the description has no such stage, or what the family's GLSL does not read."""
    if effect is None:
        return False
    if prop in UNREAD.get(effect['family'], ()) or component in UNREAD_COMPONENTS.get(prop, ()):
        return True
    if prop in STAGE_PROPERTIES:
        return not any(prop in property_names(kind, props) for kind, props in parameters(effect).values())
    return False


# How many numbers each animated path adds to a frame (by its last part).
WIDTHS = {'amount': 1, 'border': 1, 'st': 4, 'intensity': 2, 'color': 4, 'offset': 4, 'main': 1, 'dissolve': 1, 'noise1': 4, 'noise2': 4, 'glow': 4}


def width(path: str) -> int:
    return 3 if path == 'vertex.intensity' else WIDTHS[path.rsplit('.', 1)[-1]]


def textures_of(effect: dict) -> list[dict]:
    """Every texture-bearing member of a description (maps with a 'tex'), for resolving and checks."""
    out = []
    if effect['family'] == NOISE:
        return [effect['noise']] if effect.get('noise') else []
    distort = effect.get('distort')
    if distort:
        out += [m for m in distort['maps'] if m.get('tex')]
        if distort.get('weight'):
            out.append(distort['weight'])
    out += effect.get('dissolve') or []
    if effect.get('ramp'):
        out.append(effect['ramp'])
    vertex = effect.get('vertex')
    if vertex:
        out.append(vertex)
        if vertex.get('weight'):
            out.append(vertex['weight'])
    return out

# Original event entrance sources

Reviewed browser packs live separately under [`players/`](players/manifest.json).
Their `scene.json` contains a focused UI-art scene, native GLES3 programs adapted
only for WebGL uniform-location compatibility, and original curves/sound cue data.
`menu.webp` is the final rendered artwork used for the site's matching hero. They
omit game-only interaction/text controls and particle-system emitters; they are not
a Unity game runtime. The first reviewed packs cover the Global original and rerun
of The Masses' Travels. Other recovered events remain source-only until converted
and visually checked. The player manifest hashes every file and records the renderer
source hash, poster frame, source archive and known omissions.

Focused packs keep shader data/masks lossless; display-only RGB uses WebP quality 92
with lossless alpha. Original lossless textures remain in the source archive above.
Entrance SFX use 192 kbit/s MP3 with gapless metadata (FFmpeg's libmp3lame encoder),
retaining the decoded source's SHA-256 and native cue time. Building these focused
packs therefore also requires FFmpeg. Original decoded WAVs remain archived.

`scripts/build_event_player.py` builds a focused pack from a reviewed legacy UI
clip, and recovers its exact version-matched common UI sprite/sound bundles as needed.
It never executes the recovered game callbacks. After checking its rendered frames
and final menu artwork, explicitly seal its files with
`scripts/event_player_manifest.py seal --renderer <app>/lib/events/gameUiPlayer.ts
--reviewed en/<activity>/<source-hash>`. `validate:events` also verifies these packs.

For a reviewed `SkeletonGraphic`, use one `--spine-path` per selected prefab
path. This exports the original Spine 3.8.99 JSON and one exact atlas/text page
with the native material, the source timeline's initial activation and the
prefab's existing hierarchy. Validation compares the exported text assets
against their exact serialized objects. The browser uses its existing Spine
runtime and the event renderer's masks, alpha and draw order. Other Spine
formats, slot blends and renderer settings are outside this explicit export.

This archive preserves the game's event UI animations for future Arkpedia event-page
entrances. These are **source recoveries, not browser-playable transitions**. The
game's scene layout, shader behaviour, animation bindings and script-driven changes
still need to be reproduced and checked against the game before enabling an entry.
Do not substitute a candidate clip's name for that verification.

`manifest.json` lists recovered event packs. `activity-catalogue.json` supplies
Global/CN event titles, activity types, dates and rerun flags from pinned game data.
Keep regional variants separate: CN text/art is not a verified Global replacement.
Original runs and reruns also remain separate, even when they share entrance art.

## Pack layout

`events/<en|cn>/<activityId>/<bundle-md5-prefix>/` contains:

- `asset.json`: source URLs, exact client resource version, original bundle MD5,
  archive/bundle SHA-256, animation inventory, external CAB dependencies, decoder
  errors and hashes for every delivered file. `browserPlayable` stays `false`.
- `bundle.dat`: the unchanged ZIP fetched from the game's CDN. Its single Unity
  bundle is verified against the manifest's byte sizes and MD5. It retains the
  original data even where a decoder cannot interpret an object.
- `animations.json.gz`: gzip-compressed original AnimationClip type trees, including
  curve keyframes, tangents, bindings and events. Decompress before parsing JSON.
  **Never execute recovered game event callbacks.**
- `scene.json.gz`: the complete readable object type trees from that event bundle,
  including prefab containers, transforms, sprites, materials, particles, animation
  components and external-file tables. Decompress with gzip before parsing JSON.
- `textures/*.webp`: lossless decoded texture channels, with their original names,
  object IDs and dimensions in `asset.json`. Texture payloads in the scene point to
  these files; the untouched archive retains the compressed originals.
- `audio/*`, when present: decoded AudioClip samples, with names in their scene
  objects' `$decodedAudio` fields. The original compressed audio stays in the archive.

Unity references use a per-serialized-file `m_FileID` and signed int64 `m_PathID`.
Path IDs are **strings** to prevent JavaScript's number rounding. The scene's
`externals[file][m_FileID - 1]` identifies an external file; zero means the same file.
Binary type-tree fields use `{"$bytesBase64":"..."}`; infinite/NaN values use
`{"$float":"inf"}`, `"-inf"` or `"nan"` (infinite curve slopes can mean steps).
Do not change those tagged values to zero or linearly interpolate stepped curves.

Textures retain the decoded channels. Some Android UI assets use a separate alpha
texture; some material shaders use vertex colour channels as wipe parameters.
Do not assume every texture is straight-alpha standalone artwork or multiply all
UI vertex colours as ordinary tints. Preserve sprite UVs, atlas offsets, masks and
material properties when implementing a renderer.

`shared-manifest.json` lists version-matched UI shader, shader, event sound-effect and common activity
packs recovered under `shared/<bundle-md5>/`. Match these to event external-file
tables by CAB name, not by filename or the newest client version. The shared archive
does not imply all dependencies have been resolved: external script assemblies,
fonts, other atlas bundles and game code can still be absent. Decode errors and
unresolved references must remain visible during integration.

`dependencies.json` links external CAB names to shared packs only when their bundle
MD5 also appears in that event's original manifest, and leaves missing dependencies
explicit. A newer shader bundle with the same CAB name is not a substitute.
`audio-catalogue.json` indexes decoded sound
effects by their original AudioClip names. `animation-cues.json` collects authored
event times and callback data, including entrance sound cues. Associations between
those callback names and particular sounds still need verification; the archive
does not invent mappings or executable callbacks.

## Coverage and recovery

`coverage.json` records each scanned activity bundle as `recovered`,
`no-candidate-clip`, `inspection-failed` or `unavailable`. A candidate is a non-loop
AnimationClip whose name suggests an entrance/open/transition. Some candidates are
auxiliary UI entrances (shops, missions or sign-in pages), so the inventory is not a
count of verified event transitions. No matching name does not prove the original
game lacked an entrance; it may be script-driven or live in another bundle.

`recovery-sources.json` freezes reviewed manifest URLs from official CDN lists and
commit-pinned datamine snapshots, back to November 2023. It is not an exhaustive
history of every game release. Older game versions and gaps in those archives may
contain further recoveries. Upstream TEST manifests are not treated as releases.

From this repository, after installing `requirements.txt`:

```sh
python scripts/event_transitions.py recover --workers 3
python scripts/event_transitions.py shared --workers 3
python scripts/event_transitions.py validate
```

`recover --only act42side` limits a run without removing earlier packs or coverage.
The ignored `.cache/event-transitions/` holds fetched manifests/bundles and logs.
Existing immutable folders are preserved. Add reviewed archived manifest URLs to
`recovery-sources.json` to expand the search. Recovery remains manual.
`npm run validate:events` validates archive hashes, original bundle MD5/SHA-256,
exported files, clip IDs and decoded texture dimensions.

### Review queue

The **Event intro discovery** workflow checks the current official Android Global
and CN manifests daily at 05:47 UTC. It also checks the pinned historical manifests and
reuses their normalized metadata when the pinned list is unchanged. Current
bundle versions remain in the queue after they leave the live manifest. The
workflow inspects at most 12 previously unchecked or retryable bundles per run.
It verifies the exact physical bundle and checks original AnimationClip names.
New work goes ahead of retries. Hashed physical filenames retain their checksum
and download name while the event retains its logical activity ID.

Read the workflow's summary and download the **event-intro-review-queue**
artifact for complete evidence. Artifacts expire after 30 days. Actions can
evict the cache, so download reports you want to keep and add inspected,
reviewed manifest sources to `recovery-sources.json` when they need durable
historical coverage. A row is a regional activity and bundle checksum, so
versions and regional variants of one event may have several rows. Use these
statuses when planning review:

- **Reviewed** is a sealed browser pack. An optional app catalogue comparison
  marks exact configured player folders **enabled**. The workflow itself only
  reads this archive and therefore cannot establish app enablement.
- **Recovered needs review** means original source is already archived. Check
  that the suggested clip is the actual event entrance, resolve its dependencies,
  then convert and verify playback before sealing it.
- **Candidate needs recovery** means the verified bundle contains a named
  candidate, including possible auxiliary UI animations. Use its recorded
  manifest, physical bundle and checksum for manual recovery.
- **Needs inspection**, **unknown**, **no named candidate** and source/decoder
  errors describe evidence gaps. An old event may predate the pinned manifests
  or use a scene in another bundle. These states do not establish that the game
  lacked an entrance.
- **Unsupported** entries retain the specific reviewed exception. Deferred
  cases keep the review-plan note.

Run the same discovery from a checkout with the archive indexes:

```sh
python scripts/event_intro_candidates.py --include-pinned --inspect-limit 12
python scripts/event_intro_candidates.py --inspect-limit 1 --only act56side \
  --app-catalogue /path/to/arkpedia/config/event-entrances.json
```

Discovery writes only reports and ignored cache files. The daily workflow does
not recover or seal a browser pack, edit app support, open a pull request, push
or publish. An editor must review the original animation and the converted
result before changing what readers see.

## Planned site behaviour

The requested reader flow is: any event link → quick fade to black → original
entrance at full-screen size → final menu artwork shrinks into the event page's
banner bounds → crossfade to the page's existing event artwork. Full-screen playback
is an explicitly approved exception to the site's usual content frame. Preserve
ordinary link and browser history behaviour, skip unavailable/unverified assets,
and respect reduced-motion preferences. Use the original accompanying sound effects
at their authored cue times, then start the event music on cue. Both must honour
the reader's background-play setting; the entrance must not bypass a disabled audio
preference. Reinterpret only explicitly supported animation events, never execute
arbitrary callbacks recovered from the game. The site integration is separate from
this source archive.

## Reviewed browser players

`players/manifest.json` now seals 62 browser packs, including 19 Global menus
and 43 CN menus. The reviewed set includes Thunder in the Azure
Dream, A Flurry to the Flame's rerun, Act or Die's rerun, Ato's rerun, Till the
Lands Become an Orange, and Yet Another Wave. It also contains Here A People Sows'
rerun, Such Is the Joy of Our Reunion's rerun, both When Elegies Are Ashes versions,
the original Ato, Somniloquium Serenum, Retracing Our Steps, Unrealized Realities,
First of A Thousand Autumns, Bolívar Diagnosed, Sur le lac lune vivante, and 时间啊，向前！ (Время, в Путь! / Vremya, v Put'!).

The retrospective batch adds Babel and The Rides to Lake Silberneherze originals
and reruns, Come Catastrophes or Wakes of Vultures' rerun, the original Here A
People Sows and Such Is the Joy of Our Reunion, Fantasy in the Mirage, and
Crossing. The two original runs of Here A People Sows and Such Is the Joy of Our
Reunion retain their serialized native entrance cues.

The next retrospective review adds Path of Life's original and rerun and What
the Firelight Casts' rerun. Path of Life preserves the animated arcs' native
start angles from the serialized binding.

The next archive review adds To the Grinning Valley, the reruns of Operation
Originium Dust, Il Siracusano, Where Vernal Winds Will Never Blow, and Hortus de
Escapismo, plus both versions of Ending a Grand Overture.

Both Adventure That Cannot Wait for the Sun variants retain the native menu
background from the serialized `EnvelopeParent` layout. Their review records
identify `--envelope-path panel_bg/bg_static` and the drawing-mode button group
omission. Both retain their original SFX cue at 0.083333 seconds.

Absolved Will Be the Seekers adds the original CN Chapter 14 entrance and title
art. The export excludes the native gameplay button groups. The exact
serialized entrance clip has no SFX cue.

See You Soon uses the original CN entrance from the complete native
`atlas_seeyou` bundle. Its archived Global counterpart omits the sprite
referenced by the entrance's left backdrop. The CN pack preserves the complete
regional composition and has no serialized entrance SFX cue.

Both Exodus from the Pale Sea variants preserve the native channel-mask title
effects and distressed blue logo composition. The CN original and EN rerun
have separate artwork and their own verified source revisions. The EN rerun
retains its native rerun lettering. Neither entrance has a serialized SFX cue.

So Long, Adele's Global rerun retains its exact day and night entrance
owners under one source bundle. Use `--legacy-owner` with the reviewed native
prefab name when reproducing a scene. The native day/night switch table and
both owner names are recorded in the review plan. Neither entrance has a
serialized SFX cue.

Dissociative Recombination uses the Global Chapter 15 first-open prefab.
The exporter verifies the companion background loop declared by the prefab
controller. Its first cycle extends beyond the entrance and its curves use
separate bindings. The original background scene switch runs during the full
13.25-second entrance. The source has no entrance SFX cue.

Operation Lucent Arrowhead preserves the original CN timed opening and title art.
The first native backdrop is an unanimated, opaque black plane with an empty
sprite binding. The renderer clears to the same black before drawing, and
explicitly drawing that plane matched all desktop and mobile review frames.
The other empty sprite lies in the omitted gameplay timer. The pack retains
the foreground and original crossover title, with no serialized SFX cue.

Lone Trail Rerun uses its default CN entrance before CW-ST-4 unlocks the
second version. The original broadcast cue starts at 0.083333 seconds. Empty
legacy float tracks have no time samples and leave the authored mask intact.

I Portatori dei Velluti preserves the four-second opening and exact title artwork
from the CN original and Global rerun. Both first-open clips contain a wolf cue
at 0 seconds and a laugh cue at 0.166667 seconds. The packs keep each regional
sample as its own file and use `sounds` to retain both authored cue times. Their
`portraitFit` preference keeps the complete title and artwork visible on narrow
screens. The second sample is part of the archived first opening.

Abnormal Spectrum keeps the Global Chapter 16 first-open timeline at the
authored 17.85 seconds. Its two foregrounds animate on their native activation
times as the original background changes. A Kazdelian Rescue uses the original
CN title art and adds its animated foreground keychain. Both use the reviewed
Spine 3.8 renderer and their exact native material. Neither source serialized
an entrance SFX cue.

Critical Phase Transition uses the Global Chapter 17 first-open prefab and
its full 12.483-second animation. The independent camera and lighting track
starts at four seconds. The exporter maps the camera's native anchored X/Y
and local Z and keeps the original material textures on its three sprite-free
sunshine images. Source verification used a first-open recording with the same
Global and CN entrance and background track keys.

28 packs include original MP3 SFX at serialized animation cues.
Flurry, Act or Die and Bolívar Diagnosed have no recovered serialized entrance SFX cue; no
sound association or timing is invented for them. `player-review-plan.json` records
source clips, explicit game-control exclusions, reviewed coverage and deferred
conversions. Football's runtime-populated scene and Delicious on Terra's placeholders
remain unapproved. Sur le lac's channel stencil masks are now reproduced; Till the
Lands' stencil matte now reveals its native opening instead of four seconds of black.

Stars Don't Sleep (`cn/act56side`) preserves the CN client's 7.4-second entrance and
its 30-second autoplay background animation. The entry sound comes from the same
client's event SFX bank and starts at the serialized `ON_ACT56SIDE_LOAD` cue.
The artwork-only poster uses the final browser-rendered frame with the gameplay
buttons and HUD branches omitted. Unity particle emitters remain in the source
archive.

Retracing Our Steps Rerun uses its current CN rerun prefab and the original
`ON_ACT46SIDE_LOAD` cue at 0.016667 seconds. People, A People uses the Global
event-period bundle, which preserves the English title artwork. Medjehtiqedti Bound
and the original Act or Die use their own Global prefabs. Those three entry clips
have no serialized sound cue. The Act or Die pack omits three non-UI eye meshes
alongside the Unity particle effects.

The exporter supports reviewed legacy curves and unambiguous Mecanim streamed/
constant UI channels, including authored ZXY Euler rotations. Reviewed native channel
stencils preserve Always/Equal/NotEqual comparisons, Keep/Zero/Replace operations,
write/read bit masks and RGBA color-write masks. Stencil contents clear each frame.
Archived source polynomials are checked independently against
Hermite interpolation. Unknown bindings, dense channels and ambiguous Animator
owners fail conversion. Source GLSL uses the material's original keyword variant;
the browser selects its loose-uniform compiler path and supplies the native UI
transforms, animated material values and rectangular/soft masks. Game callbacks,
ParticleSystem emitters and non-UI mesh effects are not executed/rendered.

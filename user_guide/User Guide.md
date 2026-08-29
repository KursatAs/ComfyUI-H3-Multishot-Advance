# H3 Multishot Advance User Guide

This guide explains four Ref2VA workflows, ordered from the simplest setup to
the more advanced source-video edit:

1. Generate a new video from one identity-reference image, with one person and no source video.
2. Generate a new video from two identity-reference images, with two people and no source video.
3. Edit an existing source video by replacing one selected performer with one identity supplied by a reference image.
4. Edit an existing source video by replacing two performers with two identities supplied by reference images.

Last reviewed: 2026-08-29. Comes with absolutely NO warranty.

Reference labels follow input order. The single-person workflow uses:

```text
<Picture 1> -> <Subject 1>
```

The two-person workflows extend the same mapping:

```text
<Picture 1> -> <Subject 1>
<Picture 2> -> <Subject 2>
```

`<Picture N>` identifies a source image asset, while `<Subject N>` identifies
the reusable visible person or content unit represented in the generated video.
For an identity-only image, `<Picture N>` is cited inside the corresponding
`<Subject N>` definition as the source of the visible identity; it does not need
a separate standalone definition or retention entry. A standalone `<Picture N>`
definition is reserved for cases where the image itself acts as a concrete first
frame, keyframe, last frame, edited keyframe, storyboard reference, or composition
anchor. This distinction prevents the source file from being confused with the
visible subject derived from it. In multi-image workflows, image-batch order
therefore determines the Picture numbering and its intended Subject mapping.

Claim only the identity and appearance attributes that are actually visible in
the source image. A face-only portrait can establish facial identity, visible
skin appearance, and visible hair or hairstyle, but it cannot supply unseen
full-body proportions or wardrobe details. For generation without a source
video, define those unseen attributes in the written scene and keep the
resulting design consistent. For source-video editing, body proportions,
wardrobe, blocking, and motion normally come from the mapped source performer
unless the edit explicitly changes them.

### Official Ref2VA capacity

The official MiniMax-H3 model card defines the supported Ref2VA input capacity
as up to 9 images, up to 3 video clips, and up to 3 audio clips. Each video or
audio clip must be 2–15 seconds long, the total duration within each of those
modalities must not exceed 15 seconds, and mixed multimodal input is limited to
12 files in total. Treat these published values as the supported capacity for
workflows in this guide. See the [official MiniMax-H3 model card](https://huggingface.co/MiniMaxAI/MiniMax-H3#model-variants-and-input-specifications).

### Model choice in this project

Ref2VA is the priority and recommended baseline for the workflows in this guide
because it is the official checkpoint intended for multimodal reference images,
videos, and audio. This is not treated as a hard project-level execution barrier:
user testing has shown that the FL2VA checkpoint can sometimes produce
unexpectedly good results with workflows originally authored around reference
conditioning. Such FL2VA results are experimental and are not part of MiniMax's
official Ref2VA support contract, so use Ref2VA when reproducibility and documented
reference behavior matter, and treat FL2VA as an optional test path.

### Shared Multi Model Loader setup

All workflows in this guide use the video project's Multishot Advance Multi Model
Loader. Its widgets are ordered as follows:

```text
model_1_name
model_2_name
model_3_name
video_vae_name
audio_vae_name
clip_name
clip_type
mmproj_name
active_model
activation_reserve_gb
```

The fixed output order is:

```text
model
video_vae
audio_vae
clip
```

The loader follows the workflow's real output connections. Connecting `model`
loads only the slot selected by `active_model`; the other two model slots remain
unloaded. If `model` is disconnected, none of the three model slots is loaded.
The `video_vae`, `audio_vae`, and `clip` resources are likewise loaded only when
their own outputs are connected.

When authoring more than one independently sampled target clip, separate the clips with `---`. Every new `---` clip restarts with `[Shot 1]`. Within one clip, `[Shot 2]`, `[Shot 3]`, and later labels represent real camera cuts inside that same clip.

## 1. One reference image and one person without a source video

This is the simplest Ref2VA workflow. It generates a completely new scene and
new actions from text. Picture 1 supplies the identity of Subject 1. There is no
input video, second subject, video editing, or video continuation.

The resulting task relationship must be:

```text
[reference generation]
```

### Step 1 — Load the correct model

Use a Ref2VA checkpoint as the recommended and officially supported baseline
because the identity image is supplied through reference conditioning. The
experimental FL2VA observation described in **Model choice in this project**
does not replace this recommended setup.

### Step 2 — Prepare the identity image

Prepare the image without changing the person's proportions:

1. Preserve the original aspect ratio.
2. Use a deliberate crop or padding policy for the target canvas.
3. Do not stretch a portrait to the target width or height.
4. Inspect the prepared image before connecting it to the Sampler.

The mapping is:

| Input | Runtime label | Generated subject |
| --- | --- | --- |
| Identity image | `<Picture 1>` | `<Subject 1>` |

### Step 3 — Connect the Sampler inputs

```text
Identity image -> aspect-preserving preparation -> Sampler.reference_images
```

Use these connections:

| Sampler input | Connection |
| --- | --- |
| `reference_images` | The prepared identity image |
| `reference_video` | Unconnected |
| `reference_video_audio` | Unconnected |
| `start_image` | Unconnected |
| `first_frame` | Unconnected |
| `last_frame` | Unconnected |
| `keyframe_images` | Unconnected |

The identity image is reference material, not a concrete opening or closing
frame. Do not also connect it to a keyframe input unless a different workflow
intentionally uses it as an exact frame anchor.

### Step 4 — Configure Prompt Builder

For one newly generated clip, use:

| Prompt Builder option | Value |
| --- | --- |
| `identity_mode` | `subject_definitions + retention_analysis` |
| `prompt_contract` | `full_reference` |
| `task_mode` | `auto` |
| `reference_images` | `1` |
| `reference_image_groups` | Empty |
| `reference_image_role` | `identity_reference` |
| `reference_videos` | `0` |
| `reference_video_audio_role` | `off` |
| `reference_audios` | `0` |
| `global_placement` | `every_shot` |
| `shot_template` | `Off` |
| `camera_preset` | `Off` when camera instructions are written manually |
| `shot_count` | `1` |
| `speech_policy` | `force_silent` for the silent example; `allow_dialogue` for the dialogue variant in Step 7 |

`reference_image_groups` is unnecessary for one image and one subject. Picture
1 automatically supplies Subject 1. `secondary_subjects` must remain empty.

`reference_images=1` is the Builder's editable declared intent; the actual image
still comes from the Sampler's `reference_images` socket. Keeping the declaration
and runtime payload aligned produces the clearest preview and avoids mismatch
warnings. If valid runtime tensors establish a different executable contract,
the Sampler uses the runtime contract automatically and reports the stale
Builder intent as a warning instead of stopping the workflow.

### Step 5 — Define the identity

#### `subject_name`

```text
the referenced person
```

Do not write `<Subject 1> is` in this field. Prompt Builder creates the label
and sentence structure.

#### `subject_description`

```text
the distinct person defined by the exact facial identity, facial structure, facial features, eyes, nose, mouth, jawline, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 1>
```

#### `secondary_subjects`

Leave this field completely empty. This workflow contains no Subject 2.

#### `retention_focus`

```text
the exact facial identity, facial structure, facial features, visible skin appearance, visible hair and hairstyle, and every additional identity or appearance attribute visibly established by <Picture 1>, with stable generated anatomy, scale, perspective, lighting, and temporal consistency
```

### Step 6 — Fill the prompt body fields

These fields accept body text only. Do not paste `subject_definitions:`,
`summary:`, `retention_analysis:`, `detailed_description:`,
`overall_soundscape:`, or `non_diegetic_music:` into an individual field.
Prompt Builder generates those six headers.

#### `global_prompt`

```text
The target video is a newly generated continuous H3 clip featuring <Subject 1>. <Picture 1> supplies the identity of <Subject 1> and only the appearance attributes actually visible in that image. Preserve those reference-supported attributes throughout the complete clip while keeping the generated anatomy, physical proportions, scale, lighting, and spatial continuity stable.
```

#### `style_prompt`

```text
Photorealistic cinematic realism with natural skin detail, coherent anatomy, controlled contrast, physically plausible movement, stable facial geometry, and consistent lens rendering.
```

#### `soundscape_prompt`

```text
Low room ambience, soft ventilation hum, synchronized footsteps, and subtle clothing movement match the visible actions. <Subject 1> remains silent with a closed mouth and no foreground speech.
```

#### `music_prompt`

```text
N/A
```

#### `shot_script`

```text
[Shot 1] <Subject 1>, whose exact identity and visible appearance attributes come from <Picture 1>, stands alone in a dim industrial corridor. <Subject 1> slowly looks toward a closed metal door, takes three measured steps forward, pauses, raises one hand toward the handle, and listens without speaking. Preserve <Subject 1>'s exact face, facial structure, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 1> through the complete motion. Keep the generated anatomy and physical proportions stable. A slow camera push-in keeps the face readable while maintaining natural perspective, consistent lighting, and coherent spatial continuity.
```

### Step 7 — Add dialogue when needed

Dialogue is generated directly from structured prompt text; an external voice
reference is not required. For the dialogue variant:

```text
speech_policy = allow_dialogue
reference_video_audio_role = off
reference_audios = 0
```

Replace the silent `soundscape_prompt` with:

```text
Low room ambience, soft ventilation hum, synchronized footsteps, and subtle clothing movement accompany one clear foreground voice from <Subject 1> (S1). The spoken line is intelligible and spatially consistent with <Subject 1>'s position.
```

Replace the silent `shot_script` with:

```text
[Shot 1] <Subject 1> (S1), whose exact identity and visible appearance attributes come from <Picture 1>, stands alone in a dim industrial corridor. <Subject 1> slowly looks toward a closed metal door, takes three measured steps forward, pauses, and raises one hand toward the handle. <Subject 1> turns slightly toward the camera and speaks with natural synchronized lip movement.
(S1) <d>[English] There is something behind this door.</d>
After speaking, <Subject 1> looks back at the door and listens. Preserve <Subject 1>'s exact face, facial structure, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 1> through the complete speaking performance. Keep the generated anatomy and physical proportions stable. A slow camera push-in keeps the face and mouth readable while maintaining natural perspective, consistent lighting, and coherent spatial continuity.
```

`(S1)` remains the stable speaker id for Subject 1. Replace `[English]` with the
actual spoken language and put only the spoken words inside `<d>...</d>`.

### Step 8 — Verify the compiled result

The compiled preview must contain the official sections in this order:

```text
subject_definitions:
summary:
retention_analysis:
detailed_description:
overall_soundscape:
non_diegetic_music:
```

For this workflow:

- `subject_definitions` establishes only Subject 1 and cites Picture 1 inside
  that Subject definition as its identity source; it does not create a separate
  standalone Picture 1 definition for an identity-only image.
- `summary` contains `[reference generation]`.
- `detailed_description` begins with one or two English style or global-context
  sentences, followed by the internal camera sequence beginning at `[Shot 1]`.
- No section contains `<Subject 2>`, `<Picture 2>`, `<Video 1>`, video editing,
  or video continuation language.
- In the dialogue variant, `(S1)` and its `<d>[Language] ...</d>` line remain in
  `detailed_description`, and no force-silent policy is active.

## 2. Two reference images without a source video

This workflow generates a new scene and new actions from text. The two input images supply identity only. There is no input video, video editing, or video continuation.

The resulting task relationship must be:

```text
[reference generation]
```

### Step 1 — Load the correct model

Use a Ref2VA checkpoint as the recommended and officially supported baseline
because the two identity images are supplied through reference conditioning.
FL2VA remains only the optional experimental test path described earlier.

### Step 2 — Prepare and order the two identity images

Prepare each image independently before batching:

1. Preserve the original aspect ratio.
2. Use a deliberate crop or padding policy to produce compatible output dimensions.
3. Do not stretch either portrait to match the other image.
4. Inspect both prepared images before creating the batch.
5. Put the intended first person in batch position 1 and the intended second person in batch position 2.

The final order is:

| Batch position | Runtime label | Generated subject |
| --- | --- | --- |
| First image | `<Picture 1>` | `<Subject 1>` |
| Second image | `<Picture 2>` | `<Subject 2>` |

The Sampler accepts one `IMAGE` batch at `reference_images`, not two independent image wires:

```text
Person A image -> aspect-preserving preparation --┐
                                                  ├-> Image Batch -> Sampler.reference_images
Person B image -> aspect-preserving preparation --┘
```

### Step 3 — Connect the Sampler inputs

Use these connections for the source-video-free workflow:

| Sampler input | Connection |
| --- | --- |
| `reference_images` | The ordered two-image batch |
| `reference_video` | Unconnected |
| `reference_video_audio` | Unconnected |
| `start_image` | Unconnected |
| `first_frame` | Unconnected |
| `last_frame` | Unconnected |
| `keyframe_images` | Unconnected |

The identity photos are reference material, not concrete opening or closing frames. Do not also connect them to keyframe inputs unless a different workflow intentionally uses them as exact frame anchors.

### Step 4 — Configure Prompt Builder

For one newly generated clip, use:

| Prompt Builder option | Value |
| --- | --- |
| `identity_mode` | `subject_definitions + retention_analysis` |
| `prompt_contract` | `full_reference` |
| `task_mode` | `auto` |
| `reference_images` | `2` |
| `reference_image_groups` | `1,1` |
| `reference_image_role` | `identity_reference` |
| `reference_videos` | `0` |
| `reference_video_audio_role` | `off` |
| `reference_audios` | `0` |
| `global_placement` | `every_shot` |
| `shot_template` | `Off` |
| `camera_preset` | `Off` when camera instructions are written manually |
| `shot_count` | `1` |
| `speech_policy` | `force_silent` for the silent example; `allow_dialogue` for the dialogue variant in Step 7 |

`reference_videos=0` means `reference_video_role` has no active video to describe. Leave the role at its existing value, but do not mention `<Video 1>` anywhere in the prompt.

`reference_images=2` is the Builder's editable declared intent; the actual images
still come from the Sampler's `reference_images` socket. Keep the declaration and
runtime batch aligned for a clear preview and deterministic Picture ordering. A
valid runtime batch remains authoritative if the persisted Builder count is stale,
and the mismatch is reported as an automatic-correction warning rather than a
hard failure.

### Step 5 — Define both identities

#### `subject_name`

```text
the first referenced person
```

Do not write `<Subject 1> is` in this field. Prompt Builder creates the label and sentence structure.

#### `subject_description`

```text
the first distinct person, defined by the exact facial identity, facial structure, facial features, eyes, nose, mouth, jawline, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 1>
```

#### `secondary_subjects`

For exactly two people, this field is strongly recommended so Subject 2 can be
defined explicitly, editably, and reliably. Provide exactly one non-empty
description line:

```text
the second distinct person, defined by the exact facial identity, facial structure, facial features, eyes, nose, mouth, jawline, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 2>
```

That one line becomes `<Subject 2>`. Do not put `secondary_subjects:`, `subject_definitions:`, or `<Subject 2> is` inside the field.

The grouping is required for a two-person mapping; the editable Subject 2
description is strongly recommended:

```text
reference_image_groups = 1,1
secondary_subjects = one complete description line for the person in <Picture 2>
```

`reference_image_groups=1,1` binds Picture 1 to Subject 1 and Picture 2 to Subject 2. The `secondary_subjects` line supplies the editable definition of Subject 2.

#### `retention_focus`

```text
the exact facial identity, facial structure, facial features, visible skin appearance, visible hair and hairstyle, and every additional identity or appearance attribute visibly established by the corresponding Picture, with distinct and stable generated anatomy, scale, perspective, lighting, and temporal consistency
```

Prompt Builder applies this editable focus directly to Subject 1 and creates a fixed `fully_preserved` retention entry for each secondary subject. Repeat the most important identity-separation requirements in `shot_script` as well.

### Step 6 — Fill the prompt body fields

These fields accept body text only. Do not paste `subject_definitions:`, `summary:`, `retention_analysis:`, `detailed_description:`, `overall_soundscape:`, or `non_diegetic_music:` into an individual field. Prompt Builder generates those six headers.

#### `global_prompt`

```text
The target video is a newly generated continuous H3 shot featuring <Subject 1> and <Subject 2> as two different people in the same scene. Preserve their separate identities throughout the complete clip: <Subject 1> keeps only the identity and visible appearance attributes supplied by <Picture 1>, while <Subject 2> keeps only the different identity and visible appearance attributes supplied by <Picture 2>. Maintain stable generated anatomy, spatial continuity, action ownership, gaze direction, interpersonal distance, and consistent lighting across both people.
```

#### `style_prompt`

```text
Photorealistic cinematic realism with natural skin detail, coherent anatomy, controlled contrast, stable facial geometry, physically plausible movement, and consistent lens rendering. Keep one coherent face belonging only to <Subject 1> and one different coherent face belonging only to <Subject 2>; facial features, hair, body characteristics, and identity cues must not migrate between them.
```

#### `soundscape_prompt`

```text
Low room ambience, soft ventilation hum, synchronized footsteps, subtle clothing movement, and quiet hand contact sounds match the visible actions. Both subjects remain silent with closed mouths and no foreground speech.
```

#### `music_prompt`

```text
N/A
```

#### `shot_script`

```text
[Shot 1] <Subject 1>, whose exact identity and visible appearance attributes come from <Picture 1>, stands on the left side of a dim industrial room facing <Subject 2>. <Subject 2>, whose different exact identity and visible appearance attributes come from <Picture 2>, stands on the right side facing <Subject 1>. <Subject 1> slowly raises one hand and points toward a closed metal door. <Subject 2> follows the gesture with their eyes, turns toward the door, takes two measured steps forward, places one hand on the metal handle, pauses, and looks back at <Subject 1>. <Subject 1> remains in place and responds with a restrained nod. Preserve <Subject 1>'s exact face, facial structure, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 1>. Independently preserve <Subject 2>'s different exact face, facial structure, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 2>. Keep both generated anatomies stable and keep both identities visually separate when they face each other, move closer, overlap in depth, turn into profile, or become partially occluded. A slow lateral tracking camera keeps both people readable in frame while maintaining consistent screen direction, eyelines, scale, and spatial continuity.
```

Give every important action an explicit owner. Prefer:

```text
<Subject 1> reaches for the handle while <Subject 2> watches.
```

Avoid vague collective instructions such as:

```text
They move toward the door and interact.
```

### Step 7 — Add dialogue when needed

For a two-person conversation, keep one permanent speaker id per subject:

```text
<Subject 1> -> (S1)
<Subject 2> -> (S2)
speech_policy = allow_dialogue
```

No external voice reference is required for text-generated dialogue. Keep
`reference_video_audio_role=off` and `reference_audios=0` when no real audio
payload is connected.

Replace the silent `soundscape_prompt` with:

```text
Low room ambience, soft ventilation hum, synchronized footsteps, and subtle clothing movement accompany two clear foreground voices. <Subject 1> (S1) and <Subject 2> (S2) have distinct, stable voices whose spatial positions follow the visible speakers.
```

Replace the silent `shot_script` with:

```text
[Shot 1] <Subject 1> (S1), whose exact identity and appearance come from <Picture 1>, stands on the left side of a dim industrial room facing <Subject 2> (S2). <Subject 2>, whose different exact identity and appearance come from <Picture 2>, stands on the right. <Subject 1> points toward a closed metal door and speaks with natural synchronized lip movement while <Subject 2> listens.
(S1) <d>[English] There is something behind this door.</d>
<Subject 2> turns toward the door, studies it briefly, then looks back at <Subject 1> and replies with natural synchronized lip movement.
(S2) <d>[English] Then let's open it together.</d>
<Subject 1> responds with a restrained nod. Preserve <Subject 1>'s exact identity only from <Picture 1> and <Subject 2>'s different exact identity only from <Picture 2>. Keep the S1-to-Subject 1 and S2-to-Subject 2 speaker assignments fixed through every speaking turn, camera movement, overlap, profile view, and partial occlusion. A slow lateral tracking camera keeps both faces and mouths readable while maintaining stable eyelines, scale, lighting, and spatial continuity.
```

Do not swap `(S1)` and `(S2)` after movement or position crossing. Replace each
`[English]` label with the language actually spoken.

### Step 8 — Verify the compiled result

The compiled preview must use the official six-section order:

```text
subject_definitions:
summary:
retention_analysis:
detailed_description:
overall_soundscape:
non_diegetic_music:
```

For this workflow:

- `subject_definitions` establishes Subject 1 and Subject 2, citing Picture 1
  inside the Subject 1 definition and Picture 2 inside the Subject 2 definition
  as identity sources; identity-only pictures do not receive standalone entries.
- `summary` contains `[reference generation]`.
- `detailed_description` starts its internal camera sequence at `[Shot 1]`.
- No section contains `<Video 1>`, video editing, or video continuation language.
- In the dialogue variant, `(S1)` remains bound to Subject 1 and `(S2)` remains
  bound to Subject 2 throughout `detailed_description`.

## 3. One reference image with a source video

This workflow edits an existing video. Picture 1 supplies the replacement
identity for one selected source performer. Video 1 supplies that performer's
actions, timing, blocking, camera movement, scene structure, and all other
content that must be preserved.

The resulting task relationship must be:

```text
[reference generation + video editing]
```

It is not a video-continuation task.

### Step 1 — Load the correct model and prepare the sources

Use a Ref2VA checkpoint as the recommended baseline. FL2VA remains an optional
experimental test path as described in **Model choice in this project**. Prepare
Picture 1 with an aspect-preserving crop or padding policy; do not stretch the
face or body to the target dimensions.

Load the source video as an image-frame sequence. Before writing the prompt,
identify exactly which source performer will be replaced.

### Step 2 — Establish the performer mapping

The permanent mapping is:

```text
<Picture 1> -> <Subject 1> -> selected source performer
```

If the source video contains more than one person, identify the replacement
target with stable opening cues such as position, wardrobe, role, or an object
they hold. Preserve every non-target person unchanged.

Example:

```text
The source performer standing in the foreground at the opening and wearing the darker jacket is the original primary performer and is replaced by <Subject 1>. This assignment remains fixed even when the performer moves, turns away, becomes occluded, leaves the frame, or re-enters. Every secondary person remains part of the preserved source-video content and is not replaced.
```

Do not keep identifying the target only as “the left person” or “the foreground
person” after the opening. Screen position can change; the established performer
assignment must remain fixed.

### Step 3 — Connect the Sampler inputs

```text
Picture 1 -> aspect-preserving preparation -> Sampler.reference_images
Source video frames -----------------------> Sampler.reference_video
```

Use these connections when source audio is not part of the edit:

| Sampler input | Connection |
| --- | --- |
| `reference_images` | Prepared Picture 1 |
| `reference_video` | Source video image frames |
| `reference_video_audio` | Unconnected |
| `start_image` | Unconnected |
| `first_frame` / `last_frame` | Unconnected |
| `keyframe_images` | Unconnected |

If source audio is intentionally used, connect the real audio payload to
`reference_video_audio`, select the intended audio role in Prompt Builder, and
declare one audio reference. Do not claim `<Audio 1>` or copied source audio
when that socket is unconnected.

### Step 4 — Configure Prompt Builder

For one edited target clip without source audio conditioning, use:

| Prompt Builder option | Value |
| --- | --- |
| `identity_mode` | `subject_definitions + retention_analysis` |
| `prompt_contract` | `full_reference` |
| `task_mode` | `auto` |
| `reference_images` | `1` |
| `reference_image_groups` | Empty |
| `reference_image_role` | `identity_reference` |
| `reference_videos` | `1` |
| `reference_video_role` | `video_edit_source` |
| `reference_video_audio_role` | `off` |
| `reference_audios` | `0` |
| `global_placement` | `every_shot` |
| `shot_template` | `Off` |
| `camera_preset` | `Off` because the source video supplies the camera path |
| `shot_count` | `1` |
| `speech_policy` | `force_silent` for the silent example; `allow_dialogue` for the dialogue variant in Step 7 |

`reference_image_groups` remains empty because Picture 1 belongs to the only
subject. `secondary_subjects` must also remain empty.

When source audio is intentionally connected, change
`reference_video_audio_role` from `off` to the correct role and set
`reference_audios=1`. The written prompt must describe only the role actually
wired and selected.

### Step 5 — Define the replacement identity

#### `subject_name`

```text
the replacement person
```

#### `subject_description`

```text
the person whose exact facial identity, facial structure, facial features, eyes, nose, mouth, jawline, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown come from <Picture 1>
```

#### `secondary_subjects`

Leave this field completely empty. Other people visible in Video 1 are
preserved source-video content; they are not additional reference-defined
subjects.

#### `retention_focus`

```text
the exact face, facial structure, visible skin appearance, visible hair and hairstyle, and every additional identity or appearance attribute actually shown in <Picture 1>, with body scale, physical proportions, wardrobe, perspective, lighting, and temporal motion inherited from the mapped source-video performer
```

### Step 6 — Fill the source-video prompt body fields

Replace the performer-identification cues below with cues that actually match
the source video. Paste only body text and never include an official H3 section
header inside these fields.

#### `global_prompt`

```text
This is a direct identity-replacement edit of <Video 1>. Preserve the source video's complete timeline, environment, secondary people, wardrobe, props, composition, camera movement, timing, pacing, lighting, focus, occlusions, and physical interactions while replacing only its original primary performer with <Subject 1>. The original primary performer is identified at the opening by the foreground position and darker jacket. This assignment remains fixed through the complete timeline.
```

#### `style_prompt`

```text
Photorealistic seamless identity replacement with one coherent face belonging to <Subject 1>, stable anatomy, natural edge integration, and source-matched perspective, motion blur, depth of field, color response, grain, and illumination.
```

#### `soundscape_prompt`

When source audio is not connected:

```text
Natural source-matched ambience and synchronized physical action sounds follow <Video 1>'s visible events. No foreground dialogue is added unless explicitly described.
```

#### `music_prompt`

```text
N/A
```

#### `shot_script`

```text
[Shot 1] Use <Video 1> as the exact source timeline. Preserve its complete composition, camera path, framing, environment, lighting, timing, pacing, wardrobe, props, secondary people, occlusions, and physical interactions. Replace only the original primary performer, identified at the opening by the foreground position and darker jacket, with <Subject 1> for the entire clip. <Subject 1> occupies precisely that source performer's screen position and scale and reproduces the same body proportions, body motion, pose transitions, gestures, gaze direction, expression timing, object contact, wardrobe, and visibility through every occlusion. At the same time, <Subject 1> retains the exact facial identity, facial structure, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 1> from every visible angle. Keep the source-performer-to-<Subject 1> assignment fixed through movement, turns, occlusions, exits, and re-entries. Match <Video 1>'s perspective, focus, motion blur, color, grain, and illumination so the replacement remains one coherent person native to the source footage. Preserve every secondary person and all other non-replaced visual content from <Video 1> without structural change.
```

### Step 7 — Add dialogue when needed

First decide whether the target should generate new dialogue or reuse real
source audio. Do not combine contradictory paths.

For newly generated dialogue, keep the source-audio socket unconnected and use:

```text
speech_policy = allow_dialogue
reference_video_audio_role = off
reference_audios = 0
```

Keep the speaker mapping tied to the permanent performer mapping:

```text
original primary performer -> <Subject 1> -> (S1)
```

Replace the non-dialogue `soundscape_prompt` with:

```text
Preserve scene-matched ambience and synchronized physical action sounds from <Video 1>'s visible events while generating one clear foreground voice from <Subject 1> (S1). The voice remains spatially aligned with the selected source performer, and the spoken line follows the corresponding source-video speaking beat.
```

Use a dialogue-aware `shot_script` such as:

```text
[Shot 1] Use <Video 1> as the exact source timeline. Replace only the original primary performer with <Subject 1> (S1), using the identity supplied only by <Picture 1>. Keep this performer, subject, and speaker assignment fixed through the complete timeline. At the original primary performer's source-video speaking beat, <Subject 1> reproduces the same head motion, pose, gaze, expression timing, and mouth performance and speaks with synchronized lip movement.
(S1) <d>[English] We need to leave now.</d>
Preserve <Video 1>'s framing, camera path, blocking, timing, pacing, environment, lighting, props, secondary people, occlusions, physical interactions, and all non-replaced visual content. Preserve <Subject 1>'s identity only from <Picture 1> and keep (S1) bound only to <Subject 1> through movement, turns, occlusions, exits, and re-entries.
```

Replace the example line and speaking beat with dialogue and timing that fit the
actual source video. If the source performer has no speaking beat, adding new
dialogue intentionally changes the mouth performance and must be described at a
specific suitable moment.

If real source audio is intentionally reused instead, connect it to
`reference_video_audio`, set `reference_audios=1`, and choose the matching role
such as `audio_full_copy`, `audio_partial_copy`, or `voice_timbre_reference`.
Do not write new dialogue that contradicts audio being copied from the source.

### Step 8 — Verify the compiled result

The compiled preview must contain the official six sections in order. For this
workflow:

- `subject_definitions` establishes only Subject 1, cites Picture 1 inside that
  Subject definition as its identity source, and defines `<Video 1>` separately
  as the source video being edited.
- `summary` begins with `[reference generation + video editing] The target video
  is an edited version of <Video 1>.`
- `retention_analysis` preserves Subject 1's identity and Video 1's
  role-specific source structure.
- `detailed_description` keeps the selected source-performer-to-Subject 1
  mapping fixed.
- No section introduces `<Subject 2>` or `<Picture 2>`.
- The prompt does not describe Video 1 as a continuation source.
- No audio-source claim appears unless a real audio payload is connected and
  declared.
- In the generated-dialogue variant, `(S1)` remains bound to Subject 1 and the
  selected source performer.

## 4. Two reference images with a source video

This workflow edits an existing video. Picture 1 and Picture 2 supply the two replacement identities. Video 1 supplies the original performers' actions, timing, blocking, camera movement, scene structure, and other content that must be preserved.

The resulting task relationship must be:

```text
[reference generation + video editing]
```

It is not a video-continuation task.

### Step 1 — Load the correct model and prepare all sources

Use a Ref2VA checkpoint as the recommended baseline. FL2VA remains an optional
experimental test path as described in **Model choice in this project**. Prepare
Picture 1 and Picture 2 independently: preserve their aspect ratios, use
compatible batch dimensions, avoid stretching, and keep the intended Subject 1
image first.

Load the source video as an image-frame sequence. Identify the two original performers before writing the prompt.

### Step 2 — Establish a stable performer mapping

Do not write only “replace both people.” Define a permanent one-to-one assignment using at least two cues for each source performer, such as:

- opening-frame position;
- clothing color or wardrobe;
- foreground/background position;
- role in the action;
- seated/standing state.

Example:

```text
The source performer standing on the left at the opening and wearing the darker outfit is Performer A and is replaced by <Subject 1>. The source performer standing on the right at the opening and wearing the lighter outfit is Performer B and is replaced by <Subject 2>. These assignments remain fixed even when the performers cross positions, turn away, become partially occluded, or leave and re-enter the frame.
```

After the opening mapping, use Performer A and Performer B rather than continuing to identify them only as “left” and “right.” Their screen positions may change.

### Step 3 — Connect the Sampler inputs

```text
Picture 1 preparation --┐
                        ├-> Image Batch -> Sampler.reference_images
Picture 2 preparation --┘

Source video frames ---------------------> Sampler.reference_video
```

Use these connections when source audio is not part of the edit:

| Sampler input | Connection |
| --- | --- |
| `reference_images` | The ordered two-image batch |
| `reference_video` | Source video image frames |
| `reference_video_audio` | Unconnected |
| `start_image` | Unconnected |
| `first_frame` / `last_frame` | Unconnected |
| `keyframe_images` | Unconnected |

If source audio is intentionally used, connect the real audio payload to `reference_video_audio`, select the intended audio role in Prompt Builder, and declare one audio reference. Do not claim `<Audio 1>` or copied source audio when that socket is unconnected.

### Step 4 — Configure Prompt Builder

For one edited target clip without source audio conditioning, use:

| Prompt Builder option | Value |
| --- | --- |
| `identity_mode` | `subject_definitions + retention_analysis` |
| `prompt_contract` | `full_reference` |
| `task_mode` | `auto` |
| `reference_images` | `2` |
| `reference_image_groups` | `1,1` |
| `reference_image_role` | `identity_reference` |
| `reference_videos` | `1` |
| `reference_video_role` | `video_edit_source` |
| `reference_video_audio_role` | `off` |
| `reference_audios` | `0` |
| `global_placement` | `every_shot` |
| `shot_template` | `Off` |
| `camera_preset` | `Off` because the source video supplies the camera path |
| `shot_count` | `1` |
| `speech_policy` | `force_silent` for the silent example; `allow_dialogue` for the dialogue variant in Step 7 |

When source audio is intentionally connected, change `reference_video_audio_role` from `off` to the correct role and set `reference_audios=1`. Available intent includes voice timbre, ambience, rhythm, full-copy, and partial-copy roles. The written prompt must describe only the role actually wired and selected.

### Step 5 — Define both replacement identities

#### `subject_name`

```text
the first referenced person
```

#### `subject_description`

```text
the first distinct person, defined by the exact facial identity, facial structure, facial features, eyes, nose, mouth, jawline, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 1>
```

#### `secondary_subjects`

For an explicit, editable, and reliable Subject 2 definition, it is strongly
recommended to use exactly one non-empty line:

```text
the second distinct person, defined by the exact facial identity, facial structure, facial features, eyes, nose, mouth, jawline, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 2>
```

Do not add `<Subject 2> is` or a section header. Prompt Builder turns this line into Subject 2.

Keep the separate subject grouping:

```text
reference_image_groups = 1,1
```

For `retention_focus`, use source-video integration language:

```text
the exact facial identity, facial structure, facial features, visible skin appearance, visible hair and hairstyle, and every additional identity or appearance attribute visibly established by the corresponding Picture, with body scale, physical proportions, wardrobe, perspective, lighting, and temporal motion inherited from the corresponding mapped source-video performer
```

Picture 1 still belongs only to Subject 1, and Picture 2 still belongs only to Subject 2. Video 1 supplies the editable timeline and structure; it does not replace the identity-source mapping.

### Step 6 — Fill the source-video prompt body fields

Replace the opening-position and wardrobe cues below with cues that actually
match the source video. Paste only body text and never include an official H3
section header inside these fields.

#### `global_prompt`

```text
This is a direct two-person identity-replacement edit of <Video 1>. Preserve the source video's complete timeline, environment, wardrobe, props, composition, camera movement, timing, pacing, lighting, focus, occlusions, and physical interactions. The source performer standing on the left at the opening and wearing the darker outfit is Performer A and is replaced by <Subject 1>. The source performer standing on the right at the opening and wearing the lighter outfit is Performer B and is replaced by <Subject 2>. These assignments remain fixed throughout the complete timeline, including after position crossings, turns, occlusions, exits, and re-entries.
```

#### `style_prompt`

```text
Photorealistic seamless two-person identity replacement with one coherent face belonging only to <Subject 1> and one different coherent face belonging only to <Subject 2>. Preserve stable anatomy and natural edge integration while matching <Video 1>'s perspective, focus, motion blur, depth of field, color response, grain, and illumination. Keep the two identities visually separate at every moment; facial features, hair, and identity cues must not migrate between them.
```

#### `soundscape_prompt`

When source audio is not connected:

```text
Natural scene-matched ambience and synchronized physical action sounds follow the visible events in <Video 1>. No foreground dialogue is added unless explicitly described.
```

#### `music_prompt`

```text
N/A
```

#### `shot_script`

```text
[Shot 1] Use <Video 1> as the exact source timeline. Preserve its complete composition, camera path, framing, environment, lighting, timing, pacing, wardrobe, props, occlusions, and physical interactions. Replace Performer A, identified at the opening by the left-side position and darker outfit, with <Subject 1>. Replace Performer B, identified at the opening by the right-side position and lighter outfit, with <Subject 2>. <Subject 1> occupies precisely Performer A's source-video positions and scale and reproduces Performer A's body proportions, body motion, pose transitions, gestures, gaze direction, expression timing, object contact, wardrobe, and visibility through every occlusion, while retaining the exact facial identity, facial structure, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 1>. Independently, <Subject 2> occupies precisely Performer B's source-video positions and scale and reproduces Performer B's body proportions, body motion, pose transitions, gestures, gaze direction, expression timing, object contact, wardrobe, and visibility through every occlusion, while retaining the different exact facial identity, facial structure, visible skin appearance, visible hair and hairstyle, and every other identity or appearance attribute actually shown in <Picture 2>. Keep the Performer A-to-<Subject 1> and Performer B-to-<Subject 2> assignments fixed when they approach, touch, overlap, cross positions, turn away, become partially hidden, leave the frame, or re-enter. Preserve their interpersonal spacing, eye lines, action-response timing, and physical contact exactly as established by <Video 1>. All non-replaced visual content follows <Video 1> without structural change.
```

### Step 7 — Add dialogue when needed

First decide whether the target should generate new dialogue or reuse real
source audio. Do not combine contradictory paths.

For newly generated dialogue, keep the source-audio socket unconnected and use:

```text
speech_policy = allow_dialogue
reference_video_audio_role = off
reference_audios = 0
```

Keep the speaker mapping tied to the permanent performer mapping:

```text
Performer A -> <Subject 1> -> (S1)
Performer B -> <Subject 2> -> (S2)
```

Replace the non-dialogue `soundscape_prompt` with:

```text
Preserve scene-matched ambience and synchronized physical action sounds from the visible source-video events while generating two clear foreground voices. <Subject 1> (S1) and <Subject 2> (S2) remain spatially aligned with their source-performer positions, and each spoken line follows the corresponding source-video speaking beat.
```

Use a dialogue-aware `shot_script` such as:

```text
[Shot 1] Use <Video 1> as the exact source timeline. Performer A is replaced by <Subject 1> (S1), using the identity supplied only by <Picture 1>. Performer B is replaced by <Subject 2> (S2), using the different identity supplied only by <Picture 2>. Keep both performer, subject, and speaker assignments fixed through the complete timeline. At Performer A's first source-video speaking beat, <Subject 1> reproduces Performer A's head motion, expression timing, and mouth performance and speaks with synchronized lip movement.
(S1) <d>[English] We need to get out of here immediately.</d>
At Performer B's reply beat, <Subject 2> reproduces Performer B's corresponding pose, gaze, expression timing, and mouth performance and replies with synchronized lip movement.
(S2) <d>[English] I will check the door first.</d>
Preserve <Video 1>'s framing, camera path, blocking, timing, pacing, environment, lighting, props, occlusions, physical interactions, and all non-replaced visual content. Preserve <Subject 1>'s identity only from <Picture 1> and <Subject 2>'s different identity only from <Picture 2>. Keep (S1) bound only to <Subject 1> and (S2) bound only to <Subject 2> through crossings, turns, occlusions, exits, and re-entries.
```

Replace the example lines and speaking beats with dialogue and timing that fit
the actual source video.

If real source audio is intentionally reused instead, connect it to
`reference_video_audio`, set `reference_audios=1`, and choose the matching role
such as `audio_full_copy`, `audio_partial_copy`, or `voice_timbre_reference`.
Do not write new dialogue that contradicts audio being copied from the source.

### Step 8 — Verify the compiled result

The compiled preview must still contain the same six official sections in order. For this workflow:

- `subject_definitions` establishes both subjects, cites each identity-only
  Picture inside its corresponding Subject definition, and defines `<Video 1>`
  separately as the source video being edited.
- `summary` begins with `[reference generation + video editing] The target video
  is an edited version of <Video 1>.`
- `retention_analysis` preserves the two independent identities and the role-specific source-video structure.
- `detailed_description` keeps the Performer A-to-Subject 1 and Performer B-to-Subject 2 mapping fixed.
- The prompt does not describe Video 1 as a continuation source.
- No audio-source claim appears unless a real audio payload is connected and declared.
- In the generated-dialogue variant, `(S1)` remains bound to Subject 1 and
  Performer A, while `(S2)` remains bound to Subject 2 and Performer B.

## 5. Common authoring rules

### Flexible Picture assignments

Write Picture assignments directly in the existing Prompt Builder text fields.
Picture and Subject numbers are independent, and one Picture may supply
explicitly named properties for multiple subjects, objects, animals, the scene,
or any body part/anatomical feature. Only the declared properties transfer.

With multiple Pictures and a blank `reference_image_groups`, unassigned Pictures
remain `AUTO` rather than becoming Subject 1. Use `reference_image_groups` only
when the legacy identity-group shorthand is intended, such as `2,1`.

### Full-reference language and description density

Write all six full-reference sections in English. Preserve the original language
only for dialogue and lyrics inside `<d>...</d>` and for text visibly present in
the scene. For generation tasks, the official guide normally recommends a
`detailed_description` of approximately 350–500 English words. Dialogue-heavy
content should prioritize fitting the complete spoken timeline, while video-edit
descriptions should scale with the complexity of the source rather than target a
mechanical word count. These are not hard parser-validation requirements; they
are quality and official-format compliance guidance. See the
[official Full-Reference Mode guide](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md).

### Body fields must not contain section headers

Prompt Builder body fields accept prose only. If a body field contains an official header, the Builder nests one section inside another and raises `nested_section_header`.

Do not paste these labels into `global_prompt`, `style_prompt`, `soundscape_prompt`, `music_prompt`, or `shot_script`:

```text
subject_definitions:
summary:
retention_analysis:
detailed_description:
overall_soundscape:
non_diegetic_music:
```

### Structured dialogue rules

For an intentionally speaking clip, set `speech_policy=allow_dialogue` and use
both a stable speaker event and an exact dialogue tag:

```text
[Shot 1] <Subject 1> (S1) turns toward the camera and speaks.
(S1) <d>[English] The signal is stable.</d>
```

- `(S1)`, `(S2)`, and later ids identify stable speakers; they must not change
  when subjects move or cross positions.
- `[English]` or another appropriate language label identifies the spoken
  language.
- Only the spoken words belong inside `<d>...</d>`; actions stay outside it.
- Every complete statement, question, or exclamation inside `<d>...</d>` must
  end with the appropriate `.`, `?`, or `!` immediately before `</d>`.
- Quotation marks alone describe quoted text but do not reliably activate
  foreground speech or voice conditioning.
- Do not combine `speech_policy=force_silent` or closed-mouth/no-speech wording
  with structured dialogue.
- A voice-timbre reference is used only when a real audio payload is connected,
  declared, and the target clip contains active speech.

### Every important action needs an owner

Use `<Subject 1>`, `<Subject 2>`, Performer A, or Performer B whenever identity tracking matters. Avoid ambiguous collective pronouns during contact, overlap, crossing, occlusion, and re-entry.

### Declared counts should describe the intended runtime payloads

Prompt Builder's `reference_images`, `reference_videos`, and `reference_audios`
values store editable authoring intent and determine the Builder preview. The
Sampler sockets carry the real tensors and are the final authority for the
executable runtime contract. Keep the declarations, asset order, grouping, and
roles aligned with the connected payloads so the preview accurately represents
the workflow. If persisted Builder intent disagrees with otherwise valid runtime
tensors, the Sampler uses the runtime contract automatically and emits a warning.
Count and role differences for the same image, video, or audio modality are
combined into one warning for that modality. Missing required tensors, undefined
Picture/Video/Audio labels, namespace conflicts, invalid section structure, and
nonsequential shot declarations remain hard failures. Undefined Subject labels
and recoverable timeline timestamp/range issues are reported as warnings.

## 6. Troubleshooting

### `undefined_subject_reference ... <Subject 2>`

This warning means the prompt uses Subject 2, but `subject_definitions` established only Subject 1. Confirm that:

- `reference_images=2`;
- the runtime batch contains exactly two images;
- `reference_image_groups=1,1`;
- `secondary_subjects` preferably contains exactly one non-empty description
  line so Subject 2 remains explicitly, editably, and reliably defined;
- Picture 1 and Picture 2 are in the intended batch order.

### `nested_section_header: detailed_description ...`

At least one Prompt Builder body field contains an official H3 section header. Remove the header and leave only its body text; Prompt Builder generates the section wrapper.

### The two subjects receive each other's faces

Confirm the image-batch order and `1,1` grouping. In a source-video edit, also establish a permanent performer mapping from stable opening cues and keep that assignment fixed through crossings and occlusions.

### Prompt count and runtime batch disagree

`reference_images` is editable Builder intent, while the Sampler receives the
actual tensor batch. Align the count, order, grouping, and roles whenever
possible. If the runtime payload is valid but the persisted Builder intent is
stale, the Sampler automatically uses the runtime contract and reports a warning.
This recoverable mismatch is different from missing tensors, undefined
Picture/Video/Audio labels, namespace conflicts, invalid section structure, or
nonsequential shot declarations, which still stop the workflow. Undefined Subject
labels and recoverable timeline timestamp/range issues remain warnings. Apply the
same authoring principle to video and audio references.

### Faces appear stretched or compressed

Prepare each source image independently before batching. Match tensor dimensions with aspect-preserving crop or padding. Never resize one portrait to another portrait's dimensions by changing its aspect ratio.

## 7. Reference sources

- Official MiniMax-H3 Full-Reference Mode Rewrite Output Format Guide: https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md
- Official MiniMax-H3 model variants and Ref2VA input capacity: https://huggingface.co/MiniMaxAI/MiniMax-H3#model-variants-and-input-specifications
- Prompt Builder image grouping and subject generation: `../nodes/h3_prompt_builder.py`
- Sampler reference-image batch slot generation: `../nodes/h3_references.py`
- Full-reference contract validation: `../nodes/h3_prompt_contract.py`

The official guide requires full-reference prompts to define reusable subjects, use reference labels consistently, write all six sections in order, and avoid introducing labels in later sections that were not established in `subject_definitions`. H3 Multishot Advance enforces those rules before sampling.

# Multishot Advance AI Scenario Director Guide

AI Scenario Director is an optional local-LLM authoring node. It turns a story
idea into structured, editable fields for Multishot Advance Prompt Builder. It
does not render video.

> [!IMPORTANT]
> AI Scenario Director is currently experimental and not yet feature-complete.
> Its output quality and structured-format reliability depend on the selected
> local models. Always review and, when necessary, edit the generated fields in
> Prompt Builder before rendering.

Last reviewed: 2026-08-29. Comes with absolutely NO warranty.

## How scenario generation works

```text
scenario + notes + optional references
    -> optional Picture/Video analysis
    -> structured scenario generation
    -> prompt_output
    -> Prompt Builder editable fields
    -> Sampler
```

The chat model creates subject definitions, identity-retention instructions,
global and visual style prompts, soundscape and music guidance, and a complete
multi-scene shot script. Prompt prose is always written in English. Spoken
dialogue keeps the selected language and uses H3 dialogue tags.

Each generated scene is an independent target clip separated by `---`. Camera
cuts inside one scene use `[Shot 1]`, `[Shot 2]`, and later shot markers.

## Quick start

1. Select `ollama`, `lmstudio`, or `llamacpp` as the backend.
2. Enter the exact installed instruction-model name in `chat_model`. Enter
   `auto` explicitly if installed-model discovery is preferred.
3. Describe the basic story, subjects, actions, environment, and desired result in
   `scenario`.
4. Set `scene_count` and `duration_per_scene`.
5. Add optional style, camera, dialogue, soundscape, or music notes.
6. Run the node and review `prompt_output`.

`scenario` is the main creative instruction. `scene_briefs` is optional and is
useful when every scene needs a specific action or composition. Supply one
brief per `---` block; its block count must equal `scene_count`.

## Optional references

Pictures and Videos can be analyzed before scenario generation when
`analyze_visual_references` is enabled. Enter an installed multimodal model in
`vision_model`, or enter `auto` explicitly. Disable visual analysis when only
manual reference notes are required.

Supported node limits are:

- up to 9 Pictures;
- up to 3 Videos;
- up to 3 Audios;
- up to 12 reference assets in total.

Describe each Picture's purpose directly in `scenario` or
`reference_image_notes`. For example:

```text
Picture 5 provides Subject 1's face, hair, skin, and distinctive identity.
Picture 1 provides only the requested body part or anatomical feature for Subject 1.
Picture 3 provides only Subject 1's pose.
Picture 2 provides only the environment and lighting.
Picture 4 provides only the visual style and colour palette.
```

Picture and Subject numbers are independent: Picture 5 may define Subject 1's
face while Picture 1 defines another requested anatomical feature. One Picture
may also have several purposes or target several visible entities. Describe them
in plain language, for example:

```text
In Picture 1, the woman on the left provides Subject 1's face.
In Picture 1, the woman on the right provides Subject 2's face.
Picture 1 also provides the environment and composition.
```

The described purpose may be identity, face, hair, skin, body shape, wardrobe,
distinctive features, any body part or anatomical feature, pose, expression,
gaze, gesture, movement, an object or animal, environment, composition, subject
placement, lighting, colour palette, visual style, texture, material, scale, or
any combination of these.

AI Scenario Director preserves these assignments in `subject_description`.
Only the declared properties may transfer; all other visible properties follow
the target scene or another explicit instruction. An unassigned connected Picture
is never silently assigned to Subject 1.

`reference_image_groups` remains as a legacy identity-only shorthand. For
example, `2,1` maps Pictures 1–2 to Subject 1 and Picture 3 to Subject 2.
`reference_image_role` sets the general identity, keyframe, or storyboard use.
Plain-language Picture instructions determine the finer purpose.

Audio waveform content is not transcribed by this node. Use the audio role and
audio notes to state whether an Audio is a voice-timbre, soundscape, or rhythm
reference.

## Dialogue and voice routing

AI Scenario Director keeps voice identity tied to Subject identity. A speaking
`<Subject 1>` uses `(S1)`, `<Subject 2>` uses `(S2)`, and the same mapping is
reused in every generated scene. If an Audio is a voice-timbre reference, name
its owner in `reference_audio_notes`, for example:

```text
<Audio 1>: voice-timbre reference for Subject 2.
```

Only the language tag and spoken words belong inside `<d>...</d>`. The speaker,
voice ID, delivery, and physical action remain outside it. The Director also
distinguishes three routes:

- visible speech: the named Subject speaks and performs the lip movement;
- in-scene off-camera speech: characters can hear it and may react;
- audience-only voiceover: visible mouths remain closed and characters do not
  react to it.

An Audio without an explicitly named speaker is not automatically assigned to
Subject 1. Silent scenarios do not gain invented dialogue or voiceover.

## Thinking

`thinking` is off by default. When enabled with Ollama, it is used only if the
selected model advertises native Thinking support. Unsupported or unverified
models safely continue without Thinking.

Thinking normally uses one scenario-generation call. A second non-thinking
call happens only when the Thinking response contains malformed structured
JSON and needs one automatic recovery attempt.

## Send the result to Prompt Builder

Connect the nodes as follows:

```text
AI Scenario Director.prompt_output
    -> Prompt Builder.external_prompt_input
```

The first run imports the generated block into Prompt Builder's editable fields
and stops downstream execution. Picture assignments are compiled into
`subject_definitions`. When using Prompt Builder without AI Scenario Director,
write each Picture's purpose directly in the relevant subject, retention, global,
style, sound, music, or shot text field. Review the imported fields, then run the
workflow again to continue to the Sampler.

The complete generated block can also be copied manually with the
`Copy complete prompt block` button.

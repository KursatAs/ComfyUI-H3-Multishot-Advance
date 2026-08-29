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

`reference_image_groups` maps Pictures to Subjects. For example, `2,1` maps
Pictures 1–2 to Subject 1 and Picture 3 to Subject 2. Reference roles and note
fields describe how each asset should influence the result.

Audio waveform content is not transcribed by this node. Use the audio role and
audio notes to state whether an Audio is a voice-timbre, soundscape, or rhythm
reference.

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

The first run imports the generated block into Prompt Builder's editable
fields and stops downstream execution. Review or edit the imported fields,
then run the workflow again to continue to the Sampler.

The complete generated block can also be copied manually with the
`Copy complete prompt block` button.

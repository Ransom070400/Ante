---
title: Ante
emoji: 🤖
colorFrom: purple
colorTo: gray
sdk: static
pinned: false
short_description: Ask it anything out loud. Its mind can run on 0G Compute.
tags:
  - reachy_mini
  - reachy_mini_python_app
---

# Ante

A Reachy Mini you can ask anything. You talk, it answers out loud, it knows the people who
asked to be remembered, and the model doing the thinking can run on the **0G Compute
Network**, a decentralised inference network, rather than in any one company's data centre.

Forked from the Reachy Mini conversation app. The conversation loop, tool system,
movement manager, personality system and the web UI's views are all inherited unchanged;
what is new here is the speech backend, and the shell and stylesheet those views mount
into.

> ### Two ways to run it
>
> **Installed from the app store, Ante works straight away** using the hosted Hugging Face
> speech service: what it hears is sent there to be understood and answered.
>
> **To run it on 0G instead, you need your own 0G account.** Set
> `HF_REALTIME_CONNECTION_MODE=local`, as `.env.example` does. Both its hearing and its
> thinking are then paid for **per request from your own 0G wallet**. Without a funded
> account Ante will hear you and then refuse to answer, with `insufficient balance`.
>
> For 0G you need three things:
>
> 1. The 0G CLI, logged in: `npm i -g @0glabs/0g-serving-broker && 0g-compute-cli login`
> 2. Funds moved from your wallet into the compute ledger: `0g-compute-cli deposit --amount 4`
> 3. A funded sub-account for **each** of the two providers in the table below:
>    `0g-compute-cli transfer-fund --provider <address> --amount 2 --service inference`
>
> Fund each provider with headroom, not the bare minimum — see
> [Installation](#installation) for why, and for the local speech-synthesis
> requirement on the Wireless robot.
>
> The trade is a real one: nobody can read your conversations off a provider's logs, and
> no company can switch the model out from under you. In exchange you top up a wallet
> and wait about thirteen seconds a turn.

## How it works

The conversation app is an OpenAI Realtime API client. Ante therefore does not modify
that loop at all: it ships a **local server that speaks the realtime protocol** and is
backed by 0G. Point the app at `ws://127.0.0.1:8765/v1/realtime` and everything else in
the app keeps working exactly as before.

The realtime API is speech-to-speech over one socket, while 0G exposes ordinary
request/response models, so the server reassembles the three stages behind that
interface:

```
antenna / voice ─> turn detection ─> 0G  openai/whisper-large-v3   (hearing)
                                              │
                                              v
                                     0G  glm-5.2                    (thinking)
                                              │
                          ┌───────────────────┴──────────────────┐
                          v                                      v
                  Piper, on the robot                     tool calls, run by
                     (speaking)                          the app's own tools
```

**Why speech synthesis is the one local stage.** The 0G network serves chat,
transcription, image and video models, but no speech synthesis provider at all. Piper is
the deployment choice because it targets Raspberry-Pi-class ARM hardware, which is what
the Wireless robot's CM4 is.

**Why hearing is offloaded.** The Wireless robot cannot run Whisper on its CM4, so
transcription goes to the network alongside the language model.

**Why the wallet never enters this app.** Requests to 0G must be signed and settled
on-chain. Rather than reimplement that, the server supervises
`0g-compute-cli inference serve`, which owns the key and exposes a plain
OpenAI-compatible endpoint on localhost. Nothing in this codebase touches a private key
or the single-use request headers that 0G integrations usually get wrong.

## Installation

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e .
cp .env.example .env
```

You also need the 0G CLI, logged in with a funded account:

```bash
npm install -g @0glabs/0g-serving-broker
0g-compute-cli login
0g-compute-cli get-account
```

Both providers need a funded sub-account. Ante uses:

| Stage | Model | Provider |
|---|---|---|
| Thinking | `glm-5.2` | `0x7DCFe6AEa70350C2090041524c9B4A9262DCe87D` |
| Hearing | `openai/whisper-large-v3` | `0x36aCffCEa3CCe07cAdd1740Ad992dB16Ab324517` |

A provider with an empty sub-account returns `insufficient balance` **at request time**,
even though its proxy starts and passes its health check — a healthy proxy is not proof
of funding. Providers report this inside the body of an HTTP 200 rather than as an error
status, so Ante inspects the body and surfaces the refusal as a realtime `error` event
with the remediation command, instead of letting it read as silence.

```bash
0g-compute-cli transfer-fund --provider <address> --amount 2 --service inference
```

**Fund above the minimum reserve, not at it.** The provider requires
`minimum reserve + unsettled fees`, and the reserve itself is a locked floor you cannot
spend from. Funding a sub-account with exactly 1.0 0G works for a single request, then
refuses everything afterwards with `required minimum is 1.003071 0G` — the reserve plus
the fee that first request just incurred. Give each provider at least 1 0G of headroom
on top of its reserve.

## Remembering people

Ante can recognise people by face and remember facts about them, using
[cheta](https://github.com/Ransom070400/cheta). Faces are recognised on the device: only
encrypted face signatures and memory text are stored, never photos, and nothing is
enrolled without the person agreeing out loud.

Ante says a recognised person's name at once, so a photo of them can trigger it too. Before
sharing facts it has saved about them, it asks them once to turn their head. The name, and those
facts once shared, are sent to whichever language model is configured so it can talk about them.

Several people can be in view at once. Ante then greets them together and does not guess who is
speaking, and it shares saved facts only with someone who is alone with it. The first time it meets
someone it has nothing saved about, it offers once to remember something.

cheta is installed with Ante, and downloads its two face models (39 MB) the first time it needs them.

The **People** page of Ante's app shows everyone it knows, what it remembers about them, and the general
notes it uses with everybody. Correct or delete anything there. Nobody has to turn their head for that:
**anyone on the same network who opens the app can read it**, so run Ante on a network you trust.
Other websites cannot connect to it.

Ante tells anyone who asks whether it knows a person, because the names of enrolled people are part of
its instructions. It is told never to share what it remembers about somebody else.

If it remembers "Birthday: 12 May" about someone, it wishes them a happy birthday when it sees them that
day. After waking up it turns its head to look for someone it knows.

The tools are `who_is_here`, `enroll_person`, `remember_about_person` and
`forget_person`, enabled in every bundled profile; add them to a custom profile's
`default_tools` to use them there. Data lives in `people/` next to the app's
memory file. Recognition is by face only, because the conversation loop owns the
microphone, and it needs the camera (`--no-camera` disables it).

## Reminders and messages

"Reachy, remind me to text my boss at six" is said out loud at that time. "Tell Dave that dinner is
ready" is passed on the next time it sees Dave, who must be enrolled; anyone nearby hears it. Both are
listed on the People page, survive a restart, and wait in `errands.v1.json` next to the memory file.

A sleeping robot needs the watcher from [below](#waking-it-by-rubbing-its-head) to wake up for a
reminder. Without it, the reminder is said late, the next time Ante runs.

The robot's own clock runs on UTC. Ante takes the time zone from the first browser that opens its app,
so open it once before asking for a reminder at a clock time.

The tools are `set_reminder`, `list_reminders`, `cancel_reminder` and `leave_message`.

## Getting its attention

Say "Reachy" to start talking to it. It then keeps listening, without its name, until nobody has said
anything for 15 seconds. If someone it knows is alone in front of it and looking at it, they do not
need to say its name at all. Anything else it overhears goes unanswered and is dropped from the
conversation, although the speech service still has to hear it to tell. Set
`ANTE_ONLY_WHEN_ADDRESSED=false` to have it answer everything. On 0G, use `--push-to-talk` instead.

After 15 minutes without a conversation it goes to sleep, which turns the camera and microphone off.
Change that under **Everyday controls** on the settings page, along with the volume and quiet hours, when
it greets nobody and keeps messages for later. Reminders are still said.

## Choosing its language

Open Ante's settings page and pick a language under **Language**: English, French, German, Italian,
Portuguese or Spanish. Ante then listens for that language and answers in it, with every personality,
until you ask it to switch. The choice is remembered. On 0G, restart Ante to apply it, and set
`ANTE_PIPER_VOICE` to a voice for that language.

## Waking it by rubbing its head

On the Wireless robot, one command makes Ante the startup app, so that pushing an antenna wakes the
robot and starts it, and installs a small watcher that does the same when you rub its head or a reminder is due:

```bash
scripts/head_rub_wake/install.sh            # or install.sh <robot-address>
```

Ante waits for your hand to move away before it lifts its head, because a blocked motor shuts itself
off until the robot is restarted. Remove the watcher with `sudo systemctl disable --now head-rub-wake`.

## Running

Start the 0G backend first, then the app:

```bash
ante-0g-server            # add --push-to-talk for the antenna trigger
ante                      # in a second terminal
```

| Flag | Purpose |
|---|---|
| `--push-to-talk` | Listen only while an antenna is held, instead of always-on voice detection |
| `--daemon-url` | Robot daemon, for reading the antenna. Wireless: `http://reachy-mini.local:8000` |
| `--language` | Transcription language code (default `en`) |
| `--port` | Realtime port (default 8765; must match `HF_REALTIME_WS_URL`) |

### The antenna as a button

The antennas are motors, so their measured position doubles as a button: push one and
the reading moves away from where the robot is holding it. With `--push-to-talk`, that
gesture opens the microphone.

On the Wireless robot this is deliberately cheaper than the alternatives. A wake word
would run a model continuously on the CM4 through every second of silence, and it can be
set off by a television in the background. Reading one REST value cannot.

## Configuration

| Variable | Meaning |
|---|---|
| `HF_REALTIME_CONNECTION_MODE` | `local` uses the 0G backend. `deployed`, the default without a `.env`, uses the hosted Hugging Face speech service |
| `HF_REALTIME_WS_URL` | Where `ante-0g-server` is listening |
| `REACHY_MINI_CUSTOM_PROFILE` | Ante's personality, from `profiles/` |
| `ANTE_GREET_PEOPLE` | Recognise enrolled people in the background (default `true`). It greets them by name when they walk up or come back after 30 seconds, or uses their name in its next reply when a conversation is under way. Face recognition only runs once somebody is enrolled |
| `ANTE_ONLY_WHEN_ADDRESSED` | Answer only when spoken to (default `true`). Has no effect on the 0G backend |
| `ANTE_QUIET_HOURS` | When not to greet anyone or pass on messages, such as `22:00-07:00` (default `off`) |
| `ANTE_TIMEZONE` | Where the robot is, such as `Africa/Lagos`. Set by the first browser that opens the app |
| `REACHY_MINI_APP_TIMEOUT_MINUTES` | Go to sleep after this many minutes without a conversation (default 15, `0` never) |
| `ANTE_PIPER_VOICE` | Piper `.onnx` voice file. Without it, the server falls back to macOS `say` for laptop development |

## Known characteristics

- **A turn takes about thirteen seconds end to end**, measured from the moment you stop
  speaking to the moment Ante starts. It splits roughly 5 s for transcription and 8 s for
  the reply. This is the providers' fixed round-trip rather than generation speed:
  time-to-first-token and total time are within 0.1 s of each other, so a response
  arrives in one burst and streaming buys nothing. The two calls are inherently serial,
  since there is nothing to think about until the audio has been transcribed.
  Ante's personality is written for short answers partly for this reason.
- **`glm-5.2` is a reasoning model.** Ante sends `enable_thinking: false`, without which
  roughly a hundred tokens and several seconds go to hidden reasoning every turn.
- **Not every provider honours that flag.** `MiniMax-M3` ignores it and streams raw
  `<think>` blocks in the content field, which the robot would read aloud, so reasoning
  is stripped before synthesis regardless of provider.

## Development

```bash
ruff check . --fix && ruff format . && mypy --pretty --show-error-codes && pytest tests/ -v
```

The 0G backend's tests live in `tests/zerog/`. The important one is
`test_live_protocol.py`: it drives the server with the real OpenAI realtime client, so if
the client library changes its event schemas, that test fails rather than the robot
failing mid-conversation.

## Customising

- Personality: `profiles/_ante_locked_profile/profile.md`
- Tools: one file per tool under `src/ante/tools/`
- Landing page: `index.html`
- App UI: `src/ante/static/` — `index.html` is the shell, `style.css` the design system,
  and `js/views/` the talk, personality, people, tools and settings views

The original conversation-app README is in `README_OLD.md`.

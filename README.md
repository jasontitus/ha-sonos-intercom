# Sonos Family Intercom for Home Assistant

[![Validate Marketplace & Hassfest](https://github.com/jasontitus/ha-sonos-intercom/actions/workflows/validate.yaml/badge.svg)](https://github.com/jasontitus/ha-sonos-intercom/actions/workflows/validate.yaml)
[![Tests](https://github.com/jasontitus/ha-sonos-intercom/actions/workflows/tests.yaml/badge.svg)](https://github.com/jasontitus/ha-sonos-intercom/actions/workflows/tests.yaml)

Turn your **Sonos** speakers into a family-friendly room intercom inside **Home Assistant** — complete with an automatically registered **Lovelace Dashboard Card**, **Push-to-Talk voice clips**, **Text-to-Speech & one-tap family presets**, **warm synthesized chimes**, **smart music ducking/restore**, and **Kid Quick-Reply** buttons.

![Sonos Family Intercom Card Preview](docs/intercom-card-preview.svg)

---

## Features

- **Bundled Lovelace Dashboard Card (Zero Manual Resource Setup)**
  Installing the integration automatically serves and registers `<sonos-intercom-card>` in Home Assistant's visual card picker — works out of the box in desktop browsers, wall tablets, and the Home Assistant iOS/Android Companion App.
- **Push-to-Talk Voice Broadcasts**
  Hold (walkie-talkie style) or tap to record your actual voice. Audio is encoded directly in the browser to universal **16-bit 24 kHz mono PCM WAV** (playable on every Sonos speaker without FFmpeg codec headaches), normalized for phone microphones, and stitched seamlessly behind a wake-up lead-in and optional chime in a single stream so the first word is never clipped.
- **Text-to-Speech & Customizable Family Presets**
  Works with **any** Home Assistant TTS engine (`tts.piper`, `tts.home_assistant_cloud` / Nabu Casa, `tts.google_translate_en_com`, OpenAI TTS, ElevenLabs, or legacy `tts.*_say`). Ships with six family presets (*Dinner's Ready*, *Time for School*, *Bedtime in 10m*, *Come Downstairs*, *Homework Check*, *5m Screen Warning*) editable directly in the integration options UI.
- **Smart Audio Ducking & Legacy Snapshot/Restore**
  - **Smart Audio Ducking Overlay (`announce`, default):** Uses Sonos S2 native `announce: true` + `extra.volume` to gently duck whatever music/podcast your kids are listening to and automatically bring the volume back up afterward without breaking Spotify or queue state.
  - **Snapshot & Restore (`snapshot_restore`):** Uses `sonos.snapshot` → `volume_set` → exact WAV duration wait → `sonos.restore` for older Sonos S1 speakers or synchronized multi-room groups.
- **Safety Volume Cap & Pure-Python Chimes**
  Enforces a configurable maximum announcement volume cap (default `75%`) so nobody accidentally blasts a sleeping kid's room at `100%`. Includes three synthesized harmonic chimes (*Gentle Two-Note*, *Classic Ding-Dong*, *Rising Dinner Triad*) or *No Chime* — zero external MP3 downloads or internet access required.
- **Kid Quick-Reply / Acknowledgment Mode**
  Place the card in **Kid's Room Reply Pad** mode on a kid's tablet/phone (or trigger `sonos_intercom.kid_reply` from a bedside Zigbee/Matter smart button!) so kids can tap **🏃 On my way!**, **👍 Okay, got it!**, **⏳ Give me 2 mins**, or **🙋 Come to my room?** — sending an instant mobile push notification to parents' phones, updating `sensor.sonos_intercom_last_reply`, and optionally speaking the reply on the kitchen/parent Sonos speaker.

---

## Prerequisites

1. **Home Assistant Sonos Integration** configured with your Sonos speakers (`media_player.*`).
   - In the Sonos mobile app, ensure **Account → Privacy and Security → UPnP** is enabled.
   - Sonos speakers must be able to reach your Home Assistant local IP (`Settings → System → Network → Home Assistant URL` set to **Automatic** is recommended).
2. At least one **Text-to-Speech (TTS)** integration enabled in Home Assistant (e.g., local **Piper**, **Home Assistant Cloud**, or **Google Translate TTS**).
3. *(For Push-to-Talk microphone access in browsers)* Modern browsers require **HTTPS** (e.g., Home Assistant Companion App, Nabu Casa URL, local reverse proxy, or `localhost`) to grant `navigator.mediaDevices.getUserMedia` microphone access. Text-to-Speech and presets work over both HTTP and HTTPS.

---

## Installation

### Option A: Home Assistant Marketplace (Home Assistant 2026.11 and newer)

1. In Home Assistant, go to **Settings → Marketplace**.
2. Open the top-right menu (`⋮`) and select **Add from link**.
3. Paste `https://github.com/jasontitus/ha-sonos-intercom` and install **Sonos Intercom**.
4. Go to **Settings → Devices & services → Add Integration**, search for **Sonos Intercom**, and complete setup.

### Option B: HACS (Home Assistant 2026.10 and earlier)

1. Open **HACS → Integrations** in Home Assistant.
2. Open the top-right menu (`⋮`) → **Custom repositories**.
3. Enter `https://github.com/jasontitus/ha-sonos-intercom` with category **Integration** and click **Add**.
4. Find **Sonos Intercom** in HACS, click **Download**, and restart Home Assistant.
5. Go to **Settings → Devices & services → Add Integration** and add **Sonos Intercom**.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=sonos_intercom)

### Option C: Manual Installation

1. Copy the `custom_components/sonos_intercom` directory into your Home Assistant `<config>/custom_components/sonos_intercom` folder.
2. Restart Home Assistant.
3. Add **Sonos Intercom** under **Settings → Devices & services → Add Integration**.

---

## Adding the Dashboard Card

No manual Lovelace resource URL is required — the integration automatically loads the card bundle.

1. Open any Home Assistant dashboard → **Edit** (pencil icon) → **Add Card**.
2. Search for **Sonos Family Intercom**.
3. Choose the **Card Mode** in the visual editor:
   - **Parent Intercom Console** (`mode: parent`) — room selector, Push-to-Talk microphone button, family presets, custom TTS input, volume/chime controls, and live kid reply banner.
   - **Kid's Room Reply Pad** (`mode: kid`) — displays the latest parent intercom announcement and large one-tap reply buttons for a kid's room tablet or Companion App view.
   - **Combined Tabs** (`mode: both`) — tabbed switcher with both views in a single card.

### Example Card YAML

```yaml
# Parent Intercom Console
type: custom:sonos-intercom-card
title: Family Intercom
mode: parent
show_now_playing: true
```

```yaml
# Kid's Room Reply Pad (e.g., on Emma's room dashboard)
type: custom:sonos-intercom-card
mode: kid
kid_room_name: "Emma's Room"
```

---

## Entities Created

| Entity | Type | Description |
| :--- | :--- | :--- |
| `sensor.sonos_intercom_last_announcement` | Sensor | Most recent TTS or voice announcement (`targets`, `volume`, `mode`, `history` attributes) |
| `sensor.sonos_intercom_last_kid_reply` | Sensor | Most recent reply from a kid's room (`room`, `message`, `timestamp` attributes) |
| `number.sonos_intercom_announcement_volume` | Number | Default announcement volume slider (`1%` up to your configured safety cap) |
| `select.sonos_intercom_announcement_chime` | Select | Default pre-announcement chime (`gentle`, `doorbell`, `dinner_bell`, `none`) |

---

## Actions (Services) & Automation Ideas

### 1. Announce a TTS Message (`sonos_intercom.announce`)

```yaml
action: sonos_intercom.announce
data:
  message: "Dinner is ready! Come on downstairs."
  targets:
    - media_player.emmas_room
    - media_player.leos_room
  volume: 45
  chime_style: dinner_bell
```

### 2. Bedside Smart Button Quick-Reply (No Screen Needed in Kid's Room!)

Got a Zigbee/Matter smart button (like an IKEA SOMRIG/RODRET or Aqara button) in a kid's room? Single-press sends **"On my way!"** and double-press sends **"Need 2 minutes!"** straight to your phone and intercom card:

```yaml
automation:
  - alias: "Emma Smart Button Intercom Reply"
    triggers:
      - trigger: state
        entity_id: event.emma_desk_button
    actions:
      - action: sonos_intercom.kid_reply
        data:
          room: "Emma's Room"
          message: "On my way!"
          announce_on_parent_speakers: true
```

### 3. "Headphones Mode" — Flash Kids' Room Smart Light on Intercom Call

If your kids wear noise-canceling gaming headphones, trigger a gentle light flash whenever `sonos_intercom_event` fires for their room:

```yaml
automation:
  - alias: "Flash Leo Desk Lamp on Intercom Announcement"
    triggers:
      - trigger: event
        event_type: sonos_intercom_event
        event_data:
          type: announcement
    conditions:
      - condition: template
        value_template: "{{ 'media_player.leos_room' in trigger.event.data.targets }}"
    actions:
      - action: light.turn_on
        target:
          entity_id: light.leo_desk_lamp
        data:
          flash: short
```

---

## Removal

1. Go to **Settings → Devices & services → Sonos Intercom**, open the `⋮` menu, and select **Delete**.
2. Uninstall **Sonos Intercom** from **Settings → Marketplace** (HA 2026.11+) or **HACS → Integrations** (HA 2026.10 and older), or delete `<config>/custom_components/sonos_intercom`.
3. Restart Home Assistant.

---

## License

MIT © Jason Titus

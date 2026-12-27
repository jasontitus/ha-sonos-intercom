/**
 * Sonos Family Intercom — Custom Home Assistant Lovelace Card
 * Bundled automatically by the `sonos_intercom` custom integration.
 *
 * Features:
 * - Room multi-selector with live Sonos playback status ("Idle" / "Playing")
 * - Push-to-Talk voice recording (encodes 16-bit 24kHz mono WAV directly in browser)
 * - One-tap family preset buttons & custom Text-to-Speech input
 * - Volume slider (respecting configured safety cap) & chime style selector
 * - Live Kid Quick-Reply banner + dedicated Kid's Room Reply Pad mode
 * - Visual Lovelace Card Editor & Sections grid layout support
 */

const CARD_VERSION = "1.0.0";
const TARGET_WAV_RATE = 24000;

const FALLBACK_PRESETS = [
  {
    id: "dinner",
    label: "Dinner's Ready",
    icon: "🍽️",
    message: "Dinner is ready! Please wash your hands and come to the table.",
  },
  {
    id: "school",
    label: "Time for School",
    icon: "🎒",
    message: "Time to get shoes and backpacks on for school!",
  },
  {
    id: "bedtime",
    label: "Bedtime in 10m",
    icon: "🌙",
    message: "Bedtime in ten minutes. Time to wrap up and brush your teeth!",
  },
  {
    id: "downstairs",
    label: "Come Downstairs",
    icon: "👋",
    message: "Could you come downstairs for a moment, please?",
  },
  {
    id: "homework",
    label: "Homework Check",
    icon: "📚",
    message: "Quick homework check-in! Let us know if you need any help.",
  },
  {
    id: "screentime",
    label: "5m Screen Warning",
    icon: "🎮",
    message: "Five-minute warning on screen time! Please find a good stopping point.",
  },
];

const FALLBACK_KID_REPLIES = [
  { id: "omw", label: "On my way!", icon: "🏃", message: "On my way!" },
  { id: "ok", label: "Okay, got it!", icon: "👍", message: "Okay, got it!" },
  {
    id: "two_min",
    label: "Give me 2 mins",
    icon: "⏳",
    message: "Almost done, give me two minutes!",
  },
  {
    id: "help",
    label: "Come to my room?",
    icon: "🙋",
    message: "Could you come to my room for a second?",
  },
];

const CHIME_LABELS = {
  gentle: "🔔 Gentle Chime",
  doorbell: "🚪 Ding-Dong",
  dinner_bell: "🍽️ Dinner Triad",
  none: "🔕 No Chime",
};

/**
 * Encode mono Float32Array PCM samples into a 16-bit RIFF WAVE Blob at dstRate.
 */
function encodeMonoWavBlob(floatSamples, srcRate, dstRate = TARGET_WAV_RATE) {
  let samples = floatSamples;
  if (srcRate !== dstRate && floatSamples.length > 1) {
    const ratio = srcRate / dstRate;
    const outLen = Math.max(1, Math.round(floatSamples.length / ratio));
    const resampled = new Float32Array(outLen);
    const lastIdx = floatSamples.length - 1;
    for (let i = 0; i < outLen; i++) {
      const pos = i * ratio;
      const i0 = Math.floor(pos);
      if (i0 >= lastIdx) {
        resampled[i] = floatSamples[lastIdx];
      } else {
        const frac = pos - i0;
        resampled[i] =
          floatSamples[i0] * (1 - frac) + floatSamples[i0 + 1] * frac;
      }
    }
    samples = resampled;
  }

  const dataBytes = samples.length * 2;
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);

  const writeAscii = (offset, str) => {
    for (let i = 0; i < str.length; i++) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  writeAscii(0, "RIFF");
  view.setUint32(4, 36 + dataBytes, true);
  writeAscii(8, "WAVE");
  writeAscii(12, "fmt ");
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // PCM format = 1
  view.setUint16(22, 1, true); // Mono = 1 channel
  view.setUint32(24, dstRate, true);
  view.setUint32(28, dstRate * 2, true); // byte rate
  view.setUint16(32, 2, true); // block align
  view.setUint16(34, 16, true); // bits per sample
  writeAscii(36, "data");
  view.setUint32(40, dataBytes, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    offset += 2;
  }

  return new Blob([buffer], { type: "audio/wav" });
}

function formatRelativeTime(isoString) {
  if (!isoString) return "";
  const ts = Date.parse(isoString);
  if (Number.isNaN(ts)) return "";
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 10) return "just now";
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return new Date(ts).toLocaleDateString();
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

class SonosIntercomCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("sonos-intercom-card-editor");
  }

  static getStubConfig() {
    return {
      title: "Family Intercom",
      mode: "parent",
      show_now_playing: true,
    };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._config = {};
    this._backendState = null;
    this._fetchingState = false;
    this._eventUnsub = null;

    this._activeTab = "parent";
    this._selectedSpeakers = new Set();
    this._initializedSelection = false;
    this._volume = 40;
    this._maxVolume = 75;
    this._chimeStyle = "gentle";
    this._statusToast = null;
    this._toastTimer = null;
    this._busy = false;

    // Push-to-Talk recording state
    this._isRecording = false;
    this._recordLocked = false;
    this._recordStartMs = 0;
    this._recordTickTimer = null;
    this._micLevel = 0;
    this._audioCtx = null;
    this._mediaStream = null;
    this._sourceNode = null;
    this._processorNode = null;
    this._pcmChunks = [];
    this._captureRate = 48000;

    this._domBuilt = false;
  }

  connectedCallback() {
    this._subscribeBackendEvents();
  }

  disconnectedCallback() {
    this._stopRecordingCleanup();
    if (this._eventUnsub) {
      try {
        this._eventUnsub();
      } catch (_err) {
        // ignore unsubscribe errors on detach
      }
      this._eventUnsub = null;
    }
  }

  setConfig(config) {
    if (!config) {
      throw new Error("Invalid Sonos Intercom card configuration");
    }
    this._config = {
      title: "Family Intercom",
      mode: "parent",
      kid_room_name: "Kids' Room",
      show_now_playing: true,
      ...config,
    };
    this._activeTab =
      this._config.mode === "kid" ? "kid" : "parent";

    if (typeof this._config.default_volume === "number") {
      this._volume = this._config.default_volume;
    }
    if (Array.isArray(this._config.speakers) && this._config.speakers.length) {
      this._selectedSpeakers = new Set(this._config.speakers);
      this._initializedSelection = true;
    }

    this._domBuilt = false;
    this._renderFull();
  }

  set hass(hass) {
    const firstConnect = !this._hass && hass;
    this._hass = hass;

    if (firstConnect) {
      this._fetchBackendState();
      this._subscribeBackendEvents();
    }

    if (!this._domBuilt) {
      this._renderFull();
    } else {
      this._updateDynamicRegions();
    }
  }

  getCardSize() {
    return this._activeTab === "kid" ? 4 : 6;
  }

  getGridOptions() {
    return {
      columns: 12,
      min_columns: 6,
      rows: this._activeTab === "kid" ? 4 : 6,
      min_rows: 3,
    };
  }

  async _subscribeBackendEvents() {
    if (!this._hass?.connection || this._eventUnsub) return;
    try {
      this._eventUnsub = await this._hass.connection.subscribeEvents(
        () => {
          this._fetchBackendState();
        },
        "sonos_intercom_event"
      );
    } catch (_err) {
      // Non-fatal if user lacks event subscription privileges
    }
  }

  async _fetchBackendState() {
    if (!this._hass || this._fetchingState) return;
    this._fetchingState = true;
    try {
      const state = await this._hass.callWS({
        type: "sonos_intercom/get_state",
      });
      this._backendState = state;
      if (typeof state.max_volume === "number") {
        this._maxVolume = state.max_volume;
      }
      if (
        typeof this._config.default_volume !== "number" &&
        typeof state.default_volume === "number"
      ) {
        this._volume = Math.min(this._maxVolume, state.default_volume);
      } else {
        this._volume = Math.min(this._maxVolume, this._volume);
      }
      if (state.chime_style) {
        this._chimeStyle = state.chime_style;
      }
      if (!this._initializedSelection) {
        const speakers = this._getAvailableSpeakers();
        this._selectedSpeakers = new Set(speakers);
        this._initializedSelection = speakers.length > 0;
      }
      this._renderFull();
    } catch (_err) {
      // Fallback gracefully if integration entry hasn't been added yet
      this._updateDynamicRegions();
    } finally {
      this._fetchingState = false;
    }
  }

  _getAvailableSpeakers() {
    if (Array.isArray(this._config.speakers) && this._config.speakers.length) {
      return this._config.speakers;
    }
    if (
      Array.isArray(this._backendState?.kid_speakers) &&
      this._backendState.kid_speakers.length
    ) {
      return this._backendState.kid_speakers;
    }
    // Auto-discover media_player entities if none configured yet
    if (this._hass?.states) {
      return Object.keys(this._hass.states)
        .filter((eid) => eid.startsWith("media_player."))
        .slice(0, 8);
    }
    return [];
  }

  _getPresets() {
    if (Array.isArray(this._config.presets) && this._config.presets.length) {
      return this._config.presets;
    }
    if (
      Array.isArray(this._backendState?.presets) &&
      this._backendState.presets.length
    ) {
      return this._backendState.presets;
    }
    return FALLBACK_PRESETS;
  }

  _getKidReplies() {
    if (
      Array.isArray(this._config.kid_replies) &&
      this._config.kid_replies.length
    ) {
      return this._config.kid_replies;
    }
    if (
      Array.isArray(this._backendState?.kid_replies) &&
      this._backendState.kid_replies.length
    ) {
      return this._backendState.kid_replies;
    }
    return FALLBACK_KID_REPLIES;
  }

  _showToast(text, kind = "ok") {
    this._statusToast = { text, kind };
    if (this._toastTimer) clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      this._statusToast = null;
      this._updateToastBanner();
    }, 4200);
    this._updateToastBanner();
  }

  _speakerFriendlyName(entityId) {
    const stateObj = this._hass?.states?.[entityId];
    if (stateObj?.attributes?.friendly_name) {
      return stateObj.attributes.friendly_name;
    }
    return entityId
      .replace(/^media_player\./, "")
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }

  _speakerStatusText(entityId) {
    if (!this._config.show_now_playing) return "";
    const stateObj = this._hass?.states?.[entityId];
    if (!stateObj) return "Offline";
    if (stateObj.state === "playing") {
      const title = stateObj.attributes?.media_title;
      return title ? `🎵 ${title}` : "🎵 Playing";
    }
    if (stateObj.state === "paused" || stateObj.state === "idle" || stateObj.state === "standby") {
      return "Idle";
    }
    return stateObj.state;
  }

  async _sendTtsMessage(messageText) {
    const clean = (messageText || "").trim();
    if (!clean || !this._hass || this._busy) return;

    const targets = Array.from(this._selectedSpeakers);
    if (!targets.length) {
      this._showToast("Select at least one room speaker first.", "warn");
      return;
    }

    this._busy = true;
    this._updateBusyState();
    try {
      await this._hass.callService("sonos_intercom", "announce", {
        message: clean,
        targets,
        volume: this._volume,
        chime_style: this._chimeStyle,
        sender: this._config.title || "Parent Intercom",
      });
      const roomCount = targets.length;
      this._showToast(
        `Announced to ${roomCount} ${roomCount === 1 ? "room" : "rooms"}`,
        "ok"
      );
      const inputEl = this.shadowRoot.querySelector("#custom-tts-input");
      if (inputEl && inputEl.value.trim() === clean) {
        inputEl.value = "";
      }
    } catch (err) {
      this._showToast(
        `Announcement failed: ${err?.message || "check Sonos Intercom setup"}`,
        "error"
      );
    } finally {
      this._busy = false;
      this._updateBusyState();
    }
  }

  async _sendKidReply(messageText) {
    const clean = (messageText || "").trim();
    if (!clean || !this._hass || this._busy) return;

    this._busy = true;
    this._updateBusyState();
    const room = this._config.kid_room_name || "Kids' Room";
    try {
      await this._hass.callService("sonos_intercom", "kid_reply", {
        room,
        message: clean,
      });
      this._showToast(`Sent "${clean}" to parents!`, "ok");
      const inputEl = this.shadowRoot.querySelector("#kid-custom-input");
      if (inputEl && inputEl.value.trim() === clean) {
        inputEl.value = "";
      }
    } catch (err) {
      this._showToast(
        `Could not send reply: ${err?.message || "error"}`,
        "error"
      );
    } finally {
      this._busy = false;
      this._updateBusyState();
    }
  }

  async _startRecording(fromPointerDown = false) {
    if (this._isRecording || this._busy) return;
    const targets = Array.from(this._selectedSpeakers);
    if (!targets.length) {
      this._showToast("Select at least one room speaker first.", "warn");
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      this._showToast(
        "Microphone access requires HTTPS or Home Assistant Companion App.",
        "error"
      );
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
      const audioCtx = new AudioContextCtor();
      if (audioCtx.state === "suspended") {
        await audioCtx.resume();
      }

      const source = audioCtx.createMediaStreamSource(stream);
      const processor = audioCtx.createScriptProcessor(4096, 1, 1);
      this._pcmChunks = [];
      this._captureRate = audioCtx.sampleRate || 48000;

      processor.onaudioprocess = (event) => {
        if (!this._isRecording) return;
        const input = event.inputBuffer.getChannelData(0);
        const copy = new Float32Array(input.length);
        copy.set(input);
        this._pcmChunks.push(copy);

        let sumSq = 0;
        for (let i = 0; i < input.length; i += 4) {
          sumSq += input[i] * input[i];
        }
        const rms = Math.sqrt(sumSq / Math.max(1, input.length / 4));
        this._micLevel = Math.min(1, rms * 4.5);
        this._updateRecordingMeter();
      };

      // Route through muted gain node so mic doesn't echo locally
      const zeroGain = audioCtx.createGain();
      zeroGain.gain.value = 0;
      source.connect(processor);
      processor.connect(zeroGain);
      zeroGain.connect(audioCtx.destination);

      this._mediaStream = stream;
      this._audioCtx = audioCtx;
      this._sourceNode = source;
      this._processorNode = processor;
      this._isRecording = true;
      this._recordLocked = !fromPointerDown;
      this._recordStartMs = Date.now();

      this._recordTickTimer = setInterval(() => {
        const elapsedSec = (Date.now() - this._recordStartMs) / 1000;
        if (elapsedSec >= 45) {
          this._finishAndSendRecording();
        } else {
          this._updateRecordingMeter();
        }
      }, 150);

      this._updatePttUi();
    } catch (err) {
      this._stopRecordingCleanup();
      this._showToast(
        `Microphone permission denied or unavailable (${err?.name || "error"}).`,
        "error"
      );
    }
  }

  _handlePttPointerUp() {
    if (!this._isRecording || this._recordLocked) return;
    const heldMs = Date.now() - this._recordStartMs;
    if (heldMs >= 550) {
      // Walkie-talkie press-and-hold gesture completed -> broadcast immediately
      this._finishAndSendRecording();
    } else {
      // Quick tap -> lock recording open so user can tap "Send" or "Cancel"
      this._recordLocked = true;
      this._updatePttUi();
    }
  }

  _cancelRecording() {
    this._stopRecordingCleanup();
    this._updatePttUi();
    this._showToast("Voice clip canceled.", "warn");
  }

  async _finishAndSendRecording() {
    if (!this._isRecording) return;
    const chunks = this._pcmChunks.slice();
    const srcRate = this._captureRate;
    this._stopRecordingCleanup();
    this._updatePttUi();

    const totalLen = chunks.reduce((acc, arr) => acc + arr.length, 0);
    if (totalLen < srcRate * 0.25) {
      this._showToast("Recording was too short — hold while speaking.", "warn");
      return;
    }

    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (const chunk of chunks) {
      merged.set(chunk, offset);
      offset += chunk.length;
    }

    const wavBlob = encodeMonoWavBlob(merged, srcRate, TARGET_WAV_RATE);
    const targets = Array.from(this._selectedSpeakers);

    this._busy = true;
    this._updateBusyState();
    try {
      const uploadUrl = `/api/sonos_intercom/upload_clip?chime=${encodeURIComponent(
        this._chimeStyle
      )}`;
      const resp = await this._hass.fetchWithAuth(uploadUrl, {
        method: "POST",
        headers: { "Content-Type": "audio/wav" },
        body: wavBlob,
      });
      if (!resp.ok) {
        const errBody = await resp.text();
        throw new Error(errBody || `HTTP ${resp.status}`);
      }
      const data = await resp.json();
      await this._hass.callService("sonos_intercom", "play_clip", {
        clip_token: data.token,
        targets,
        volume: this._volume,
        sender: this._config.title || "Voice Intercom",
      });
      this._showToast(
        `Broadcast ${data.duration}s voice clip to ${targets.length} ${
          targets.length === 1 ? "room" : "rooms"
        }!`,
        "ok"
      );
    } catch (err) {
      this._showToast(
        `Voice broadcast failed: ${err?.message || "upload error"}`,
        "error"
      );
    } finally {
      this._busy = false;
      this._updateBusyState();
    }
  }

  _stopRecordingCleanup() {
    this._isRecording = false;
    this._recordLocked = false;
    this._micLevel = 0;
    if (this._recordTickTimer) {
      clearInterval(this._recordTickTimer);
      this._recordTickTimer = null;
    }
    if (this._processorNode) {
      try {
        this._processorNode.disconnect();
      } catch (_e) {}
      this._processorNode = null;
    }
    if (this._sourceNode) {
      try {
        this._sourceNode.disconnect();
      } catch (_e) {}
      this._sourceNode = null;
    }
    if (this._mediaStream) {
      for (const track of this._mediaStream.getTracks()) {
        track.stop();
      }
      this._mediaStream = null;
    }
    if (this._audioCtx) {
      try {
        this._audioCtx.close();
      } catch (_e) {}
      this._audioCtx = null;
    }
    this._pcmChunks = [];
  }

  _toggleSpeaker(entityId) {
    if (this._selectedSpeakers.has(entityId)) {
      this._selectedSpeakers.delete(entityId);
    } else {
      this._selectedSpeakers.add(entityId);
    }
    this._updateRoomChips();
  }

  _toggleAllSpeakers() {
    const all = this._getAvailableSpeakers();
    if (this._selectedSpeakers.size === all.length) {
      this._selectedSpeakers.clear();
    } else {
      this._selectedSpeakers = new Set(all);
    }
    this._updateRoomChips();
  }

  _updateToastBanner() {
    const el = this.shadowRoot?.querySelector("#toast-banner");
    if (!el) return;
    if (!this._statusToast) {
      el.className = "toast hidden";
      el.textContent = "";
      return;
    }
    el.className = `toast toast-${this._statusToast.kind}`;
    el.textContent = this._statusToast.text;
  }

  _updateBusyState() {
    const root = this.shadowRoot?.querySelector(".card-wrap");
    if (!root) return;
    root.classList.toggle("is-busy", this._busy);
  }

  _updateRecordingMeter() {
    const timerEl = this.shadowRoot?.querySelector("#ptt-timer");
    const barEl = this.shadowRoot?.querySelector("#ptt-level-fill");
    if (timerEl && this._isRecording) {
      const secs = ((Date.now() - this._recordStartMs) / 1000).toFixed(1);
      timerEl.textContent = `${secs}s`;
    }
    if (barEl) {
      barEl.style.width = `${Math.round(this._micLevel * 100)}%`;
    }
  }

  _updatePttUi() {
    const idleBox = this.shadowRoot?.querySelector("#ptt-idle-box");
    const activeBox = this.shadowRoot?.querySelector("#ptt-active-box");
    const hintEl = this.shadowRoot?.querySelector("#ptt-active-hint");
    if (!idleBox || !activeBox) return;
    idleBox.classList.toggle("hidden", this._isRecording);
    activeBox.classList.toggle("hidden", !this._isRecording);
    if (hintEl) {
      hintEl.textContent = this._recordLocked
        ? "Recording voice clip..."
        : "Release button to broadcast immediately";
    }
  }

  _updateRoomChips() {
    const speakers = this._getAvailableSpeakers();
    const chips = this.shadowRoot?.querySelectorAll(".room-chip[data-entity]");
    chips?.forEach((chip) => {
      const eid = chip.getAttribute("data-entity");
      const selected = this._selectedSpeakers.has(eid);
      chip.classList.toggle("selected", selected);
      chip.setAttribute("aria-pressed", String(selected));
      const statusSpan = chip.querySelector(".room-sub");
      if (statusSpan) {
        statusSpan.textContent = this._speakerStatusText(eid);
      }
    });

    const allBtn = this.shadowRoot?.querySelector("#toggle-all-btn");
    if (allBtn) {
      const allSelected =
        speakers.length > 0 && this._selectedSpeakers.size === speakers.length;
      allBtn.textContent = allSelected ? "Clear All" : "All Rooms";
      allBtn.classList.toggle("active", allSelected);
    }
  }

  _updateDynamicRegions() {
    this._updateRoomChips();

    // Latest Kid Reply banner on Parent Console
    const replyBanner = this.shadowRoot?.querySelector("#latest-reply-banner");
    const reply = this._backendState?.last_reply;
    if (replyBanner) {
      if (reply?.message) {
        replyBanner.classList.remove("hidden");
        const rel = formatRelativeTime(reply.timestamp);
        replyBanner.innerHTML = `
          <span class="reply-badge">💬 Reply</span>
          <span class="reply-text"><strong>${escapeHtml(
            reply.room
          )}:</strong> ${escapeHtml(reply.message)}</span>
          <span class="reply-time">${escapeHtml(rel)}</span>
        `;
      } else {
        replyBanner.classList.add("hidden");
      }
    }

    // Latest Parent Announcement banner on Kid Reply Pad
    const parentMsgEl = this.shadowRoot?.querySelector("#latest-parent-msg");
    const ann = this._backendState?.last_announcement;
    if (parentMsgEl) {
      if (ann?.message) {
        const rel = formatRelativeTime(ann.timestamp);
        parentMsgEl.innerHTML = `
          <div class="incoming-label">📢 Last Intercom Message ${
            rel ? `• ${escapeHtml(rel)}` : ""
          }</div>
          <div class="incoming-body">${escapeHtml(ann.message)}</div>
        `;
      } else {
        parentMsgEl.innerHTML = `
          <div class="incoming-label">📢 Family Intercom</div>
          <div class="incoming-body muted">Tap a button below to send a quick reply to Mom &amp; Dad.</div>
        `;
      }
    }
  }

  _renderFull() {
    if (!this.shadowRoot) return;
    const speakers = this._getAvailableSpeakers();
    if (!this._initializedSelection && speakers.length) {
      this._selectedSpeakers = new Set(speakers);
      this._initializedSelection = true;
    }

    const presets = this._getPresets();
    const kidReplies = this._getKidReplies();
    const showModeTabs = this._config.mode === "both";
    const isKidView = this._activeTab === "kid";

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
        }
        ha-card {
          overflow: hidden;
          border-radius: var(--ha-card-border-radius, 16px);
          background: var(--ha-card-background, var(--card-background-color, #fff));
          color: var(--primary-text-color, #1f2937);
          box-shadow: var(--ha-card-box-shadow, none);
          border: 1px solid var(--ha-card-border-color, var(--divider-color, rgba(0,0,0,0.08)));
        }
        .card-wrap {
          padding: 16px;
          display: flex;
          flex-direction: column;
          gap: 14px;
          transition: opacity 0.15s ease;
        }
        .card-wrap.is-busy {
          opacity: 0.72;
          pointer-events: none;
        }
        .header-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 10px;
        }
        .title-group {
          display: flex;
          align-items: center;
          gap: 10px;
          min-width: 0;
        }
        .title-icon {
          width: 36px;
          height: 36px;
          border-radius: 10px;
          background: linear-gradient(135deg, var(--primary-color, #2563eb), #0d9488);
          color: #fff;
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 18px;
          flex-shrink: 0;
        }
        .card-title {
          font-size: 1.08rem;
          font-weight: 700;
          line-height: 1.2;
          margin: 0;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .card-subtitle {
          font-size: 0.76rem;
          color: var(--secondary-text-color, #6b7280);
        }
        .mode-tabs {
          display: grid;
          grid-template-columns: 1fr 1fr;
          background: var(--secondary-background-color, rgba(127,127,127,0.1));
          padding: 3px;
          border-radius: 10px;
          gap: 4px;
        }
        .mode-tab {
          border: none;
          background: transparent;
          color: var(--secondary-text-color, #6b7280);
          font-size: 0.8rem;
          font-weight: 600;
          padding: 7px 10px;
          border-radius: 8px;
          cursor: pointer;
          transition: all 0.15s ease;
        }
        .mode-tab.active {
          background: var(--ha-card-background, var(--card-background-color, #fff));
          color: var(--primary-text-color, #111827);
          box-shadow: 0 1px 3px rgba(0,0,0,0.1);
        }
        .toast {
          font-size: 0.82rem;
          font-weight: 600;
          padding: 9px 12px;
          border-radius: 10px;
          display: flex;
          align-items: center;
        }
        .toast-ok {
          background: rgba(16, 185, 129, 0.14);
          color: var(--success-color, #059669);
          border: 1px solid rgba(16, 185, 129, 0.3);
        }
        .toast-warn {
          background: rgba(245, 158, 11, 0.14);
          color: var(--warning-color, #d97706);
          border: 1px solid rgba(245, 158, 11, 0.3);
        }
        .toast-error {
          background: rgba(239, 68, 68, 0.14);
          color: var(--error-color, #dc2626);
          border: 1px solid rgba(239, 68, 68, 0.3);
        }
        .hidden {
          display: none !important;
        }
        .reply-banner {
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 9px 12px;
          border-radius: 11px;
          background: rgba(37, 99, 235, 0.1);
          border: 1px solid rgba(37, 99, 235, 0.25);
          font-size: 0.83rem;
        }
        .reply-badge {
          background: var(--primary-color, #2563eb);
          color: #fff;
          font-size: 0.7rem;
          font-weight: 700;
          padding: 2px 7px;
          border-radius: 999px;
          flex-shrink: 0;
        }
        .reply-text {
          flex: 1;
          min-width: 0;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .reply-time {
          font-size: 0.73rem;
          color: var(--secondary-text-color, #6b7280);
          flex-shrink: 0;
        }
        .section-head {
          display: flex;
          align-items: center;
          justify-content: space-between;
          font-size: 0.76rem;
          font-weight: 700;
          text-transform: uppercase;
          letter-spacing: 0.04em;
          color: var(--secondary-text-color, #6b7280);
          margin-bottom: 6px;
        }
        .pill-toggle {
          border: 1px solid var(--divider-color, rgba(127,127,127,0.25));
          background: transparent;
          color: var(--primary-color, #2563eb);
          font-size: 0.73rem;
          font-weight: 600;
          padding: 3px 9px;
          border-radius: 999px;
          cursor: pointer;
        }
        .rooms-grid {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
        }
        .room-chip {
          border: 1.5px solid var(--divider-color, rgba(127,127,127,0.24));
          background: var(--secondary-background-color, rgba(127,127,127,0.06));
          color: var(--primary-text-color, #1f2937);
          border-radius: 12px;
          padding: 8px 12px;
          cursor: pointer;
          display: flex;
          flex-direction: column;
          align-items: flex-start;
          min-width: 115px;
          flex: 1 1 auto;
          transition: all 0.14s ease;
          text-align: left;
        }
        .room-chip.selected {
          border-color: var(--primary-color, #2563eb);
          background: rgba(37, 99, 235, 0.12);
        }
        .room-name {
          font-size: 0.86rem;
          font-weight: 600;
          display: flex;
          align-items: center;
          gap: 6px;
        }
        .room-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: var(--disabled-text-color, #9ca3af);
        }
        .room-chip.selected .room-dot {
          background: var(--primary-color, #2563eb);
        }
        .room-sub {
          font-size: 0.72rem;
          color: var(--secondary-text-color, #6b7280);
          margin-top: 2px;
          max-width: 165px;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .empty-rooms {
          font-size: 0.83rem;
          color: var(--secondary-text-color, #6b7280);
          padding: 10px 12px;
          border-radius: 10px;
          background: var(--secondary-background-color, rgba(127,127,127,0.08));
        }
        .ptt-btn {
          width: 100%;
          border: none;
          border-radius: 14px;
          padding: 14px 16px;
          background: linear-gradient(135deg, var(--primary-color, #2563eb), #0284c7);
          color: #fff;
          font-size: 0.96rem;
          font-weight: 700;
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
          gap: 10px;
          user-select: none;
          -webkit-user-select: none;
          touch-action: manipulation;
          box-shadow: 0 3px 10px rgba(37, 99, 235, 0.25);
          transition: transform 0.1s ease;
        }
        .ptt-btn:active {
          transform: scale(0.985);
        }
        .ptt-sub {
          font-size: 0.75rem;
          font-weight: 500;
          opacity: 0.88;
        }
        .ptt-active {
          border: 1.5px solid #ef4444;
          background: rgba(239, 68, 68, 0.08);
          border-radius: 14px;
          padding: 12px 14px;
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .ptt-active-top {
          display: flex;
          align-items: center;
          justify-content: space-between;
          font-size: 0.85rem;
          font-weight: 700;
          color: #ef4444;
        }
        .rec-pulse {
          display: inline-block;
          width: 9px;
          height: 9px;
          border-radius: 50%;
          background: #ef4444;
          margin-right: 6px;
          animation: pulse 1s infinite;
        }
        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.3; }
        }
        .level-track {
          height: 7px;
          border-radius: 999px;
          background: rgba(239, 68, 68, 0.18);
          overflow: hidden;
        }
        .level-fill {
          height: 100%;
          width: 8%;
          background: #ef4444;
          border-radius: 999px;
          transition: width 0.08s linear;
        }
        .ptt-actions {
          display: grid;
          grid-template-columns: 1fr 2fr;
          gap: 8px;
        }
        .btn-cancel {
          border: 1px solid var(--divider-color, rgba(127,127,127,0.3));
          background: transparent;
          color: var(--primary-text-color, #1f2937);
          border-radius: 10px;
          padding: 9px 12px;
          font-weight: 600;
          cursor: pointer;
        }
        .btn-send-clip {
          border: none;
          background: #ef4444;
          color: #fff;
          border-radius: 10px;
          padding: 9px 12px;
          font-weight: 700;
          cursor: pointer;
        }
        .presets-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(145px, 1fr));
          gap: 8px;
        }
        .preset-btn {
          border: 1px solid var(--divider-color, rgba(127,127,127,0.22));
          background: var(--secondary-background-color, rgba(127,127,127,0.06));
          color: var(--primary-text-color, #1f2937);
          border-radius: 12px;
          padding: 10px 11px;
          cursor: pointer;
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 0.84rem;
          font-weight: 600;
          text-align: left;
          transition: background 0.14s ease, border-color 0.14s ease;
        }
        .preset-btn:hover {
          border-color: var(--primary-color, #2563eb);
          background: rgba(37, 99, 235, 0.08);
        }
        .preset-icon {
          font-size: 1.15rem;
          flex-shrink: 0;
        }
        .tts-form {
          display: flex;
          gap: 8px;
        }
        .tts-input {
          flex: 1;
          min-width: 0;
          border: 1px solid var(--divider-color, rgba(127,127,127,0.3));
          background: var(--secondary-background-color, rgba(127,127,127,0.06));
          color: var(--primary-text-color, #1f2937);
          border-radius: 11px;
          padding: 10px 12px;
          font-size: 0.88rem;
          outline: none;
        }
        .tts-input:focus {
          border-color: var(--primary-color, #2563eb);
        }
        .tts-send {
          border: none;
          background: var(--primary-color, #2563eb);
          color: #fff;
          border-radius: 11px;
          padding: 0 16px;
          font-size: 0.86rem;
          font-weight: 700;
          cursor: pointer;
          flex-shrink: 0;
        }
        .controls-bar {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 10px;
          padding-top: 6px;
          border-top: 1px solid var(--divider-color, rgba(127,127,127,0.16));
          font-size: 0.8rem;
        }
        .vol-wrap {
          display: flex;
          align-items: center;
          gap: 8px;
          flex: 1 1 170px;
        }
        .vol-slider {
          flex: 1;
          accent-color: var(--primary-color, #2563eb);
          cursor: pointer;
        }
        .vol-val {
          font-variant-numeric: tabular-nums;
          font-weight: 700;
          min-width: 36px;
        }
        .chime-select {
          border: 1px solid var(--divider-color, rgba(127,127,127,0.28));
          background: var(--secondary-background-color, rgba(127,127,127,0.06));
          color: var(--primary-text-color, #1f2937);
          border-radius: 9px;
          padding: 5px 9px;
          font-size: 0.78rem;
          font-weight: 600;
        }
        .incoming-box {
          padding: 12px 14px;
          border-radius: 12px;
          background: var(--secondary-background-color, rgba(127,127,127,0.08));
          border-left: 4px solid var(--primary-color, #2563eb);
        }
        .incoming-label {
          font-size: 0.74rem;
          font-weight: 700;
          text-transform: uppercase;
          color: var(--secondary-text-color, #6b7280);
          margin-bottom: 4px;
        }
        .incoming-body {
          font-size: 0.96rem;
          font-weight: 600;
        }
        .incoming-body.muted {
          font-weight: 400;
          color: var(--secondary-text-color, #6b7280);
        }
        .kid-replies-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
          gap: 10px;
        }
        .kid-reply-btn {
          border: 1.5px solid var(--divider-color, rgba(127,127,127,0.24));
          background: var(--secondary-background-color, rgba(127,127,127,0.07));
          color: var(--primary-text-color, #1f2937);
          border-radius: 14px;
          padding: 14px 12px;
          cursor: pointer;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          gap: 6px;
          font-size: 0.9rem;
          font-weight: 700;
          text-align: center;
          transition: all 0.14s ease;
        }
        .kid-reply-btn:hover {
          border-color: var(--primary-color, #2563eb);
          background: rgba(37, 99, 235, 0.1);
        }
        .kid-reply-icon {
          font-size: 1.6rem;
        }
      </style>
      <ha-card>
        <div class="card-wrap">
          <div class="header-row">
            <div class="title-group">
              <div class="title-icon">${isKidView ? "💬" : "📣"}</div>
              <div>
                <h2 class="card-title">${escapeHtml(
                  isKidView && this._config.mode === "kid"
                    ? `${this._config.kid_room_name || "Kids' Room"} Intercom`
                    : this._config.title
                )}</h2>
                <div class="card-subtitle">${
                  isKidView
                    ? `Quick Reply Pad • ${escapeHtml(
                        this._config.kid_room_name || "Kids' Room"
                      )}`
                    : "Sonos Room Intercom • Auto Audio Ducking"
                }</div>
              </div>
            </div>
          </div>

          ${
            showModeTabs
              ? `
            <div class="mode-tabs">
              <button class="mode-tab ${
                !isKidView ? "active" : ""
              }" data-tab="parent">📣 Parent Console</button>
              <button class="mode-tab ${
                isKidView ? "active" : ""
              }" data-tab="kid">💬 Kid Reply Pad</button>
            </div>
          `
              : ""
          }

          <div id="toast-banner" class="toast hidden"></div>

          ${
            !isKidView
              ? `
            <div id="latest-reply-banner" class="reply-banner hidden"></div>

            <div>
              <div class="section-head">
                <span>Target Rooms</span>
                ${
                  speakers.length > 1
                    ? `<button id="toggle-all-btn" class="pill-toggle" type="button">All Rooms</button>`
                    : ""
                }
              </div>
              ${
                speakers.length
                  ? `<div class="rooms-grid">
                      ${speakers
                        .map(
                          (eid) => `
                        <button
                          type="button"
                          class="room-chip ${
                            this._selectedSpeakers.has(eid) ? "selected" : ""
                          }"
                          data-entity="${escapeHtml(eid)}"
                          aria-pressed="${this._selectedSpeakers.has(eid)}"
                        >
                          <span class="room-name">
                            <span class="room-dot"></span>
                            ${escapeHtml(this._speakerFriendlyName(eid))}
                          </span>
                          <span class="room-sub">${escapeHtml(
                            this._speakerStatusText(eid)
                          )}</span>
                        </button>
                      `
                        )
                        .join("")}
                    </div>`
                  : `<div class="empty-rooms">No Sonos speakers selected yet. Configure your kids' room speakers in <strong>Settings → Devices &amp; Services → Sonos Intercom</strong>.</div>`
              }
            </div>

            <div id="ptt-idle-box">
              <button id="ptt-start-btn" class="ptt-btn" type="button">
                <span>🎙️</span>
                <span>
                  Hold or Tap to Talk
                  <span class="ptt-sub">• Broadcast your voice</span>
                </span>
              </button>
            </div>

            <div id="ptt-active-box" class="ptt-active hidden">
              <div class="ptt-active-top">
                <span><span class="rec-pulse"></span><span id="ptt-active-hint">Recording...</span></span>
                <span id="ptt-timer">0.0s</span>
              </div>
              <div class="level-track">
                <div id="ptt-level-fill" class="level-fill"></div>
              </div>
              <div class="ptt-actions">
                <button id="ptt-cancel-btn" class="btn-cancel" type="button">Cancel</button>
                <button id="ptt-send-btn" class="btn-send-clip" type="button">📤 Send Voice Clip</button>
              </div>
            </div>

            <div>
              <div class="section-head"><span>One-Tap Presets</span></div>
              <div class="presets-grid">
                ${presets
                  .map(
                    (p, idx) => `
                  <button type="button" class="preset-btn" data-preset-idx="${idx}" title="${escapeHtml(
                      p.message
                    )}">
                    <span class="preset-icon">${escapeHtml(p.icon || "📢")}</span>
                    <span>${escapeHtml(p.label)}</span>
                  </button>
                `
                  )
                  .join("")}
              </div>
            </div>

            <form id="custom-tts-form" class="tts-form">
              <input
                id="custom-tts-input"
                class="tts-input"
                type="text"
                maxlength="320"
                placeholder="Type a message to announce..."
                autocomplete="off"
              />
              <button class="tts-send" type="submit">Speak</button>
            </form>

            <div class="controls-bar">
              <label class="vol-wrap">
                <span>🔊</span>
                <input
                  id="vol-slider"
                  class="vol-slider"
                  type="range"
                  min="5"
                  max="${this._maxVolume}"
                  value="${Math.min(this._maxVolume, this._volume)}"
                />
                <span id="vol-readout" class="vol-val">${Math.min(
                  this._maxVolume,
                  this._volume
                )}%</span>
              </label>

              <select id="chime-select" class="chime-select" aria-label="Announcement chime">
                ${Object.entries(CHIME_LABELS)
                  .map(
                    ([val, label]) => `
                  <option value="${val}" ${
                      this._chimeStyle === val ? "selected" : ""
                    }>${escapeHtml(label)}</option>
                `
                  )
                  .join("")}
              </select>
            </div>
          `
              : `
            <div id="latest-parent-msg" class="incoming-box"></div>

            <div>
              <div class="section-head"><span>Quick Replies to Parents</span></div>
              <div class="kid-replies-grid">
                ${kidReplies
                  .map(
                    (r, idx) => `
                  <button type="button" class="kid-reply-btn" data-reply-idx="${idx}">
                    <span class="kid-reply-icon">${escapeHtml(
                      r.icon || "💬"
                    )}</span>
                    <span>${escapeHtml(r.label)}</span>
                  </button>
                `
                  )
                  .join("")}
              </div>
            </div>

            <form id="kid-custom-form" class="tts-form">
              <input
                id="kid-custom-input"
                class="tts-input"
                type="text"
                maxlength="220"
                placeholder="Type a reply to Mom & Dad..."
                autocomplete="off"
              />
              <button class="tts-send" type="submit">Reply</button>
            </form>
          `
          }
        </div>
      </ha-card>
    `;

    this._bindEvents(presets, kidReplies);
    this._domBuilt = true;
    this._updateDynamicRegions();
    this._updateToastBanner();
  }

  _bindEvents(presets, kidReplies) {
    const sr = this.shadowRoot;
    if (!sr) return;

    sr.querySelectorAll(".mode-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        const next = tab.getAttribute("data-tab");
        if (next && next !== this._activeTab) {
          this._stopRecordingCleanup();
          this._activeTab = next;
          this._renderFull();
        }
      });
    });

    sr.querySelectorAll(".room-chip[data-entity]").forEach((chip) => {
      chip.addEventListener("click", () => {
        this._toggleSpeaker(chip.getAttribute("data-entity"));
      });
    });

    const toggleAllBtn = sr.querySelector("#toggle-all-btn");
    toggleAllBtn?.addEventListener("click", () => this._toggleAllSpeakers());

    // Push-to-Talk bindings (supports both hold-to-talk and tap-to-record)
    const pttBtn = sr.querySelector("#ptt-start-btn");
    if (pttBtn) {
      pttBtn.addEventListener("pointerdown", (ev) => {
        ev.preventDefault();
        this._startRecording(true);
      });
      pttBtn.addEventListener("pointerup", (ev) => {
        ev.preventDefault();
        this._handlePttPointerUp();
      });
    }

    sr.querySelector("#ptt-cancel-btn")?.addEventListener("click", () =>
      this._cancelRecording()
    );
    sr.querySelector("#ptt-send-btn")?.addEventListener("click", () =>
      this._finishAndSendRecording()
    );

    sr.querySelectorAll(".preset-btn[data-preset-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-preset-idx"));
        const preset = presets[idx];
        if (preset?.message) {
          this._sendTtsMessage(preset.message);
        }
      });
    });

    const ttsForm = sr.querySelector("#custom-tts-form");
    ttsForm?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const input = sr.querySelector("#custom-tts-input");
      if (input?.value) {
        this._sendTtsMessage(input.value);
      }
    });

    const volSlider = sr.querySelector("#vol-slider");
    const volReadout = sr.querySelector("#vol-readout");
    volSlider?.addEventListener("input", () => {
      this._volume = Number(volSlider.value);
      if (volReadout) volReadout.textContent = `${this._volume}%`;
    });

    const chimeSelect = sr.querySelector("#chime-select");
    chimeSelect?.addEventListener("change", () => {
      this._chimeStyle = chimeSelect.value;
    });

    sr.querySelectorAll(".kid-reply-btn[data-reply-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-reply-idx"));
        const reply = kidReplies[idx];
        if (reply?.message) {
          this._sendKidReply(reply.message);
        }
      });
    });

    const kidForm = sr.querySelector("#kid-custom-form");
    kidForm?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const input = sr.querySelector("#kid-custom-input");
      if (input?.value) {
        this._sendKidReply(input.value);
      }
    });
  }
}

class SonosIntercomCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
  }

  setConfig(config) {
    this._config = {
      title: "Family Intercom",
      mode: "parent",
      kid_room_name: "Kids' Room",
      show_now_playing: true,
      ...config,
    };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
  }

  _emitChange(updated) {
    this._config = updated;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: updated },
        bubbles: true,
        composed: true,
      })
    );
  }

  _render() {
    if (!this.shadowRoot) return;
    this.shadowRoot.innerHTML = `
      <style>
        .editor {
          display: flex;
          flex-direction: column;
          gap: 12px;
          padding: 8px 0;
        }
        label {
          display: flex;
          flex-direction: column;
          gap: 4px;
          font-size: 0.85rem;
          font-weight: 600;
          color: var(--primary-text-color);
        }
        input[type="text"],
        select {
          padding: 8px 10px;
          border-radius: 8px;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--card-background-color, #fff);
          color: var(--primary-text-color);
          font-size: 0.9rem;
        }
        .row-check {
          flex-direction: row;
          align-items: center;
          gap: 8px;
        }
        .hint {
          font-size: 0.76rem;
          font-weight: 400;
          color: var(--secondary-text-color);
        }
      </style>
      <div class="editor">
        <label>
          Card Title
          <input id="ed-title" type="text" value="${escapeHtml(
            this._config.title || "Family Intercom"
          )}" />
        </label>

        <label>
          Card Mode
          <select id="ed-mode">
            <option value="parent" ${
              this._config.mode === "parent" ? "selected" : ""
            }>Parent Intercom Console (Broadcast to Kids' Rooms)</option>
            <option value="kid" ${
              this._config.mode === "kid" ? "selected" : ""
            }>Kid's Room Reply Pad (Quick-Reply to Parents)</option>
            <option value="both" ${
              this._config.mode === "both" ? "selected" : ""
            }>Combined Tabs (Both Parent &amp; Kid Modes)</option>
          </select>
        </label>

        <label>
          Kid's Room Name (used in Kid Reply Pad mode)
          <input id="ed-room" type="text" value="${escapeHtml(
            this._config.kid_room_name || "Emma's Room"
          )}" />
          <span class="hint">Shown on parent notifications when a kid taps a quick-reply button.</span>
        </label>

        <label class="row-check">
          <input id="ed-playing" type="checkbox" ${
            this._config.show_now_playing !== false ? "checked" : ""
          } />
          Show live "Now Playing" music badge on each room button
        </label>
      </div>
    `;

    const sr = this.shadowRoot;
    sr.querySelector("#ed-title")?.addEventListener("change", (e) => {
      this._emitChange({ ...this._config, title: e.target.value });
    });
    sr.querySelector("#ed-mode")?.addEventListener("change", (e) => {
      this._emitChange({ ...this._config, mode: e.target.value });
      this._render();
    });
    sr.querySelector("#ed-room")?.addEventListener("change", (e) => {
      this._emitChange({ ...this._config, kid_room_name: e.target.value });
    });
    sr.querySelector("#ed-playing")?.addEventListener("change", (e) => {
      this._emitChange({
        ...this._config,
        show_now_playing: Boolean(e.target.checked),
      });
    });
  }
}

if (!customElements.get("sonos-intercom-card")) {
  customElements.define("sonos-intercom-card", SonosIntercomCard);
}
if (!customElements.get("sonos-intercom-card-editor")) {
  customElements.define("sonos-intercom-card-editor", SonosIntercomCardEditor);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "sonos-intercom-card")) {
  window.customCards.push({
    type: "sonos-intercom-card",
    name: "Sonos Family Intercom",
    description:
      "Broadcast TTS messages, one-tap presets, and Push-to-Talk voice clips to your kids' Sonos speakers, plus quick-reply buttons.",
    preview: true,
    documentationURL: "https://github.com/jasontitus/ha-sonos-intercom",
  });
}

console.info(
  `%c SONOS-INTERCOM-CARD %c v${CARD_VERSION} `,
  "background:#2563eb;color:#fff;font-weight:700;padding:2px 6px;border-radius:4px 0 0 4px;",
  "background:#0f172a;color:#38bdf8;font-weight:700;padding:2px 6px;border-radius:0 4px 4px 0;"
);

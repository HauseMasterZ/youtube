# youtube Frontend Rules

> Full specs (Rules 1-70): [docs/GEMINI_ARCHIVE.md](docs/GEMINI_ARCHIVE.md) (read on demand; `docs/` has zero auto token cost). Keep new rules 1 line here; archive detail in `docs/` (sec 1).

## Safety, Scope & Process
- **No installs/host edits (sec 31):** Never run `pip`, `npm`, `yarn`, `pnpm`, `winget`, `choco`, `scoop`, `conda`, `poetry`, `pipenv`, or alter host configs without explicit approval in that turn.
- **Deploy & zero emojis (sec 5, 9, 12, 26, 32, 45, 52):** Before pushing `youtube/` to `origin dev` ONLY (never `main`/`master`, never force-push), run `node --check` on `js/*.js` + `sw.js` and `python3 -m unittest discover -s tests -p "test_*.py"`; after push, run `gh run watch` until success and verify `https://music.hausemaster.tech/dev/` live. Set `NotificationTimeoutSeconds: 180` on non-daemon long commands/tests/builds/watches (omit for `IsDaemon: true`). Answer-first on questions. Zero emojis/pictographs; terse output. Never hand-bump `CACHE_NAME` in `sw.js`.
- **Decoupling & security (sec 7, 13, 27, 30):** Zero backend details/hosts/secrets in `youtube/`. Respect Cloudflare WAF limits and `yt-player-shell-v1`. Never CSS-stretch 720x720 Tier 4 letterboxed WebP thumbs.
- **Audio/ordering (sec 3-4, 8, 14, 24):** Opus Format 251 (140 AAC fallback; no re-encode; reject 18/599/600, `<90 kbps`), 1:1 YouTube order via CAS, `<38s` E2E latency. Lock fixes with unit tests. DeepSeek debate rule archived (sec 2; run only if asked).

## Audio Engine, MediaSession & Mode 1/2
- **Modes & MSE (sec 6, 33, 41):** Default Mode 1 on reload. Mobile keeps permanent MSE `<audio>.src`. External interrupts use honest Mode 1 intent; Mode 2 suspends anchor under `mode2HonestInterruptPause`. MediaSession locked to commit `05eae74` (sec 10-11, 25).
- **37. Mode 1 Media Notification Retention & Single-Player Isolation Invariant:** Enforce Single-Player Isolation and Forced Position State Synchronization on Pause; keep `volume = 1.0`, `muted = false`; `play()` gates on `wasPausedByUser` (sec 17, 28-29, 37).
- **38. Android SystemUI Media Card Seekbar & Continuous Position Synchronization Invariant:** Enforce Universal Duration Parsing, Asynchronous Artwork Metadata Re-Assertion, Republish Dedup Bust Synchronization, Playback Rate Shift Throttle Bypass, Continuous Duration Fallback Chaining, Defensive Action Handler Isolation, MediaSource Duration Early Binding (sec 38).
- **BT AVRCP (sec 44):** `DualAudioPingPong.play()` clears `this._preventAutoplay = false;` on authorized playback, preserving `forwardEvent` pre-staging event suppression; `setActionHandler('pause')` when `isActuallyPaused` is true clears `window.wasPausedByUser = false;` and unconditionally invokes `audioPlayer.play()` without skipping play on transitional unpaused states. Force rate `1.0` resume, `0.00001` Mode 2 paused. Intercept media keys.
- **Wave & GPU 0.0% idle (sec 46, 51, 60-61, 65):** Wake/unlock + `4s` hidden toggle `\u200B` on `artist` (no metadata nulling). Dampen desktop `drift = Math.abs(pos - projected) <= 1.5s`, update `Math.max(_lastSentTimestamp, _lastPositionCheckTimestamp)`, coalesce startup/resume `force=true`. Gate `timeupdate` DOM writes behind `!document.hidden`; `updateMediaSessionPosition` runs 1Hz; `visibilitychange` resyncs; `updateBufferProgress` skips on `lastBufferSignature === 'complete'`; memoize `currentTimeDisplay.textContent`; `.progress-container` uses `contain: layout paint;` and `transform: translateZ(0);`; ignore `movementX === 0 && movementY === 0`; idle after `PLAYBACK_IDLE_TIMEOUT_MS = 2500` (`window.isPlaybackUiIdle = true`) on `pointermove`, `pointerdown`, `touchstart`, `keydown`, `wheel`, restoring at `0ms latency`; skip invariant `saveLastPlayedState` writes.

## 19. Desktop Playlist Middle-Click Autoscroll Invariant
- Preserve Native Autoscroll Integrity, Non-Primary Button Filtering on Fast Scroller, Desktop Pointer Pass-Through for Fast Scroller, Focus Shift Quarantine during PointerDown, Strict Vertical Axis Lock (sec 19).

## 34. Playlist Scroll Edge Navigation
- Instant edge scroll arrow; Automatically hidden when the miniplayer is expanded into full player view (`.now-playing.expanded`) (sec 34).

## 39. Playlist Track Item Click Scroll Retention Invariant
- Clicking any track `li` retains the current `playlistContainer.scrollTop` position without auto-centering (sec 39).

## 40. Main PWA Default Focus & Spacebar Play/Pause Invariant
- Default focus strictly persists on `document.body`; blur clicked buttons outside modals; Spacebar calls `btnPlayPause.click()` (sec 40).

## 56. Mobile Portrait Root Document Scrolling Invariant
- Scope root scrolling strictly to `#playlist-container`; release miniplayer fixed containment; dismiss keyboard on expanded miniplayer; recover online art; keep small art scaling (sec 55-56, 58-59, 66).

## Caching, Offline, Swipe, Shuffle & Lyrics
- **Offline/cache (sec 15, 20-22, 47-50, 57, 62, 67-70):** Multi-tier cache + resilient Update Site/SW purge keeping active/shell caches. Verify audio bytes (`>= dur*4000`, HTTP 416 restart), monotonic buffer. Range preload (95% trigger, shuffle abort), inline purple note, immediate `thumbsDisabled` abort + atomic cached-thumb card override. Multi-candidate `.lrc` in `yt-player-media` (`ignoreSearch: true`). No dead-internet skip loops. Restore last-played chunk/scroll & search clear. Desktop toast/fonts; mobile >10 Mbps Google Sans gate + gym-first soft revalidation.
- **Gestures/nav (sec 16, 18, 23, 35-36, 42-43, 53-54, 63-64):** Clamped swipe underlay, `max(64, w*0.20)` threshold, double-swipe unqueue/ignore-cached/cancel-inflight, instant seekbar transfer. `window.isProgrammaticPlaylistScroll = true`, `scheduleVirtualRender()`, `executePlayback(false, false, true)`. Deck `yt_shuffle_state_v1`. History-stack Prev. Mobile Update Site active highlight.

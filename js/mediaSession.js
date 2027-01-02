    // Toast notification singleton for mode changes and auto-kill events
    let modeToastTimer = null;
    function showModeToast(text) {
        const toast = document.getElementById("mode-toast");
        const toastText = document.getElementById("mode-toast-text");
        if (!toast || !toastText) return;

        if (modeToastTimer) {
            clearTimeout(modeToastTimer);
            modeToastTimer = null;
        }

        toastText.textContent = text;
        toast.style.display = "block";

        modeToastTimer = setTimeout(() => {
            toast.style.display = "none";
            modeToastTimer = null;
        }, 2500);
    }
    window.showModeToast = showModeToast;

    // Live Audio Anchor Singleton for Mode 2 (Hands-Free Bluetooth)
    let liveAudioContext = null;
    window._getLiveAudioContextState = function() {
        return liveAudioContext ? liveAudioContext.state : null;
    };
    const SILENT_WAV_DATA_URI = "data:audio/wav;base64,UklGRkQDAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YSADAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgA==";
    let liveAudioDestination = null;
    let liveAudioOscillator = null;
    let liveAudioGain = null;
    let anchorStartTimer = null;
    let _extInterruptAnchorTimer = null;
    let _isInternalAnchorStart = false;
    let _isInternalAnchorStop = false;
    let _anchorGeneration = 0;
    let _spoofBurstTimer = null;

    function clearSpoofBurst() {
        if (_spoofBurstTimer) {
            clearTimeout(_spoofBurstTimer);
            _spoofBurstTimer = null;
        }
    }

    function _setupAnchorAutoResume(anchorEl) {
        if (!anchorEl || anchorEl._boundAutoResume) return;
        anchorEl._boundAutoResume = true;
        anchorEl.addEventListener("play", () => {
            // Prevent auto-resume races during external interrupts
        });
        anchorEl.addEventListener("pause", () => {
            if (!_isInternalAnchorStop && window.playbackMode === 'mode2' && !window.isBtDisconnected && typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused && window.wasPausedByUser && !window._wasExternallyInterrupted) {
                if (anchorStartTimer) {
                    clearTimeout(anchorStartTimer);
                    anchorStartTimer = null;
                }
                if (!window.isCallActive && typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'playing';
                    const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.currentTime) || 0;
                    if (typeof republishMediaMetadata === 'function') republishMediaMetadata();
                    updateMediaSessionPosition(pos, dur, 0.00001, true);
                }
                if (typeof reassertSpoofBurst === 'function') reassertSpoofBurst();
                if (window.playbackMode === 'mode2' && typeof startLiveAudioAnchor === 'function') {
                    startLiveAudioAnchor();
                }
                if (window.btSleepTimer === null && typeof armAutoKillWatchdog === 'function') {
                    armAutoKillWatchdog();
                }
            }
        });
        if (!anchorEl._boundInterruptDiag) {
            anchorEl._boundInterruptDiag = true;
            anchorEl.addEventListener('play', () => {
                if (typeof window._logInterruptDiag === 'function') window._logInterruptDiag('anchor:play', { internalStart: _isInternalAnchorStart, internalStop: _isInternalAnchorStop });
            });
            anchorEl.addEventListener('pause', () => {
                if (typeof window._logInterruptDiag === 'function') window._logInterruptDiag('anchor:pause', { internalStart: _isInternalAnchorStart, internalStop: _isInternalAnchorStop });
            });
        }
    }

    function initLiveAudioAnchor() {
        if (window.playbackMode !== 'mode2') {
            return liveAudioContext;
        }
        if (typeof isMobileDevice !== 'undefined' && !isMobileDevice) {
            return null;
        }
        if (window.isBtDisconnected || (window.mode2HonestInterruptPause && window._wasExternallyInterrupted && !window.wasPausedByUser)) {
            return liveAudioContext;
        }
        if (liveAudioContext) {
            if (liveAudioContext.state === 'suspended' || liveAudioContext.state === 'interrupted') {
                liveAudioContext.resume().catch(() => {});
            }
            const anchorEl = document.getElementById("live-stream-anchor");
            if (anchorEl) {
                _setupAnchorAutoResume(anchorEl);
                anchorEl.loop = true;
                anchorEl.removeAttribute('src');
                if (liveAudioDestination && liveAudioDestination.stream && !anchorEl.srcObject) {
                    anchorEl.srcObject = liveAudioDestination.stream;
                }
                if (anchorEl.paused) {
                    _isInternalAnchorStart = true;
                    anchorEl.play().then(() => {
                        setTimeout(() => { _isInternalAnchorStart = false; }, 200);
                        // Always-on anchor in Mode 2: never pause it here, even
                        // while music plays (the ducked track is the pin).
                        if (window.playbackMode !== 'mode2') {
                            _isInternalAnchorStop = true;
                            anchorEl.pause();
                            _isInternalAnchorStop = false;
                        }
                    }).catch(() => { _isInternalAnchorStart = false; });
                }
            }
            return liveAudioContext;
        }
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return null;

        try {
            try {
                liveAudioContext = new AudioCtx({ latencyHint: 'playback' });
            } catch (optErr) {
                liveAudioContext = new AudioCtx();
            }
            if (liveAudioContext.state === 'suspended' || liveAudioContext.state === 'interrupted') {
                liveAudioContext.resume().catch(() => {});
            }
            if (typeof liveAudioContext.addEventListener === 'function') {
                liveAudioContext.addEventListener('statechange', () => {
                    if (typeof window._logInterruptDiag === 'function') window._logInterruptDiag('liveCtx:statechange');
                });
            }
            liveAudioContext.onstatechange = () => {
                if (window.playbackMode === 'mode2' && !window.isBtDisconnected && typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused && window.wasPausedByUser && !window._wasExternallyInterrupted) {
                    if (liveAudioContext && (liveAudioContext.state === 'suspended' || liveAudioContext.state === 'interrupted')) {
                        if (!window.isCallActive && typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                            navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                                ? window.declaredPausedState() : 'playing';
                            const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                            const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.currentTime) || 0;
                            if (typeof republishMediaMetadata === 'function') republishMediaMetadata();
                            updateMediaSessionPosition(pos, dur, 0.00001, true);
                        }
                        if (typeof reassertSpoofBurst === 'function') reassertSpoofBurst();
                        if (window.btSleepTimer === null && typeof armAutoKillWatchdog === 'function') {
                            armAutoKillWatchdog();
                        }
                    }
                }
            };
            liveAudioDestination = liveAudioContext.createMediaStreamDestination();
            liveAudioOscillator = liveAudioContext.createOscillator();
            liveAudioGain = liveAudioContext.createGain();

            liveAudioGain.gain.value = 0;
            liveAudioOscillator.connect(liveAudioGain);
            liveAudioGain.connect(liveAudioDestination);
            liveAudioOscillator.start();

            const anchorEl = document.getElementById("live-stream-anchor");
            if (anchorEl) {
                _setupAnchorAutoResume(anchorEl);
                if (liveAudioDestination && liveAudioDestination.stream) {
                    anchorEl.loop = true;
                    anchorEl.removeAttribute('src');
                    anchorEl.srcObject = liveAudioDestination.stream;
                    if (anchorEl.paused) {
                        _isInternalAnchorStart = true;
                        anchorEl.play().then(() => {
                            setTimeout(() => { _isInternalAnchorStart = false; }, 200);
                            // Always-on anchor in Mode 2 (see above).
                            if (window.playbackMode !== 'mode2') {
                                _isInternalAnchorStop = true;
                                anchorEl.pause();
                                _isInternalAnchorStop = false;
                            }
                        }).catch(() => { _isInternalAnchorStart = false; });
                    }
                }
            }
        } catch (e) {
            console.warn("Live audio anchor init error:", e);
        }
        return liveAudioContext;
    }

    function startLiveAudioAnchor() {
        if (typeof isMobileDevice !== 'undefined' && !isMobileDevice) return;
        if (window.playbackMode !== 'mode2') return;
        if (window.isCallActive) return;
        if (window.isBtDisconnected) return;
        if (window.mode2HonestInterruptPause && window._wasExternallyInterrupted && !window.wasPausedByUser) return;
        if (window.mediaSessionDestroyed) return;
        if (window.wasPausedByUser) {
            window._extInterruptAnchorDeferUntil = 0;
            window._extInterruptAnchorAwaitingForeground = false;
            if (_extInterruptAnchorTimer) {
                clearTimeout(_extInterruptAnchorTimer);
                _extInterruptAnchorTimer = null;
            }
        } else if (
            window._extInterruptAnchorAwaitingForeground ||
            (typeof window._extInterruptAnchorDeferUntil === 'number' &&
                Date.now() < window._extInterruptAnchorDeferUntil)
        ) {
            // Do not attach a OneShot MediaStream player from the background
            // during post-interrupt AUDIOFOCUS_GAIN auto-resume: wait until
            // foreground return or an explicit user pause/resume action.
            if (typeof document !== 'undefined' && document.hidden) {
                window._extInterruptAnchorAwaitingForeground = true;
                window._extInterruptAnchorDeferUntil = 0;
                if (_extInterruptAnchorTimer) {
                    clearTimeout(_extInterruptAnchorTimer);
                    _extInterruptAnchorTimer = null;
                }
                return;
            }
            window._extInterruptAnchorAwaitingForeground = false;
            // Defer OneShot anchor re-attachment in foreground until post-interrupt
            // real audio settles and becomes audible (prevents AddOneShotPlayer ->
            // kDeferAudioFocusUntilAudible focus re-request suspend races).
            if (!_extInterruptAnchorTimer && typeof window._extInterruptAnchorDeferUntil === 'number' && Date.now() < window._extInterruptAnchorDeferUntil) {
                const deferGen = _anchorGeneration;
                const delayMs = Math.max(50, window._extInterruptAnchorDeferUntil - Date.now());
                _extInterruptAnchorTimer = setTimeout(() => {
                    _extInterruptAnchorTimer = null;
                    if (deferGen !== _anchorGeneration) return;
                    if (window.playbackMode === 'mode2' && !window.wasPausedByUser && !window.isCallActive && !window.isBtDisconnected && !window.mediaSessionDestroyed && !(window.mode2HonestInterruptPause && window._wasExternallyInterrupted) && typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused) {
                        if (typeof document !== 'undefined' && document.hidden) {
                            window._extInterruptAnchorAwaitingForeground = true;
                            window._extInterruptAnchorDeferUntil = 0;
                            return;
                        }
                        window._extInterruptAnchorDeferUntil = 0;
                        startLiveAudioAnchor();
                    }
                }, delayMs);
            }
            if (typeof window._extInterruptAnchorDeferUntil === 'number' && Date.now() < window._extInterruptAnchorDeferUntil) {
                return;
            }
        }
        const _preAnchor = document.getElementById("live-stream-anchor");
        const _anchorWasPaused = !!(!liveAudioContext || !_preAnchor || _preAnchor.paused);
        initLiveAudioAnchor();
        if (liveAudioContext && (liveAudioContext.state === 'suspended' || liveAudioContext.state === 'interrupted')) {
            liveAudioContext.resume().catch(() => {});
        }
        const anchorEl = document.getElementById("live-stream-anchor");
        if (anchorEl) {
            _setupAnchorAutoResume(anchorEl);
            anchorEl.loop = true;
            anchorEl.removeAttribute('src');
            if (!anchorEl.srcObject && liveAudioDestination && liveAudioDestination.stream) {
                anchorEl.srcObject = liveAudioDestination.stream;
            }
            // No paused-guard here by design (m2 68 lesson): a fresh play()
            // call at the pause boundary re-asserts audio focus to the anchor,
            // which is what pins the card. Skipping it when the element merely
            // reports playing (suspended silent graph included) loses the pin.
            // Skip duplicate play() if initLiveAudioAnchor() just started it above.
            if (!_anchorWasPaused || anchorEl.paused) {
                _isInternalAnchorStart = true;
                anchorEl.play().then(() => {
                    setTimeout(() => { _isInternalAnchorStart = false; }, 200);
                }).catch(e => {
                    _isInternalAnchorStart = false;
                    console.warn("Live anchor play error:", e);
                });
            }
        }
        if (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused && window.wasPausedByUser === true) {
            startAnchorHeartbeat(200);
        }
    }

    function stopLiveAudioAnchor() {
        _anchorGeneration++;
        _lastAnchorRecycleAt = 0;
        window._extInterruptAnchorDeferUntil = 0;
        if (_extInterruptAnchorTimer) {
            clearTimeout(_extInterruptAnchorTimer);
            _extInterruptAnchorTimer = null;
        }
        clearSpoofBurst();
        if (typeof stopAnchorHeartbeat === 'function') {
            stopAnchorHeartbeat();
        }
        if (anchorStartTimer) {
            clearTimeout(anchorStartTimer);
            anchorStartTimer = null;
        }
        if (_extInterruptAnchorTimer) {
            clearTimeout(_extInterruptAnchorTimer);
            _extInterruptAnchorTimer = null;
        }
        const anchorEl = document.getElementById("live-stream-anchor");
        if (anchorEl && !anchorEl.paused) {
            try {
                _isInternalAnchorStop = true;
                anchorEl.pause();
            } catch (e) {} finally {
                _isInternalAnchorStop = false;
            }
        }
    }

    function teardownLiveAudioAnchor() {
        _anchorGeneration++;
        clearSpoofBurst();
        if (typeof stopAnchorHeartbeat === 'function') {
            stopAnchorHeartbeat();
        }
        const anchorEl = document.getElementById("live-stream-anchor");
        try {
            const stream = (anchorEl && anchorEl.srcObject) || (liveAudioDestination && liveAudioDestination.stream);
            if (stream && typeof stream.getAudioTracks === 'function') {
                stream.getAudioTracks().forEach(t => { try { t.stop(); } catch (e) {} });
            }
        } catch (e) {}
        if (anchorEl) {
            try {
                _isInternalAnchorStop = true;
                anchorEl.pause();
                anchorEl.srcObject = null;
                anchorEl.removeAttribute('src');
                anchorEl.load();
            } catch (e) {} finally {
                _isInternalAnchorStop = false;
            }
        }
        if (liveAudioOscillator) {
            try {
                liveAudioOscillator.stop();
                liveAudioOscillator.disconnect();
            } catch (e) {}
            liveAudioOscillator = null;
        }
        if (liveAudioGain) {
            try {
                liveAudioGain.disconnect();
            } catch (e) {}
            liveAudioGain = null;
        }
        if (liveAudioContext) {
            try {
                liveAudioContext.close().catch(() => {});
            } catch (e) {}
            liveAudioContext = null;
        }
        liveAudioDestination = null;
    }

    let anchorHeartbeatTimeout = null;
    let anchorHeartbeatTimer = null;
    let _isAnchorPlayPending = false;
    let _lastAnchorRecycleAt = 0;

    function startAnchorHeartbeat() {
        const initialDelay = (arguments.length > 0 && typeof arguments[0] === 'number') ? arguments[0] : 1000;
        stopAnchorHeartbeat();
        if (typeof isMobileDevice !== 'undefined' && !isMobileDevice) return;
        if (window.playbackMode !== 'mode2' || window.isCallActive || window.mediaSessionDestroyed) return;

        function runTick() {
            const isRecentBt = (typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);
            if (window.playbackMode !== 'mode2' || window.isCallActive || isRecentBt || window.mediaSessionDestroyed || !window.wasPausedByUser || (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused)) {
                stopAnchorHeartbeat();
                return;
            }
            if (_isAnchorPlayPending) return;

            const anchorEl = document.getElementById("live-stream-anchor");
            if (!anchorEl) return;

            if (!anchorEl.srcObject && liveAudioDestination && liveAudioDestination.stream) {
                anchorEl.removeAttribute('src');
                anchorEl.srcObject = liveAudioDestination.stream;
            }

            const tracks = anchorEl.srcObject ? anchorEl.srcObject.getAudioTracks() : [];
            if (tracks.length === 0 || tracks[0].readyState === 'ended') {
                initLiveAudioAnchor();
                return;
            }

            if (liveAudioContext && (liveAudioContext.state === 'suspended' || liveAudioContext.state === 'interrupted')) {
                liveAudioContext.resume().catch(() => {});
            }

            // Skip duplicate recycle if already recycled on this pause boundary (e.g.
            // synchronous setActionHandler('pause') tail + async 'pause' event).
            if (!anchorEl.paused && _lastAnchorRecycleAt > 0 && (Date.now() - _lastAnchorRecycleAt < 400)) {
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'playing';
                    const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.currentTime) || 0;
                    if (typeof updateMediaSessionPosition === 'function') {
                        updateMediaSessionPosition(pos, dur, 0.00001, true);
                    }
                    if (typeof republishMediaMetadata === 'function') {
                        republishMediaMetadata();
                    }
                }
                stopAnchorHeartbeat();
                return;
            }

            // Recycle anchor (pause + play) after audioPlayer pauses so Chromium's
            // AddOneShotPlayer -> RequestSystemAudioFocus(kGain) flips IsActive()
            // back to true while normal_players_ retains the paused audioPlayer.
            _lastAnchorRecycleAt = Date.now();
            _isAnchorPlayPending = true;
            if (!anchorEl.paused) {
                _isInternalAnchorStop = true;
                try { anchorEl.pause(); } catch (e) {}
                setTimeout(() => { _isInternalAnchorStop = false; }, 200);
            }
            _isInternalAnchorStart = true;
            const currentGen = _anchorGeneration;
            anchorEl.play().then(() => {
                _isAnchorPlayPending = false;
                setTimeout(() => { _isInternalAnchorStart = false; }, 200);

                if (currentGen !== _anchorGeneration || window.playbackMode !== 'mode2') {
                    return;
                }

                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'playing';
                    const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.currentTime) || 0;
                    if (typeof updateMediaSessionPosition === 'function') {
                        updateMediaSessionPosition(pos, dur, 0.00001, true);
                    }
                    if (typeof republishMediaMetadata === 'function') {
                        republishMediaMetadata();
                    }
                }
                stopAnchorHeartbeat();
            }).catch(() => {
                _isAnchorPlayPending = false;
                _isInternalAnchorStart = false;
            });
        }

        const executeTick = () => {
            anchorHeartbeatTimeout = null;
            runTick();
            if (anchorHeartbeatTimer === null && window.playbackMode === 'mode2' && !window.isCallActive && !window.mediaSessionDestroyed && (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused)) {
                anchorHeartbeatTimer = setInterval(runTick, 1200);
            }
        };

        if (initialDelay <= 0) {
            executeTick();
        } else {
            anchorHeartbeatTimeout = setTimeout(executeTick, initialDelay);
        }
    }

    function stopAnchorHeartbeat() {
        _anchorGeneration++;
        if (anchorHeartbeatTimeout) {
            clearTimeout(anchorHeartbeatTimeout);
            anchorHeartbeatTimeout = null;
        }
        if (anchorHeartbeatTimer) {
            clearInterval(anchorHeartbeatTimer);
            anchorHeartbeatTimer = null;
        }
        _isAnchorPlayPending = false;
    }

    window.initLiveAudioAnchor = initLiveAudioAnchor;
    window.startLiveAudioAnchor = startLiveAudioAnchor;
    window.stopLiveAudioAnchor = stopLiveAudioAnchor;
    window.teardownLiveAudioAnchor = teardownLiveAudioAnchor;
    window.startAnchorHeartbeat = startAnchorHeartbeat;
    window.stopAnchorHeartbeat = stopAnchorHeartbeat;

    // Focus Probe: silent WAV loop that the OS power manager suspends on
    // while music-paused in Mode 2 is our only steal signal for the
    // already-paused case (occasion 4), which fires zero other events.
    // PIN ABSOLUTISM: this handler must NEVER write playbackState. Any
    // honest drop strips the card on this device, no exceptions. It triggers
    // reassertSpoofBurst(), arms the watchdog if idle, and starts the heartbeat.
    let focusProbePrimed = false;
    let _isProbeInternal = false;

    function primeFocusProbe() {
        if (typeof isMobileDevice !== 'undefined' && !isMobileDevice) return;
        if (window.playbackMode !== 'mode2') return;
        const probeEl = document.getElementById("focus-probe");
        if (!probeEl || focusProbePrimed) return;
        if (!probeEl.src) {
            probeEl.src = SILENT_WAV_DATA_URI;
        }
        probeEl.loop = true;
        _isProbeInternal = true;
        probeEl.play().then(() => {
            try { probeEl.pause(); } catch (e) {}
            focusProbePrimed = true;
            setTimeout(() => { _isProbeInternal = false; }, 200);
        }).catch(() => { _isProbeInternal = false; });
    }

    function startFocusProbe() {
        if (typeof isMobileDevice !== 'undefined' && !isMobileDevice) return;
        if (window.playbackMode !== 'mode2') return;
        if (window.isCallActive) return;
        const probeEl = document.getElementById("focus-probe");
        if (!probeEl) return;
        if (!probeEl.src) {
            probeEl.src = SILENT_WAV_DATA_URI;
        }
        probeEl.loop = true;
        if (probeEl.paused) {
            _isProbeInternal = true;
            probeEl.play().then(() => {
                setTimeout(() => { _isProbeInternal = false; }, 200);
            }).catch(() => { _isProbeInternal = false; });
        }
    }

    function stopFocusProbe() {
        const probeEl = document.getElementById("focus-probe");
        if (probeEl) {
            try {
                _isProbeInternal = true;
                if (!probeEl.paused) probeEl.pause();
                probeEl.srcObject = null;
                probeEl.removeAttribute('src');
                if (typeof probeEl.load === 'function') probeEl.load();
                focusProbePrimed = false;
            } catch (e) {} finally {
                setTimeout(() => { _isProbeInternal = false; }, 200);
            }
        }
    }

    window.primeFocusProbe = primeFocusProbe;
    window.startFocusProbe = startFocusProbe;
    window.stopFocusProbe = stopFocusProbe;

    (function bindFocusProbeHandler() {
        const probeEl = document.getElementById("focus-probe");
        if (!probeEl || probeEl._boundFocusProbe) return;
        probeEl._boundFocusProbe = true;
        probeEl.addEventListener("pause", () => {
            const isRecentBtDisconnect = (typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);
            if (!_isProbeInternal && window.playbackMode === 'mode2' && typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused && !window.isCallActive && !isRecentBtDisconnect) {
                // Steal-or-idle suspend observed. Deliberately NO state write:
                // Mode 2 declares 'playing' unconditionally (pin absolutism).
                if (typeof reassertSpoofBurst === 'function') reassertSpoofBurst();
                if (window.btSleepTimer === null && typeof armAutoKillWatchdog === 'function') {
                    armAutoKillWatchdog();
                }
                if (typeof startAnchorHeartbeat === 'function') {
                    startAnchorHeartbeat();
                }
            }
        });
        probeEl.addEventListener('pause', () => {
            if (typeof window._logInterruptDiag === 'function') window._logInterruptDiag('probe:pause', { internal: _isProbeInternal });
        });
    })();

    // Auto-Kill Watchdog Lifecycle
    function cancelAutoKillWatchdog() {
        if (window.btSleepTimer !== null) {
            clearTimeout(window.btSleepTimer);
            window.btSleepTimer = null;
        }
    }

    function armAutoKillWatchdog() {
        cancelAutoKillWatchdog();
        if (window.playbackMode !== 'mode2') return;
        if (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused) {
            return;
        }

        const rawTimeout = (typeof window.btTimeoutMins !== 'undefined' && window.btTimeoutMins !== null)
            ? String(window.btTimeoutMins).trim()
            : '3';

        // Legacy compat: pre-m2-87 users may have 'never' persisted in localStorage
        if (rawTimeout === 'never') return;

        const mins = parseFloat(rawTimeout);
        if (isNaN(mins) || mins <= 0) return;

        const ms = mins * 60 * 1000;
        window.btSleepTimer = setTimeout(() => {
            if (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused) {
                cancelAutoKillWatchdog();
                return;
            }
            window.mediaSessionDestroyed = true;
            if (typeof audioPlayer !== 'undefined' && audioPlayer) {
                try {
                    audioPlayer.instantPause();
                    if (typeof audioPlayer._resetMSE === 'function') {
                        audioPlayer._resetMSE();
                    }
                    if (audioPlayer.active) {
                        audioPlayer.active.pause();
                        audioPlayer.active.removeAttribute('src');
                        audioPlayer.active.srcObject = null;
                        audioPlayer.active.load();
                    }
                } catch (e) {}
            }
            if (typeof stopFocusProbe === 'function') {
                stopFocusProbe();
            }
            const probeEl = document.getElementById("focus-probe");
            if (probeEl) {
                try {
                    probeEl.pause();
                    probeEl.removeAttribute('src');
                    probeEl.load();
                } catch (e) {}
            }
            if (typeof focusProbePrimed !== 'undefined') {
                focusProbePrimed = false;
            }
            if (typeof stopAnchorHeartbeat === 'function') {
                stopAnchorHeartbeat();
            }
            teardownLiveAudioAnchor();
            stopLiveAudioAnchor();
            if (typeof hasMediaSession !== 'undefined' && hasMediaSession && navigator.mediaSession) {
                try {
                    navigator.mediaSession.playbackState = 'none';
                    navigator.mediaSession.metadata = null;
                    if ('setPositionState' in navigator.mediaSession) {
                        navigator.mediaSession.setPositionState();
                    }
                } catch (e) {}
            }
            showModeToast("Auto-kill: Inactivity timeout reached");
            window.btSleepTimer = null;
        }, ms);
    }

    window.armAutoKillWatchdog = armAutoKillWatchdog;
    window.cancelAutoKillWatchdog = cancelAutoKillWatchdog;

    // Unified Playback Mode Toggle Engine
    function togglePlaybackMode(targetMode = null) {
        const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
        const prevMode = window.playbackMode;
        let newMode = targetMode || (prevMode === 'mode1' ? 'mode2' : 'mode1');
        if (!isMobile) {
            newMode = 'mode1';
        }
        window.playbackMode = newMode;
        window.mediaSessionDestroyed = false;
        _anchorGeneration++;
        // Mode switch resets the world: revoke any standing steal flag.
        window._wasExternallyInterrupted = false;
        window._extInterruptAnchorDeferUntil = 0;
        if (anchorStartTimer) {
            clearTimeout(anchorStartTimer);
            anchorStartTimer = null;
        }
        if (_extInterruptAnchorTimer) {
            clearTimeout(_extInterruptAnchorTimer);
            _extInterruptAnchorTimer = null;
        }

        if (newMode === 'mode2' && typeof initLiveAudioAnchor === 'function') {
            initLiveAudioAnchor();
            if (liveAudioContext && liveAudioContext.state === 'suspended') {
                liveAudioContext.resume().catch(() => {});
            }
        }

        if (typeof window.setStoredSetting === 'function') {
            window.setStoredSetting('yt_playback_mode', newMode);
        } else if (typeof setStoredSetting === 'function') {
            setStoredSetting('yt_playback_mode', newMode);
        }

        const mode1Radio = document.getElementById("mode-1-radio");
        const mode2Radio = document.getElementById("mode-2-radio");
        if (mode1Radio && mode2Radio) {
            mode1Radio.checked = (newMode === 'mode1');
            mode2Radio.checked = (newMode === 'mode2');
        }

        const btTimeoutContainer = document.getElementById("bt-timeout-container");
        if (btTimeoutContainer) {
            btTimeoutContainer.style.display = (newMode === 'mode2') ? 'block' : 'none';
        }

        const isPaused = (typeof audioPlayer !== 'undefined' && audioPlayer && !((audioPlayer.switching || audioPlayer._playPending) && !window.wasPausedByUser) && (audioPlayer.paused || window.wasPausedByUser));

        if (newMode === 'mode2') {
            // Always-on anchor: start whether playing or paused (we hold focus
            // either way, so no yank possible); paused additionally primes the
            // probe, spoofs state, and arms the watchdog.
            startLiveAudioAnchor();
            if (isPaused) {
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    // Doctrine: spoof on entry (helper reads the just-set mode)
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'playing';
                }
                if (typeof primeFocusProbe === 'function') primeFocusProbe();
                if (typeof startFocusProbe === 'function') startFocusProbe();
                armAutoKillWatchdog();
                if (typeof startAnchorHeartbeat === 'function') startAnchorHeartbeat();
            } else {
                cancelAutoKillWatchdog();
                if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                if (typeof stopFocusProbe === 'function') stopFocusProbe();
            }
        } else {
            clearSpoofBurst();
            if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
            const deferAnchorTeardown = Boolean(
                !isPaused &&
                typeof audioPlayer !== 'undefined' &&
                audioPlayer &&
                (audioPlayer.switching || audioPlayer.paused || audioPlayer._playPending)
            );
            if (deferAnchorTeardown && typeof audioPlayer.addEventListener === 'function') {
                let tornDown = false;
                const finishMode1Teardown = () => {
                    if (tornDown) return;
                    tornDown = true;
                    if (window.playbackMode === 'mode1') {
                        teardownLiveAudioAnchor();
                    }
                };
                audioPlayer.addEventListener('playing', finishMode1Teardown, { once: true });
                setTimeout(finishMode1Teardown, 2500);
            } else {
                teardownLiveAudioAnchor();
            }
            cancelAutoKillWatchdog();
            if (typeof stopFocusProbe === 'function') stopFocusProbe();
            if (isPaused) {
                window.wasPausedByUser = true;
                if (typeof setPlayUI === 'function') setPlayUI(false);
                if (typeof audioPlayer !== 'undefined' && audioPlayer) {
                    if (typeof audioPlayer.instantPause === 'function') {
                        audioPlayer.instantPause();
                    } else {
                        audioPlayer.pause();
                    }
                }
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = 'paused';
                }
                if (prevMode === 'mode2' && typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer._pulseSuspendActiveSession === 'function') {
                    audioPlayer._pulseSuspendActiveSession();
                }
            } else {
                window.wasPausedByUser = false;
                if (typeof setPlayUI === 'function') setPlayUI(true);
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = 'playing';
                }
            }
        }

        if (typeof updateMediaSessionPosition === 'function') {
            const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
            const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.currentTime) || 0;
            if (isPaused) {
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    const needsRebind = (typeof shouldRepublishMetadata === 'function') && shouldRepublishMetadata();
                    if (needsRebind && typeof republishMediaMetadata === 'function') {
                        republishMediaMetadata();
                    }
                    navigator.mediaSession.playbackState = (window.wasPausedByUser && typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'paused';
                }
                // Forced single transition: Mode 2 paused left _lastSentPosition at
                // this same pos with micro-rate, so the Mode 1 guard would swallow
                // this write and SystemUI would retain playing plus micro-rate.
                // Force exactly once; settle passes below stay guarded so OEM skins
                // do not re-animate on redundant rate 1.0 writes.
                window._forceNextPosition = true;
                updateMediaSessionPosition(pos, dur, 1.0);
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'paused';
                }
                if (newMode === 'mode1' && typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    // Post-settle re-assert: anchor teardown pauses the anchor
                    // element asynchronously after this tail runs. Re-pin the
                    // honest paused state plus a fresh position once those
                    // in-flight pause events have settled, resilient to native player teardown.
                    const settleMode1Paused = () => {
                        try {
                            if (window.playbackMode !== 'mode1') return;
                            if (typeof audioPlayer === 'undefined' || !audioPlayer) return;
                            if (!audioPlayer.paused && !window.wasPausedByUser) return;
                            const anchorEl = document.getElementById("live-stream-anchor");
                            if (anchorEl && (anchorEl.srcObject || anchorEl.getAttribute('src') || !anchorEl.paused)) {
                                try {
                                    const stream = anchorEl.srcObject;
                                    if (stream && typeof stream.getAudioTracks === 'function') {
                                        stream.getAudioTracks().forEach(t => { try { t.stop(); } catch (e) {} });
                                    }
                                    try { _isInternalAnchorStop = true; anchorEl.pause(); } catch (e) {} finally { _isInternalAnchorStop = false; }
                                    anchorEl.srcObject = null;
                                    anchorEl.removeAttribute('src');
                                    if (typeof anchorEl.load === 'function') anchorEl.load();
                                } catch (e) {}
                            }
                            const probeEl = document.getElementById("focus-probe");
                            if (probeEl) {
                                try {
                                    _isProbeInternal = true;
                                    try { probeEl.pause(); } catch (e) {}
                                    probeEl.srcObject = null;
                                    probeEl.removeAttribute('src');
                                    if (typeof probeEl.load === 'function') probeEl.load();
                                    focusProbePrimed = false;
                                } catch (e) {} finally {
                                    _isProbeInternal = false;
                                }
                            }
                            if (typeof hasMediaSession !== 'undefined' && hasMediaSession && navigator.mediaSession) {
                                navigator.mediaSession.playbackState = 'paused';
                                const d3 = (audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                                updateMediaSessionPosition(audioPlayer.currentTime, d3, 1.0);
                                navigator.mediaSession.playbackState = 'paused';
                            }
                        } catch (e) {}
                    };
                    setTimeout(settleMode1Paused, 200);
                    setTimeout(settleMode1Paused, 700);
                    setTimeout(settleMode1Paused, 1500);
                }
                if (newMode === 'mode2' && typeof reassertSpoofBurst === 'function') {
                    reassertSpoofBurst();
                }
            } else {
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = 'playing';
                    const isMidSwitch = Boolean(typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.switching);
                    if (!isMidSwitch && typeof republishMediaMetadata === 'function') {
                        republishMediaMetadata();
                    }
                }
                if (!(typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.switching)) {
                    updateMediaSessionPosition(pos, dur, (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.playbackRate) || 1.0);
                }
            }
        }
    }
    window.togglePlaybackMode = togglePlaybackMode;

    let _lastSentPosition = -1;
    let _lastSentTimestamp = 0;
    let _lastSentRate = -1;
    let _lastSentDuration = -1;
    let _lastSentPausedState = null;
    let _lastSentAudioPaused = null;
    let _lastPositionCheckTimestamp = 0;
    let _lastResumeTransitionAt = 0;
    let _resumeLagOffsetSec = 0;
    let _waveResetPreTimer = null;
    let _waveResetSettleTimer = null;
    let _lastWaveResetTimestamp = 0;
    let _lastExplicitWakeRecoveryTimestamp = 0;
    let _lastMetadataNudgeTimestamp = 0;
    window._waveResetInFlight = false;

    function cancelMobileWaveRecovery() {
        if (_waveResetPreTimer) {
            clearTimeout(_waveResetPreTimer);
            _waveResetPreTimer = null;
        }
        if (_waveResetSettleTimer) {
            clearTimeout(_waveResetSettleTimer);
            _waveResetSettleTimer = null;
        }
        window._waveResetInFlight = false;
    }
    window.cancelMobileWaveRecovery = cancelMobileWaveRecovery;

    function triggerMobileWaveRecovery(reason) {
        if (typeof isMobileDevice === 'undefined' || !isMobileDevice) return false;
        if (typeof hasMediaSession === 'undefined' || !hasMediaSession || !navigator.mediaSession || !('setPositionState' in navigator.mediaSession)) return false;
        if (typeof audioPlayer === 'undefined' || !audioPlayer || !audioPlayer.src || audioPlayer.paused || window.wasPausedByUser || audioPlayer.switching || audioPlayer._pendingSeek !== null) return false;
        if (window.isCallActive || (typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine()) || window.mediaSessionDestroyed) return false;

        const now = Date.now();
        const isExplicitWake = typeof reason === 'string' && reason.length > 0 && !reason.startsWith('hidden-');
        if (isExplicitWake) {
            if ((reason === 'wake-gap' || reason === 'stale-wake' || reason === 'focus-playing') && _lastResumeTransitionAt > 0 && (now - _lastResumeTransitionAt) < 4000) {
                return false;
            }
            if (now - _lastExplicitWakeRecoveryTimestamp < 1200) {
                return false;
            }
            _lastExplicitWakeRecoveryTimestamp = now;
        } else if (window._waveResetInFlight || (now - _lastWaveResetTimestamp < 4000)) {
            return false;
        }
        _lastWaveResetTimestamp = now;
        cancelMobileWaveRecovery();
        window._waveResetInFlight = true;

        const dispatchAtomicRebind = () => {
            _waveResetPreTimer = null;
            try {
                if (typeof audioPlayer === 'undefined' || !audioPlayer || !audioPlayer.src || audioPlayer.paused || window.wasPausedByUser || audioPlayer.switching || audioPlayer._pendingSeek !== null || window.isCallActive || window.mediaSessionDestroyed || typeof hasMediaSession === 'undefined' || !hasMediaSession || !navigator.mediaSession) {
                    cancelMobileWaveRecovery();
                    return;
                }
                const current = navigator.mediaSession.metadata;
                if (current && current.title) {
                    const rawArtist = (typeof current.artist === 'string') ? current.artist : '';
                    let nextArtist;
                    if (rawArtist.endsWith('\u200B')) {
                        const stripped = rawArtist.slice(0, -1);
                        nextArtist = stripped.length > 0 ? stripped : '\u200B\u200B';
                    } else {
                        nextArtist = rawArtist + '\u200B';
                    }
                    const artList = Array.isArray(current.artwork)
                        ? current.artwork.slice()
                        : (current.artwork ? Array.from(current.artwork) : []);
                    navigator.mediaSession.metadata = new MediaMetadata({
                        title: current.title,
                        artist: nextArtist,
                        album: current.album || '',
                        artwork: artList
                    });
                    navigator.mediaSession.playbackState = 'playing';
                    _lastMetadataNudgeTimestamp = Date.now();
                } else if (typeof republishMediaMetadata === 'function') {
                    republishMediaMetadata(true);
                    navigator.mediaSession.playbackState = 'playing';
                    _lastMetadataNudgeTimestamp = Date.now();
                }
                _waveResetSettleTimer = setTimeout(() => {
                    _waveResetSettleTimer = null;
                    window._waveResetInFlight = false;
                }, 900);
            } catch (e) {
                cancelMobileWaveRecovery();
            }
        };

        // Chromium MediaNotificationController.Throttler coalesces updates within 500ms.
        // Wait for any active 500ms throttle window to clear, then emit one atomic artist
        // zero-width toggle (immediate on explicit wake, fixed 4000ms cadence when hidden),
        // holding _waveResetInFlight for 900ms (>860ms SquigglyProgress animator) before
        // resuming 1Hz position writes.
        const lastDispatch = Math.max(_lastSentTimestamp, _lastMetadataNudgeTimestamp);
        const sinceLast = (lastDispatch > 0) ? (now - lastDispatch) : 550;
        if (sinceLast >= 550) {
            dispatchAtomicRebind();
        } else {
            _waveResetPreTimer = setTimeout(dispatchAtomicRebind, 550 - sinceLast);
        }
        return true;
    }
    window.triggerMobileWaveRecovery = triggerMobileWaveRecovery;

    window.invalidatePositionCache = function() { cancelMobileWaveRecovery(); _lastSentPosition = -1; _lastSentTimestamp = 0; _lastSentRate = -1; _lastSentDuration = -1; _lastSentPausedState = null; _lastSentAudioPaused = null; _lastPositionCheckTimestamp = 0; _lastResumeTransitionAt = 0; _resumeLagOffsetSec = 0; _lastWaveResetTimestamp = Date.now(); _lastExplicitWakeRecoveryTimestamp = 0; _lastMetadataNudgeTimestamp = 0; };
    window.getLastPositionTimestamp = function() {
        if (typeof isMobileDevice !== 'undefined' && isMobileDevice) {
            return _lastSentTimestamp;
        }
        return Math.max(_lastSentTimestamp, _lastPositionCheckTimestamp);
    };
    window.getLastResumeTimestamp = function() {
        return _lastResumeTransitionAt;
    };
    window._forceNextPosition = false;

    // MediaSession Position State Management
    function updateMediaSessionPosition(forcedPosition = null, forcedDuration = null, forcedRate = null, force = false) {
        _lastPositionCheckTimestamp = Date.now();
        if (typeof hasMediaSession !== 'undefined' && hasMediaSession && 'setPositionState' in navigator.mediaSession) {
            try {
                const isForcedPosValid = typeof forcedPosition === 'number' && !isNaN(forcedPosition) && isFinite(forcedPosition);
                const isForcedDurValid = typeof forcedDuration === 'number' && !isNaN(forcedDuration) && isFinite(forcedDuration) && forcedDuration > 0;
                const isForcedRateValid = typeof forcedRate === 'number' && !isNaN(forcedRate) && isFinite(forcedRate);

                let rawDur = 0;
                if (isForcedDurValid) {
                    rawDur = forcedDuration;
                } else if (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.duration === 'number' && !isNaN(audioPlayer.duration) && isFinite(audioPlayer.duration) && audioPlayer.duration > 0) {
                    rawDur = audioPlayer.duration;
                } else if (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer._expectedDuration === 'number' && !isNaN(audioPlayer._expectedDuration) && isFinite(audioPlayer._expectedDuration) && audioPlayer._expectedDuration > 0) {
                    rawDur = audioPlayer._expectedDuration;
                } else if (typeof seekBar !== 'undefined' && seekBar && seekBar.max && isFinite(parseFloat(seekBar.max)) && parseFloat(seekBar.max) > 0) {
                    rawDur = parseFloat(seekBar.max);
                }

                if (rawDur <= 0) {
                    let activeTrack = null;
                    if (typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                        activeTrack = currentPlaylistData[globalActiveOriginalIndex];
                    } else if (typeof allDatabases !== 'undefined' && allDatabases && typeof globalActivePlaylist !== 'undefined' && allDatabases[globalActivePlaylist] && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && allDatabases[globalActivePlaylist][globalActiveOriginalIndex]) {
                        activeTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
                    } else if (typeof playQueue !== 'undefined' && Array.isArray(playQueue) && typeof queueIndex === 'number' && queueIndex >= 0 && queueIndex < playQueue.length) {
                        const qItem = playQueue[queueIndex];
                        if (typeof qItem === 'object' && qItem !== null && typeof allDatabases !== 'undefined' && allDatabases[qItem.playlist]) {
                            activeTrack = allDatabases[qItem.playlist][qItem.index];
                        } else if (typeof qItem === 'number' && typeof currentPlaylistData !== 'undefined' && currentPlaylistData) {
                            activeTrack = currentPlaylistData[qItem];
                        }
                    } else if (typeof window !== 'undefined' && window._stagedLastPlayedTrack) {
                        activeTrack = window._stagedLastPlayedTrack;
                    }

                    if (activeTrack) {
                        if (activeTrack.duration && typeof parseISODuration === 'function') {
                            const parsed = parseISODuration(activeTrack.duration);
                            if (parsed > 0) rawDur = parsed;
                        }
                        if (rawDur <= 0 && activeTrack.duration_seconds && !isNaN(activeTrack.duration_seconds)) {
                            rawDur = parseInt(activeTrack.duration_seconds, 10);
                        }
                        if (rawDur <= 0 && activeTrack.length_seconds && !isNaN(activeTrack.length_seconds)) {
                            rawDur = parseInt(activeTrack.length_seconds, 10);
                        }
                        if (rawDur <= 0 && activeTrack.approxDurationMs && !isNaN(activeTrack.approxDurationMs)) {
                            rawDur = Math.floor(parseInt(activeTrack.approxDurationMs, 10) / 1000);
                        }
                    }
                }

                const baseDur = (typeof rawDur === 'number' && !isNaN(rawDur) && isFinite(rawDur) && rawDur > 0) ? rawDur : 0;
                const pos = isForcedPosValid ? forcedPosition : ((typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.currentTime === 'number' && isFinite(audioPlayer.currentTime) && audioPlayer.currentTime >= 0 ? audioPlayer.currentTime : 0));
                
                const isBuffering = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer._pendingSeek !== null || audioPlayer.switching || audioPlayer._isBufferStalled));
                const isPaused = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.paused || window.wasPausedByUser)) || (typeof audioPlayer === 'undefined' || !audioPlayer || !audioPlayer.src);
                const isSeeking = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer._pendingSeek !== null);
                const dur = baseDur;

                let rate;
                if (isForcedRateValid && forcedRate > 0) {
                    rate = forcedRate;
                } else if (isPaused && (typeof window.playbackMode !== 'undefined' && window.playbackMode === 'mode2')) {
                    if (window.isBtDisconnected || (window.mode2HonestInterruptPause && window._wasExternallyInterrupted && !window.wasPausedByUser)) {
                        rate = 1.0;
                    } else {
                        // Spoofed pause: OS advances the card seekbar by rate while
                        // state reads 'playing', so freeze it with a near-zero rate
                        // (0 is rejected by setPositionState; hence the micro-rate).
                        // Scoped strictly to mode2-paused; Mode 1 falls through to 1.0x.
                        rate = 0.00001;
                    }
                } else if (isBuffering) {
                    // Buffer stall / track transition freeze: OS interpolates position
                    // if rate > 0, so freeze with W3C-compliant micro-rate while buffering.
                    rate = 0.00001;
                } else if (!isPaused) {
                    // While audio is actively playing, rate must strictly reflect
                    // audioPlayer playbackRate (nominally 1.0) so SystemUI wave
                    // animation animates dynamically and never enters ghost freeze.
                    rate = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.playbackRate) || 1.0;
                } else if (navigator.mediaSession.playbackState === 'paused' || isPaused) {
                    // Mode 1 paused: rate is 1.0 per W3C MediaSession spec.
                    // Android SystemUI gates wave animation strictly on playbackState == STATE_PLAYING.
                    rate = 1.0;
                } else {
                    rate = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.playbackRate) || 1.0;
                }
                if (isBuffering && !window.wasPausedByUser && !(typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer._preventAutoplay) && rate > 0.001) {
                    rate = 0.00001;
                }

                const validRate = (typeof rate === 'number' && !isNaN(rate) && isFinite(rate) && rate > 0) ? rate : 1.0;
                const isRateShift = (_lastSentRate > 0 && Math.abs(validRate - _lastSentRate) > 0.001);

                // Position stability and monotonic guard (bypassed exactly once when
                // window._forceNextPosition is set or force=true: unlock anchors and
                // mode-switch transitions must reach SystemUI even if unchanged):
                // 1. Live playback: drop backwards position jumps (> 0.5s within 3000ms),
                //    same-position fresh-timestamp rewrites (delta < 0.25s within 1500ms),
                //    and wild forward jumps (> 3.0s within 1500ms) unless actively seeking.
                //    Backwards discontinuities or stall-asserts cancel Android SystemUI's SquigglyProgress wave animator.
                const isExplicitUnlockForce = (typeof window._forceNextPosition !== 'undefined' && window._forceNextPosition === true);
                const forceBypass = (force === true) || (typeof window._forceNextPosition !== 'undefined' && window._forceNextPosition === true);
                if (forceBypass) {
                    window._forceNextPosition = false;
                }
                // Treat pre-.play() resume/startup calls (where prior state is not active
                // playing, playbackState is already 'playing', forcedRate > 0.001, and
                // user pause is cleared) as unpaused so the ensuing synchronous 'play'
                // event does not trigger a false isPausedStateShift and slip a duplicate
                // IPC into Chromium's 500ms MediaNotificationController Throttler.
                const declaredPlayingWithRate = (_lastSentPausedState !== false && isForcedRateValid && forcedRate > 0.001 && !window.wasPausedByUser && typeof navigator !== 'undefined' && navigator.mediaSession && navigator.mediaSession.playbackState === 'playing');
                const effectivePausedForState = declaredPlayingWithRate ? false : isPaused;
                const currentAudioPaused = !!(typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused);
                const isAudioPauseShift = (_lastSentAudioPaused === false && currentAudioPaused);
                const isPausedStateShift = (_lastSentPausedState !== null && effectivePausedForState !== _lastSentPausedState);
                const isDurationShift = (_lastSentDuration > 0 && dur > 0 && Math.abs(dur - _lastSentDuration) > 1.5);
                const elapsedSinceLastSent = (_lastSentTimestamp > 0) ? (Date.now() - _lastSentTimestamp) : Infinity;

                // Coalesce duplicate non-explicit force=true calls during startup/resume
                // (play + playing + syncDuration + safePlay + syncResumedPlaybackState + async artwork)
                // inside Chrome's 500ms Throttler + 1.5s resume settle window when pause state,
                // rate, duration, and seeking have not shifted and position has not jumped past projection.
                const withinResumeSettle = (_lastResumeTransitionAt > 0 && (Date.now() - _lastResumeTransitionAt) < 1500);
                const isPlayingResumeForce = () => {
                    if (!(forceBypass && validRate > 0.001 && !isExplicitUnlockForce && !isRateShift && !isPausedStateShift && !isAudioPauseShift && !isDurationShift && !isSeeking && _lastSentPosition >= 0)) {
                        return false;
                    }
                    const projectedForce = _lastSentPosition + (elapsedSinceLastSent * 0.001 * validRate);
                    return Math.abs(pos - projectedForce) < 0.35 || (withinResumeSettle && pos >= _lastSentPosition - 0.15 && pos <= projectedForce + 0.35);
                };
                if (forceBypass && validRate > 0.001 && !isExplicitUnlockForce && !isRateShift && !isPausedStateShift && !isAudioPauseShift && !isDurationShift && !isSeeking && _lastSentPosition >= 0 && elapsedSinceLastSent < 1200) {
                    if (isPlayingResumeForce()) {
                        return;
                    }
                } else if (withinResumeSettle && isPlayingResumeForce()) {
                    return;
                }
                if (forceBypass) {
                    cancelMobileWaveRecovery();
                } else if (window._waveResetInFlight) {
                    return;
                }
                const nowCheck = Date.now();
                const rawPos = pos;
                if (!forceBypass && !isRateShift && !isPaused && !isBuffering && !isSeeking && _lastSentPosition >= 0) {
                    if (_lastSentDuration > 0 && dur > 0 && Math.abs(dur - _lastSentDuration) > 1.0) {
                        // Duration shift detected: allow refresh
                    } else {
                        const elapsed = nowCheck - _lastSentTimestamp;
                        const pos = (_resumeLagOffsetSec > 0 && validRate === 1.0 && dur > 0) ? Math.min(dur, rawPos + _resumeLagOffsetSec) : rawPos;
                        if (pos < _lastSentPosition - 0.5 && elapsed < 3000) {
                            return;
                        }
                        if (elapsed < 850) {
                            return;
                        }
                        // Hold non-forced timeupdate IPCs through the 1.5s post-resume
                        // settle window (Chrome's 500ms Throttler + SystemUI 860ms wave animator)
                        // so delayed AudioTrack/A2DP ticks do not fire a ~900ms jump.
                        if (_lastResumeTransitionAt > 0 && (nowCheck - _lastResumeTransitionAt) < 1500 && Math.abs(rawPos - _lastSentPosition) < 2.5) {
                            return;
                        }
                        const projected = _lastSentPosition + (elapsed * 0.001 * validRate);
                        const drift = Math.abs(pos - projected);
                        if (elapsed < 1500 && Math.abs(pos - _lastSentPosition) < 0.25 && drift < 0.35) {
                            return;
                        }
                        const isMobile = (typeof isMobileDevice !== 'undefined' && isMobileDevice);
                        if (drift <= 1.5) {
                            if (!isMobile) {
                                return;
                            }
                        }
                    }
                }

                // 2. Mode 1 paused: drop redundant position rewrites when position is unchanged (< 0.25s).
                //    Re-sending rate 1.0 position updates after pausing re-animates the wave on OEM skins (OneUI/ColorOS).
                //    Forced transitions (mode-switch) bypass this once via forceBypass above.
                if (!forceBypass && !isRateShift && isPaused && (typeof window.playbackMode !== 'undefined' && window.playbackMode === 'mode1') && !isSeeking && _lastSentPosition >= 0) {
                    if (Math.abs(pos - _lastSentPosition) < 0.25) {
                        return;
                    }
                }
                if (!forceBypass && !isRateShift && !isDurationShift && isSeeking && validRate <= 0.001 && _lastSentPosition >= 0 && elapsedSinceLastSent < 1500) {
                    if (Math.abs(pos - _lastSentPosition) < 0.25) {
                        return;
                    }
                }

                if (!isNaN(dur) && isFinite(dur) && dur > 0 && !isNaN(pos) && isFinite(pos) && pos >= 0) {
                    let validPos = Math.max(0, Math.min(pos, dur));
                    if (forceBypass || isSeeking || isBuffering || isPaused || isRateShift || validRate !== 1.0) {
                        _resumeLagOffsetSec = 0;
                    }
                    if (!forceBypass && !isPaused && !isSeeking && !isBuffering && validRate === 1.0 && _lastSentPosition >= 0) {
                        const elapsedSinceLast = nowCheck - _lastSentTimestamp;
                        if (elapsedSinceLast < 1500) {
                            const projected = _lastSentPosition + (elapsedSinceLast * 0.001 * validRate);
                            if (Math.abs(validPos - projected) < 0.25) {
                                validPos = Math.max(0, Math.min(projected, dur));
                            }
                        }
                        const projectedNow = _lastSentPosition + (elapsedSinceLast * 0.001 * validRate);
                        if (_resumeLagOffsetSec === 0 && _lastResumeTransitionAt > 0 && (nowCheck - _lastResumeTransitionAt) < 5000 && validPos >= _lastSentPosition + 0.10 && projectedNow > validPos) {
                            const startupLag = projectedNow - validPos;
                            if (startupLag >= 0.01 && startupLag <= 1.50) {
                                _resumeLagOffsetSec = startupLag;
                            }
                        }
                        if (_resumeLagOffsetSec > 0) {
                            const biasedPos = Math.min(dur, validPos + _resumeLagOffsetSec);
                            if (Math.abs(biasedPos - projectedNow) < 0.35) {
                                validPos = Math.max(0, Math.min(projectedNow, dur));
                            } else {
                                _resumeLagOffsetSec = 0;
                            }
                        }
                        if (elapsedSinceLast < 1000 && validPos < _lastSentPosition) {
                            validPos = _lastSentPosition;
                        }
                    }
                    const isResumingToLive = validRate > 0.001 && !effectivePausedForState && (
                        _lastSentPausedState === true ||
                        _lastSentPausedState === null ||
                        (_lastSentRate > 0 && _lastSentRate <= 0.001)
                    );
                    navigator.mediaSession.setPositionState({
                        duration: dur,
                        playbackRate: validRate,
                        position: validPos
                    });
                    const committedAt = Date.now();
                    if (effectivePausedForState || validRate <= 0.001) {
                        _lastResumeTransitionAt = 0;
                        _resumeLagOffsetSec = 0;
                    } else if (isResumingToLive) {
                        _lastResumeTransitionAt = committedAt;
                        _resumeLagOffsetSec = 0;
                        _lastWaveResetTimestamp = committedAt;
                    }
                    _lastSentPosition = validPos;
                    _lastSentTimestamp = committedAt;
                    _lastSentRate = validRate;
                    _lastSentDuration = dur;
                    _lastSentPausedState = effectivePausedForState;
                    _lastSentAudioPaused = currentAudioPaused;
                    return;
                }
                return;
            } catch (e) {
                return;
            }
        }
        return;
    }
    window.updateMediaSessionPosition = updateMediaSessionPosition;

    // Re-publish the stored song info as a fresh object so the notification
    // card returns even if the browser dismissed the previous session
    // (e.g. long call with a frozen page: first code that runs re-announces).
    let lastValidMetadata = null;
    function republishMediaMetadata() {
        const skipPositionSync = (arguments && arguments[1] === true) || (typeof window._skipNextRepublishPositionSync !== 'undefined' && window._skipNextRepublishPositionSync === true);
        if (typeof window._skipNextRepublishPositionSync !== 'undefined') window._skipNextRepublishPositionSync = false;
        if (typeof hasMediaSession !== 'undefined' && hasMediaSession && navigator.mediaSession) {
            try {
                const forceBreakDedup = (arguments && arguments[0] === true) || (typeof window._forceNextMetadata !== 'undefined' && window._forceNextMetadata === true);
                if (typeof window._forceNextMetadata !== 'undefined') window._forceNextMetadata = false;

                const current = navigator.mediaSession.metadata;
                if (current && current.title) {
                    lastValidMetadata = {
                        title: current.title,
                        artist: current.artist,
                        album: current.album,
                        artwork: current.artwork
                    };
                }

                const syncAfterRepublish = () => {
                    try {
                        const curPos = (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.currentTime === 'number' && isFinite(audioPlayer.currentTime) && audioPlayer.currentTime >= 0) ? audioPlayer.currentTime : 0;
                        let dur = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                        if (dur <= 0) {
                            if (typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                                const tr = currentPlaylistData[globalActiveOriginalIndex];
                                if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                                if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                                if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                                if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
                            }
                            if (dur <= 0 && typeof allDatabases !== 'undefined' && allDatabases && typeof globalActivePlaylist !== 'undefined' && allDatabases[globalActivePlaylist] && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && allDatabases[globalActivePlaylist][globalActiveOriginalIndex]) {
                                const tr = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
                                if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                                if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                                if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                                if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
                            }
                        }
                        if (dur > 0 && typeof updateMediaSessionPosition === 'function') {
                            updateMediaSessionPosition(curPos, dur, null, true);
                        }
                    } catch (e) {}
                };

                if (forceBreakDedup) {
                    try {
                        navigator.mediaSession.metadata = null;
                    } catch (e) {}
                }

                let activeTrack = null;
                if (typeof allDatabases !== 'undefined' && typeof globalActivePlaylist !== 'undefined' && allDatabases[globalActivePlaylist] && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && allDatabases[globalActivePlaylist][globalActiveOriginalIndex]) {
                    activeTrack = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
                }
                const activeTitle = activeTrack ? activeTrack.title : null;
                const activeKey = activeTrack ? (activeTrack.id || activeTrack.title) : null;
                const isMetadataKeyMatch = !activeKey || !window.lastPublishedTrackKey || activeKey === window.lastPublishedTrackKey;

                let didRepublish = false;
                if (current && current.title && (!activeTitle || (current.title === activeTitle && isMetadataKeyMatch))) {
                    if (forceBreakDedup || (typeof shouldRepublishMetadata === 'function' && shouldRepublishMetadata())) {
                        navigator.mediaSession.metadata = new MediaMetadata({
                            title: current.title,
                            artist: current.artist,
                            album: current.album,
                            artwork: current.artwork
                        });
                        didRepublish = true;
                    }
                } else if (lastValidMetadata && (!activeTitle || (lastValidMetadata.title === activeTitle && isMetadataKeyMatch))) {
                    if (forceBreakDedup || (typeof shouldRepublishMetadata === 'function' && shouldRepublishMetadata())) {
                        navigator.mediaSession.metadata = new MediaMetadata({
                            title: lastValidMetadata.title,
                            artist: lastValidMetadata.artist,
                            album: lastValidMetadata.album,
                            artwork: lastValidMetadata.artwork
                        });
                        didRepublish = true;
                    }
                } else if (activeTrack && typeof window.publishTrackMetadata === 'function') {
                    const thumbUrl = (typeof getThumbUrl === 'function') ? getThumbUrl(activeTrack) : (activeTrack.thumbnail || '');
                    window.publishTrackMetadata(activeTrack, thumbUrl, globalActiveOriginalIndex);
                    didRepublish = true;
                }
                if (didRepublish) {
                    if (forceBreakDedup) {
                        window._forceNextPosition = true;
                    }
                    if (!skipPositionSync) {
                        syncAfterRepublish();
                    }
                }
            } catch (e) {}
        }
    }
    window.republishMediaMetadata = republishMediaMetadata;

    window.lastPublishedTrackKey = window.lastPublishedTrackKey || null;

    function shouldRepublishMetadata(reason) {
        try {
            if (window.mediaSessionDestroyed) return true;
            const md = (typeof navigator !== 'undefined' && navigator.mediaSession) ? navigator.mediaSession.metadata : null;
            if (!md || !md.title) return true;
            if (typeof globalActivePlaylist !== 'undefined' && typeof globalActiveOriginalIndex === 'number'
                && typeof allDatabases !== 'undefined' && allDatabases[globalActivePlaylist]) {
                const track = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
                const key = track ? (track.id || track.title) : null;
                if (key && window.lastPublishedTrackKey && key !== window.lastPublishedTrackKey) return true;
                if (key && md.title !== track.title) return true;
            }
            return false;
        } catch (e) {
            return false;
        }
    }
    window.shouldRepublishMetadata = shouldRepublishMetadata;

    let _lastForegroundResyncTimestamp = 0;
    let _resyncFollowerTimeout = null;
    window.resetForegroundResyncDebounce = function() {
        _lastForegroundResyncTimestamp = 0;
        cancelMobileWaveRecovery();
        if (_resyncFollowerTimeout) {
            clearTimeout(_resyncFollowerTimeout);
            _resyncFollowerTimeout = null;
        }
    };

    function resyncMediaSessionOnForeground(reason) {
        if (typeof hasMediaSession === 'undefined' || !hasMediaSession || !navigator.mediaSession) return;
        if (typeof audioPlayer === 'undefined' || !audioPlayer) return;
        if (window.isCallActive) return;
        if (audioPlayer.switching) {
            setTimeout(() => {
                if (!audioPlayer.switching) resyncMediaSessionOnForeground(reason + ':deferred');
            }, 500);
            return;
        }

        const now = Date.now();
        if (now - _lastForegroundResyncTimestamp < 1500) {
            return;
        }
        _lastForegroundResyncTimestamp = now;

        if (_resyncFollowerTimeout) {
            clearTimeout(_resyncFollowerTimeout);
            _resyncFollowerTimeout = null;
        }

        const isPaused = audioPlayer.paused || window.wasPausedByUser;
        if (!isPaused) {
            const isUnlockPlaying = typeof reason === 'string' && (reason.startsWith('unlock-playing') || reason.startsWith('pageshow-playing') || reason.startsWith('focus-playing'));
            const needsRebind = (typeof shouldRepublishMetadata === 'function') && shouldRepublishMetadata();
            if (reason === 'focus-playing' && !needsRebind && _lastResumeTransitionAt > 0 && (now - _lastResumeTransitionAt) < 4000) {
                return;
            }
            // Foreground re-anchor: When metadata is healthy and unchanged, do NOT
            // re-assign navigator.mediaSession.metadata, as rebinding in Android SystemUI
            // resets SquigglyProgress and triggers an 860ms ValueAnimator (0f->1f wave
            // height expansion) that freezes the wave animation for ~1s on unlock.
            // On mobile wake/unlock transitions (when healthy metadata does not already need
            // a full rebind), fire one throttler-aligned atomic artist zero-width toggle so
            // SystemUI restarts SquigglyProgress immediately alongside the 4s hidden cadence.
            try {
                if (needsRebind && typeof republishMediaMetadata === 'function') {
                    republishMediaMetadata(true);
                }
            } catch (e) {}
            try {
                navigator.mediaSession.playbackState = 'playing';
            } catch (e) {}
            const waveRecoveryStarted = (isUnlockPlaying && !needsRebind && typeof triggerMobileWaveRecovery === 'function')
                ? triggerMobileWaveRecovery(reason)
                : false;
            if (!waveRecoveryStarted) {
                try {
                    window._forceNextPosition = true;
                    const dur = audioPlayer.duration || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    updateMediaSessionPosition(audioPlayer.currentTime, dur, (audioPlayer && audioPlayer.playbackRate) || 1.0, true);
                } catch (e) {}
                _resyncFollowerTimeout = setTimeout(() => {
                    _resyncFollowerTimeout = null;
                    try {
                        if (window._waveResetInFlight) return;
                        if (audioPlayer.paused || audioPlayer.switching) return;
                        if (typeof hasMediaSession === 'undefined' || !hasMediaSession) return;
                        navigator.mediaSession.playbackState = 'playing';
                        window._forceNextPosition = true;
                        const d2 = audioPlayer.duration || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                        updateMediaSessionPosition(audioPlayer.currentTime, d2, (audioPlayer && audioPlayer.playbackRate) || 1.0, true);
                    } catch (e) {}
                }, 600);
            }
            // The resumed 1Hz timeupdate owns position from here.
            return;
        }

        if (shouldRepublishMetadata() && typeof republishMediaMetadata === 'function') {
            republishMediaMetadata();
        }

        navigator.mediaSession.playbackState = (window.playbackMode === 'mode2' && !window.mode2HonestInterruptPause && window._wasExternallyInterrupted && !window.wasPausedByUser)
            ? 'playing'
            : ((typeof window.declaredPausedState === 'function')
                ? window.declaredPausedState() : 'paused');

        const dur = audioPlayer.duration || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
        updateMediaSessionPosition(audioPlayer.currentTime, dur);
    }
    window.resyncMediaSessionOnForeground = resyncMediaSessionOnForeground;

    // Spoof re-assert burst: when an external app takes audio focus (calls or video),
    // Chromium's native Android C++ engine asynchronously rewrites the declared state
    // to 'paused' or hides the notification card on AUDIOFOCUS_LOSS (native override race).
    // Re-asserting 'playing' and re-publishing metadata over a progressive burst (~3s)
    // guarantees that the web app wins the race against the native thread, resurrecting
    // the card if evicted (Occasion 3) and preserving playbackState = 'playing' (Occasion 4).
    function reassertSpoofBurst() {
        if (window.playbackMode !== 'mode2' || !window.wasPausedByUser) return;
        clearSpoofBurst();
        let n = 0;
        const delays = [150, 400, 800, 1500, 2500];
        const tick = () => {
            try {
                if (window.playbackMode !== 'mode2' || !window.wasPausedByUser) return;
                if (typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused) return;
                const isRecentBtDisconnect = (typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);
                if (window.isCallActive || isRecentBtDisconnect) return;
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    if (window.playbackMode === 'mode2' && typeof startLiveAudioAnchor === 'function') {
                        startLiveAudioAnchor();
                    }
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'playing';
                    if (typeof republishMediaMetadata === 'function') {
                        republishMediaMetadata();
                    }
                    if (typeof updateMediaSessionPosition === 'function' && typeof audioPlayer !== 'undefined' && audioPlayer) {
                        const dur = audioPlayer.duration || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                        updateMediaSessionPosition(audioPlayer.currentTime, dur, 0.00001, true);
                    }
                }
            } catch (e) {}
            if (++n < delays.length) {
                _spoofBurstTimer = setTimeout(tick, delays[n] - delays[n - 1]);
            } else {
                _spoofBurstTimer = null;
            }
        };
        _spoofBurstTimer = setTimeout(tick, delays[0]);
    }
    window.reassertSpoofBurst = reassertSpoofBurst;

    // BT disconnect detection: track device changes to prevent speaker bleed
    window.lastBtDisconnectTime = 0;
    let knownOutputCount = 0;

    if (typeof navigator.mediaDevices !== 'undefined' && navigator.mediaDevices.enumerateDevices) {
        navigator.mediaDevices.enumerateDevices().then(d => {
            knownOutputCount = d.filter(x => x.kind === 'audiooutput').length;
        }).catch(() => {});

        if (navigator.mediaDevices.addEventListener) {
            navigator.mediaDevices.addEventListener('devicechange', () => {
                navigator.mediaDevices.enumerateDevices().then(devices => {
                    const newCount = devices.filter(d => d.kind === 'audiooutput').length;
                    if (typeof window._logInterruptDiag === 'function') {
                        window._logInterruptDiag('media:devicechange', {
                            prevCount: knownOutputCount,
                            newCount,
                            branch: window.isCallActive ? 'call-end' : (newCount < knownOutputCount ? 'route-loss' : (newCount > knownOutputCount ? 'route-add' : 'unchanged')),
                        });
                    }
                    if (window.isCallActive) {
                        window.isCallActive = false;
                        window.lastCallEndTime = Date.now();
                        if (window.wasPlayingBeforeCall && !window.wasPausedByUser && typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused && !audioPlayer.switching) {
                            // Single deferred resume: let telecom -> media routing settle before opening the stream (no dual-fire pop)
                            setTimeout(() => {
                                if (!window.isCallActive && window.wasPlayingBeforeCall && !window.wasPausedByUser && audioPlayer && audioPlayer.paused) {
                                    if (typeof window.invalidatePositionCache === 'function') window.invalidatePositionCache();
                                    window._forceNextPosition = true;
                                    // Resurrect evicted MediaNotification card after long-call OS eviction.
                                    // Passing true breaks Chromium C++ SetMetadata deduplication by setting metadata to null
                                    // first, forcing OnMediaSessionMetadataChanged Mojo IPC to Android MediaNotificationManager.
                                    if (typeof republishMediaMetadata === 'function') republishMediaMetadata(true);
                                    if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                                        navigator.mediaSession.playbackState = 'playing';
                                    }
                                    const dur = (audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                                    if (typeof updateMediaSessionPosition === 'function') {
                                        updateMediaSessionPosition(audioPlayer.currentTime, dur, (audioPlayer && audioPlayer.playbackRate) || 1.0, true);
                                    }
                                    audioPlayer.play().catch(() => {});
                                }
                            }, 150);
                            if (typeof republishMediaMetadata === 'function') republishMediaMetadata();
                        } else if (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.paused && !audioPlayer.switching) {
                            // Staying paused after hangup (occasion 2): the call-start
                            // path stopped the anchor, so re-arm keepalive here or
                            // Mode 2 silently loses its pin. Zero leak risk: the
                            // anchor is mathematical silence (gain 0). Re-spoof too:
                            // a probe suspend during the call may have honestly
                            // dropped the state mid-call.
                            if (typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
                            if (typeof startFocusProbe === 'function') startFocusProbe();
                            if (typeof armAutoKillWatchdog === 'function') armAutoKillWatchdog();
                            if (typeof startAnchorHeartbeat === 'function') startAnchorHeartbeat();
                            if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                                navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                                    ? window.declaredPausedState() : 'playing';
                            }
                            if (typeof republishMediaMetadata === 'function') republishMediaMetadata();
                        }
                    } else if (newCount < knownOutputCount) {
                        // Route loss / Bluetooth disconnect: audio output route removed
                        window.isBtDisconnected = true;
                        window.lastBtDisconnectTime = Date.now();
                        window.isCallActive = false;
                        window.wasPausedByUser = true;
                        window._wasExternallyInterrupted = false;
                        window.wasPlayingBeforeCall = false;
                        if (anchorStartTimer) {
                            clearTimeout(anchorStartTimer);
                            anchorStartTimer = null;
                        }
                        if (typeof audioPlayer !== 'undefined' && audioPlayer) {
                            if (typeof audioPlayer.instantPause === 'function') {
                                audioPlayer.instantPause();
                            } else {
                                audioPlayer.pause();
                            }
                        }
                        if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                        stopLiveAudioAnchor();
                        teardownLiveAudioAnchor();
                        cancelAutoKillWatchdog();
                        if (typeof stopFocusProbe === 'function') stopFocusProbe();
                        if (typeof setPlayUI === 'function') setPlayUI(false);
                        if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                            navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                                ? window.declaredPausedState() : 'paused';
                            if (navigator.mediaSession.metadata) {
                                try {
                                    navigator.mediaSession.metadata = new MediaMetadata({
                                        title: navigator.mediaSession.metadata.title,
                                        artist: navigator.mediaSession.metadata.artist,
                                        album: navigator.mediaSession.metadata.album,
                                        artwork: navigator.mediaSession.metadata.artwork
                                    });
                                } catch (e) {}
                            }
                            const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                            const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.currentTime) || 0;
                            window._forceNextPosition = true;
                            if (typeof updateMediaSessionPosition === 'function') {
                                updateMediaSessionPosition(pos, dur, 1.0);
                            }
                        }
                    } else if (newCount > knownOutputCount) {
                        // Audio output route added (e.g. Bluetooth headset or earbuds connected).
                        // Do not latch isCallActive or pause playback; update count directly.
                        knownOutputCount = newCount;
                        window.isBtDisconnected = false;
                        window.lastBtDisconnectTime = 0;
                        window.wasPausedByUser = false;
                    }
                    knownOutputCount = newCount;
                }).catch(() => {});
            });
        }
    }

    // Connect audioPlayer play/pause events to anchor and watchdog
    if (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.addEventListener) {
        audioPlayer.addEventListener('play', () => {
            const _msBlocked = Boolean(window.isCallActive || (typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine()));
            if (typeof window._logInterruptDiag === 'function') {
                window._logInterruptDiag('ms:audio-play', {
                    blocked: _msBlocked,
                    resumingExtInt: Boolean(window._wasExternallyInterrupted),
                    inBg: (typeof document !== 'undefined' && Boolean(document.hidden)),
                });
            }
            if (_msBlocked) return;
            _lastAnchorRecycleAt = 0;
            const resumingFromExternalInterrupt = Boolean(window._wasExternallyInterrupted);
            const inBackground = (typeof document !== 'undefined' && Boolean(document.hidden));
            if (resumingFromExternalInterrupt && window.mode2HonestInterruptPause && inBackground) {
                // While backgrounded during AUDIOFOCUS_GAIN auto-resume, mirror Mode 1's
                // clean single normal_players_ state and avoid background AddOneShotPlayer ->
                // RequestSystemAudioFocus(kGain) until returning to foreground or user pause.
                window._extInterruptAnchorAwaitingForeground = true;
                window._extInterruptAnchorDeferUntil = 0;
            } else if (resumingFromExternalInterrupt) {
                window._extInterruptAnchorAwaitingForeground = false;
                window._extInterruptAnchorDeferUntil = Date.now() + 1000;
            }
            window._wasExternallyInterrupted = false;
            window.mediaSessionDestroyed = false;
            cancelMobileWaveRecovery();
            _lastWaveResetTimestamp = Date.now();
            clearSpoofBurst();
            if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
            if (anchorStartTimer) {
                clearTimeout(anchorStartTimer);
                anchorStartTimer = null;
            }
            if (_extInterruptAnchorTimer) {
                clearTimeout(_extInterruptAnchorTimer);
                _extInterruptAnchorTimer = null;
            }
            if (window.playbackMode === 'mode2' && window._extInterruptAnchorAwaitingForeground) {
                const _bgAnchor = document.getElementById("live-stream-anchor");
                if (_bgAnchor && (_bgAnchor.srcObject || !_bgAnchor.paused)) {
                    _isInternalAnchorStop = true;
                    try { _bgAnchor.pause(); } catch (e) {}
                    try { _bgAnchor.srcObject = null; _bgAnchor.load(); } catch (e) {}
                    setTimeout(() => { _isInternalAnchorStop = false; }, 200);
                }
            }
            // Always-on anchor in Mode 2 (idempotent start); Mode 1 stops.
            if (window.playbackMode === 'mode2') {
                if (typeof startLiveAudioAnchor === 'function') {
                    const _anchor = document.getElementById("live-stream-anchor");
                    if (!_anchor || _anchor.paused) {
                        startLiveAudioAnchor();
                    }
                }
            } else if (typeof stopLiveAudioAnchor === 'function') {
                stopLiveAudioAnchor();
            }
            cancelAutoKillWatchdog();
            if (typeof stopFocusProbe === 'function') stopFocusProbe();
            if (typeof hasMediaSession !== 'undefined' && hasMediaSession && navigator.mediaSession) {
                navigator.mediaSession.playbackState = 'playing';
            }
            if (typeof republishMediaMetadata === 'function') {
                // Preserve active MediaMetadata/artwork across post-interrupt resume
                // so MediaSessionHelper/MediaNotificationController never rebuilds with
                // cleared artwork inside the 500ms Throttler window; republish only when
                // shouldRepublishMetadata() detects missing or destroyed metadata.
                republishMediaMetadata();
            }
        });
        audioPlayer.addEventListener('pause', () => {
            if (typeof audioPlayer !== 'undefined' && audioPlayer && ((audioPlayer.switching && !window.wasPausedByUser) || (audioPlayer._pendingSeek !== null && !window.wasPausedByUser))) return;
            cancelMobileWaveRecovery();
            if (anchorStartTimer) {
                clearTimeout(anchorStartTimer);
                anchorStartTimer = null;
            }
            if (_extInterruptAnchorTimer) {
                clearTimeout(_extInterruptAnchorTimer);
                _extInterruptAnchorTimer = null;
            }
            const isRecentBtDisconnect = (typeof window.lastBtDisconnectTime === 'number' && Date.now() - window.lastBtDisconnectTime < 2500);

            if (window.playbackMode === 'mode2' && !window.isCallActive && !isRecentBtDisconnect) {
                if (window.wasPausedByUser) {
                    window._wasExternallyInterrupted = false;
                    // Mode 2 user pause: seamless handover ensures anchor is actively and
                    // synchronously running without any pause gap.
                    window.mediaSessionDestroyed = false;
                    const _anchor = document.getElementById("live-stream-anchor");
                    if (!_anchor || _anchor.paused) {
                        startLiveAudioAnchor();
                    }
                    armAutoKillWatchdog();
                    if (typeof startAnchorHeartbeat === 'function') startAnchorHeartbeat(0);
                } else {
                    // Mode 2 external interrupt: enforce single-player isolation
                    window._wasExternallyInterrupted = true;
                    window.wasPlayingBeforeCall = true;
                    if (typeof stopLiveAudioAnchor === 'function') stopLiveAudioAnchor();
                    if (typeof stopFocusProbe === 'function') stopFocusProbe();
                    if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                    if (typeof clearSpoofBurst === 'function') clearSpoofBurst();
                    if (window.mode2HonestInterruptPause) {
                        if (typeof cancelAutoKillWatchdog === 'function') cancelAutoKillWatchdog();
                        if (liveAudioContext && liveAudioContext.state === 'running') {
                            try { liveAudioContext.suspend().catch(() => {}); } catch (e) {}
                        }
                        if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                            navigator.mediaSession.playbackState = 'paused';
                            const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                            if (typeof updateMediaSessionPosition === 'function') {
                                updateMediaSessionPosition(audioPlayer.currentTime, dur, 1.0, true);
                            }
                        }
                    }
                }
            } else {
                window._wasExternallyInterrupted = false;
                if (isRecentBtDisconnect) {
                    window.wasPausedByUser = true;
                    window.wasPlayingBeforeCall = false;
                } else if (!window.wasPausedByUser) {
                    window.wasPlayingBeforeCall = true;
                }
                if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                if (typeof stopLiveAudioAnchor === 'function') stopLiveAudioAnchor();
                if (typeof stopFocusProbe === 'function') stopFocusProbe();
                if (typeof clearSpoofBurst === 'function') clearSpoofBurst();
                cancelAutoKillWatchdog();
            }
        });
        audioPlayer.addEventListener('pause', () => {
            if (typeof window._logInterruptDiag === 'function') {
                window._logInterruptDiag('ms:audio-pause-post');
            }
        });
    }

    // Roll back optimistic UI / MediaSession state if playback fails permanently on resume
    function rollbackFailedResumeState() {
        if (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.switching || !audioPlayer._currentUrl || (!audioPlayer.paused && !window.wasPausedByUser))) {
            return;
        }
        if (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer._cancelPendingPauseFade === 'function') {
            audioPlayer._cancelPendingPauseFade();
        }
        window.wasPausedByUser = true;
        window._wasExternallyInterrupted = false;
        window.wasPlayingBeforeCall = false;
        if (typeof setPlayUI === 'function') setPlayUI(false);
        if (typeof stopLiveAudioAnchor === 'function') stopLiveAudioAnchor();
        if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
            navigator.mediaSession.playbackState = 'paused';
            const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
            const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.currentTime === 'number')
                ? audioPlayer.currentTime
                : 0;
            if (typeof updateMediaSessionPosition === 'function') {
                updateMediaSessionPosition(pos, dur, 1.0, true);
            }
        }
    }
    window.rollbackFailedResumeState = rollbackFailedResumeState;

    function syncResumedPlaybackState(fallbackDur) {
        try {
            if (!audioPlayer || window.wasPausedByUser || audioPlayer.paused) return;
            if (audioPlayer.switching || audioPlayer._pendingSeek !== null || audioPlayer._isBufferStalled) return;
            if (typeof republishMediaMetadata === 'function') {
                window._skipNextRepublishPositionSync = true;
                republishMediaMetadata();
            }
            if (typeof updateMediaSessionPosition === 'function' && audioPlayer) {
                const _rd = audioPlayer.duration || fallbackDur || 0;
                updateMediaSessionPosition(audioPlayer.currentTime, _rd, 1.0, true);
            }
        } catch (e) {}
    }

    // Retry transient audio focus / autoplay rejections briefly after an authorized resume
    function retryPausedPlayOnError() {
        const expectedRetrySeq = (typeof audioPlayer !== 'undefined' && audioPlayer) ? audioPlayer._playSeq : 0;
        const canRetryPlay = () => (
            audioPlayer && audioPlayer._playSeq === expectedRetrySeq && audioPlayer.paused && !window.wasPausedByUser &&
            !window.isCallActive &&
            !(typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine())
        );
        const onRetrySuccess = () => {
            if (!audioPlayer || audioPlayer._playSeq !== expectedRetrySeq || window.wasPausedByUser) return;
            if (window.playbackMode === 'mode2' && !window.wasPausedByUser && !window.isBtDisconnected) {
                try {
                    const _retryAnchorEl = document.getElementById("live-stream-anchor");
                    if ((!_retryAnchorEl || _retryAnchorEl.paused) && typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
                } catch (e) {}
            }
            syncResumedPlaybackState(0);
        };
        const failRollback = () => {
            if (!audioPlayer || audioPlayer._playSeq !== expectedRetrySeq || window.wasPausedByUser) return;
            rollbackFailedResumeState();
        };
        Promise.resolve().then(() => {
            if (!canRetryPlay()) {
                if (audioPlayer && audioPlayer._playSeq === expectedRetrySeq && audioPlayer.paused && !window.wasPausedByUser) failRollback();
                return;
            }
            const p1 = audioPlayer.play();
            if (p1 && p1.then) {
                p1.then(onRetrySuccess).catch(() => {
                    setTimeout(() => {
                        if (!canRetryPlay()) {
                            if (audioPlayer && audioPlayer._playSeq === expectedRetrySeq && audioPlayer.paused && !window.wasPausedByUser) failRollback();
                            return;
                        }
                        const p2 = audioPlayer.play();
                        if (p2 && p2.then) {
                            p2.then(onRetrySuccess).catch(failRollback);
                        } else if (audioPlayer && audioPlayer.paused) {
                            failRollback();
                        }
                    }, 60);
                });
            }
        });
    }

    // Media Session Global Action Handlers (Bound exactly once to prevent CPU overhead on track change)
    // handlePlayAction extracted for testability; registered unconditionally
    // (withdrawing it did not change the post-steal glyph, so it stays).
    const isRecentMediaKeyAction = () => (
        typeof window._lastMediaKeyActionTime === 'number' &&
        Date.now() - window._lastMediaKeyActionTime < 400
    );

    function handlePlayAction() {
            if (isRecentMediaKeyAction()) return;
            if (typeof window._logInterruptDiag === 'function') window._logInterruptDiag('ms:action:play', { blockedByCall: Boolean(window.isCallActive), blockedByQuarantine: Boolean(typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine()) });
            if (window.isCallActive) return;
            window.mediaSessionDestroyed = false;
            window._coldStartPassiveHydration = false;
            if (typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine()) {
                return;
            }
            window._lastMediaSessionActionTime = Date.now();
            clearSpoofBurst();
            if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
            const wasExtIntResume = Boolean(window._wasExternallyInterrupted && window.mode2HonestInterruptPause);
            window._extInterruptAnchorAwaitingForeground = false;
            window._extInterruptAnchorDeferUntil = wasExtIntResume ? (Date.now() + 1000) : 0;
            window.wasPausedByUser = false;
            window._wasExternallyInterrupted = false;
            window.wasPlayingBeforeCall = true;
            window.lastBtDisconnectTime = 0;
            window.isBtDisconnected = false;
            if (audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
                audioPlayer._preventAutoplay = false;
            }
            if (typeof setPlayUI === 'function') setPlayUI(true);
            if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                navigator.mediaSession.playbackState = 'playing';
            }
            if (!audioPlayer.src) {
                if (typeof playQueue !== 'undefined' && playQueue.length > 0 && typeof queueIndex !== 'undefined' && queueIndex !== -1) {
                    executePlayback(false);
                } else if (typeof playQueue !== 'undefined' && playQueue.length > 0) {
                    queueIndex = 0;
                    executePlayback(false);
                }
                return;
            }
            const dur = (audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
            let actualTime = (audioPlayer && typeof audioPlayer.currentTime === 'number')
                ? audioPlayer.currentTime
                : 0;
            if (dur > 0 && actualTime >= dur - 0.5 && (!audioPlayer || audioPlayer._pendingSeek === null)) {
                audioPlayer.currentTime = 0;
                actualTime = 0;
                if (typeof updateTimeUI === 'function') updateTimeUI(0);
                if (typeof lyricsActive !== 'undefined' && lyricsActive && typeof updateLyricsUI === 'function') updateLyricsUI(0);
            }
            if (wasExtIntResume) window._forceNextMetadata = true;
            if (typeof republishMediaMetadata === 'function') {
                window._skipNextRepublishPositionSync = true;
                republishMediaMetadata();
            }
            if (typeof updateMediaSessionPosition === 'function') {
                updateMediaSessionPosition(actualTime, dur, 1.0, true);
            }
            if (window.playbackMode !== 'mode2' && typeof stopLiveAudioAnchor === 'function') {
                stopLiveAudioAnchor();
            }
            cancelAutoKillWatchdog();
            const playPromise = audioPlayer.play();
            const expectedPlaySeq = audioPlayer._playSeq;
            const onResumeResolved = () => {
                if (window.wasPausedByUser || (audioPlayer && audioPlayer._playSeq !== expectedPlaySeq)) return;
                // Start Mode 2 anchor after real playback resolves so suspended BT-disconnect
                // sessions let this.active claim AudioFocus before anchorEl registers.
                if (window.playbackMode === 'mode2' && !window.wasPausedByUser && !window.isBtDisconnected) {
                    try {
                        const _resumeAnchorEl = document.getElementById("live-stream-anchor");
                        if ((!_resumeAnchorEl || _resumeAnchorEl.paused) && typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
                    } catch (e) {}
                }
                syncResumedPlaybackState(dur);
            };
            if (playPromise && playPromise.then) {
                playPromise.then(() => {
                    if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                    if (window.wasPausedByUser || audioPlayer._playSeq !== expectedPlaySeq) return;
                    onResumeResolved();
                }).catch(e => {
                    if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                    if (window.wasPausedByUser || audioPlayer._playSeq !== expectedPlaySeq) return;
                    console.warn("MediaSession play error:", e);
                    retryPausedPlayOnError();
                });
            } else {
                if (audioPlayer && audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                if (audioPlayer && !audioPlayer.paused && !window.wasPausedByUser && audioPlayer._playSeq === expectedPlaySeq) {
                    onResumeResolved();
                }
            }
    }
    window.handlePlayAction = handlePlayAction;

    function registerSeekToHandler() {
        if (typeof hasMediaSession === 'undefined' || !hasMediaSession || !navigator.mediaSession) return;
        try {
            navigator.mediaSession.setActionHandler('seekto', (details) => {
            try {
                const seekTarget = (typeof details === 'object' && details !== null && typeof details.seekTime === 'number')
                    ? details.seekTime
                    : ((typeof details === 'number') ? details : (audioPlayer ? audioPlayer.currentTime : 0));
                if (typeof window.flushPendingSkipCommit === 'function') {
                    window.flushPendingSkipCommit(seekTarget);
                }
                // Explicitly pass seek target and total duration to prevent 0:00 dip
                let totalDur = (audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                if (totalDur <= 0 && typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                    const tr = currentPlaylistData[globalActiveOriginalIndex];
                    if (tr.duration && typeof parseISODuration === 'function') totalDur = parseISODuration(tr.duration);
                    if (totalDur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) totalDur = parseInt(tr.duration_seconds, 10);
                    if (totalDur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) totalDur = parseInt(tr.length_seconds, 10);
                    if (totalDur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) totalDur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
                }
                if (totalDur <= 0 && typeof allDatabases !== 'undefined' && allDatabases && typeof globalActivePlaylist !== 'undefined' && allDatabases[globalActivePlaylist] && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && allDatabases[globalActivePlaylist][globalActiveOriginalIndex]) {
                    const tr = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
                    if (tr.duration && typeof parseISODuration === 'function') totalDur = parseISODuration(tr.duration);
                    if (totalDur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) totalDur = parseInt(tr.duration_seconds, 10);
                    if (totalDur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) totalDur = parseInt(tr.length_seconds, 10);
                    if (totalDur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) totalDur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
                }
                const isTargetUnbuffered = (() => {
                    if (!audioPlayer || audioPlayer._isDirectAudio || !audioPlayer._mseEnabled) return false;
                    if (audioPlayer.switching || !audioPlayer._sourceBuffer || audioPlayer._sourceBuffer.buffered.length === 0) return true;
                    try {
                        const bEnd = audioPlayer._sourceBuffer.buffered.end(audioPlayer._sourceBuffer.buffered.length - 1);
                        return seekTarget > bEnd + 0.5;
                    } catch (_) {
                        return false;
                    }
                })();
                if (isTargetUnbuffered) {
                    updateMediaSessionPosition(seekTarget, totalDur, 0.00001, true);
                }
                if (details && details.fastSeek && 'fastSeek' in audioPlayer) {
                    audioPlayer.fastSeek(seekTarget);
                } else if (audioPlayer) {
                    audioPlayer.currentTime = seekTarget;
                }
                updateTimeUI(seekTarget);
                if (typeof lyricsActive !== 'undefined' && lyricsActive && typeof updateLyricsUI === 'function') updateLyricsUI(seekTarget);
                if (!isTargetUnbuffered) {
                    updateMediaSessionPosition(seekTarget, totalDur, null, true);
                }
            } catch (e) {
                console.warn("MediaSession seekto error:", e);
            }
        });
        } catch (e) {
            console.warn("MediaSession seekto action registration failed:", e);
        }
    }
    window.registerSeekToHandler = registerSeekToHandler;

    if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
        // m2 66 experiment reverted: withdrawing 'play' did not change the
        // post-steal glyph (SystemUI renders the triangle from session
        // inactivity, not handler presence), and an unhandled triangle risks
        // breaking discrete BT PLAY keys. Triangle taps under spoof stay
        // dropped by Chromium; documented limitation.
        try {
            navigator.mediaSession.setActionHandler('play', handlePlayAction);
        } catch (e) {
            console.warn("MediaSession play action registration failed:", e);
        }

        try {
            navigator.mediaSession.setActionHandler('pause', () => {
            if (isRecentMediaKeyAction()) return;
            const isActuallyPaused = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.paused || window.wasPausedByUser));
            if (typeof window._logInterruptDiag === 'function') window._logInterruptDiag('ms:action:pause', { blockedByCall: Boolean(window.isCallActive), isActuallyPaused: Boolean(isActuallyPaused), branch: isActuallyPaused ? 'inverted-resume' : (window.playbackMode === 'mode2' ? 'pause-mode2' : 'pause-mode1') });
            if (window.isCallActive) return;
            window.mediaSessionDestroyed = false;
            window._coldStartPassiveHydration = false;
            window._lastMediaSessionActionTime = Date.now();

            if (isActuallyPaused) {
                if (typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine()) {
                    return;
                }
                clearSpoofBurst();
                if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                // User intentionally resuming from paused state
                const wasExtIntResume = Boolean(window._wasExternallyInterrupted && window.mode2HonestInterruptPause);
                window._extInterruptAnchorAwaitingForeground = false;
                window._extInterruptAnchorDeferUntil = wasExtIntResume ? (Date.now() + 1000) : 0;
                window.wasPausedByUser = false;
                window._wasExternallyInterrupted = false;
                window.wasPlayingBeforeCall = true;
                window.lastBtDisconnectTime = 0;
                window.isBtDisconnected = false;
                if (audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
                    audioPlayer._preventAutoplay = false;
                }
                if (typeof setPlayUI === 'function') setPlayUI(true);
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = 'playing';
                }
                if (!audioPlayer.src) {
                    if (typeof playQueue !== 'undefined' && playQueue.length > 0 && typeof queueIndex !== 'undefined' && queueIndex !== -1) {
                        executePlayback(false);
                    } else if (typeof playQueue !== 'undefined' && playQueue.length > 0) {
                        queueIndex = 0;
                        executePlayback(false);
                    }
                    return;
                }
                const dur = (audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                let actualTime = (audioPlayer && typeof audioPlayer.currentTime === 'number')
                    ? audioPlayer.currentTime
                    : 0;
                if (dur > 0 && actualTime >= dur - 0.5 && (!audioPlayer || audioPlayer._pendingSeek === null)) {
                    audioPlayer.currentTime = 0;
                    actualTime = 0;
                    if (typeof updateTimeUI === 'function') updateTimeUI(0);
                    if (typeof lyricsActive !== 'undefined' && lyricsActive && typeof updateLyricsUI === 'function') updateLyricsUI(0);
                }
                if (wasExtIntResume) window._forceNextMetadata = true;
                if (typeof republishMediaMetadata === 'function') {
                    window._skipNextRepublishPositionSync = true;
                    republishMediaMetadata();
                }
                if (typeof updateMediaSessionPosition === 'function') {
                    updateMediaSessionPosition(actualTime, dur, 1.0, true);
                }
                if (window.playbackMode !== 'mode2' && typeof stopLiveAudioAnchor === 'function') {
                    stopLiveAudioAnchor();
                }
                cancelAutoKillWatchdog();
                if (audioPlayer) {
                    const playPromise = audioPlayer.play();
                    const expectedPlaySeq = audioPlayer._playSeq;
                    const onResumeResolved = () => {
                        if (window.wasPausedByUser || (audioPlayer && audioPlayer._playSeq !== expectedPlaySeq)) return;
                        if (window.playbackMode === 'mode2' && !window.wasPausedByUser && !window.isBtDisconnected) {
                            try {
                                const _pauseResumeAnchorEl = document.getElementById("live-stream-anchor");
                                if ((!_pauseResumeAnchorEl || _pauseResumeAnchorEl.paused) && typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
                            } catch (e) {}
                        }
                        syncResumedPlaybackState(dur);
                    };
                    if (playPromise && playPromise.then) {
                        playPromise.then(() => {
                            if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                            if (window.wasPausedByUser || audioPlayer._playSeq !== expectedPlaySeq) return;
                            onResumeResolved();
                        }).catch(e => {
                            if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                            if (window.wasPausedByUser || audioPlayer._playSeq !== expectedPlaySeq) return;
                            console.warn("MediaSession play error:", e);
                            retryPausedPlayOnError();
                        });
                    } else {
                        if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                        if (!audioPlayer.paused && !window.wasPausedByUser && audioPlayer._playSeq === expectedPlaySeq) {
                            onResumeResolved();
                        }
                    }
                }
                return;
            }

            if (window.playbackMode === 'mode2') {
                window.wasPausedByUser = true;
                window._coldStartPassiveHydration = false;
                window._pendingOnlineAutoResume = false;
                window._wasExternallyInterrupted = false;
                window.wasPlayingBeforeCall = false;
                if (typeof setPlayUI === 'function') setPlayUI(false);
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                        ? window.declaredPausedState() : 'playing';
                }
                if (window.playbackMode === 'mode2' && !window.isCallActive && typeof startLiveAudioAnchor === 'function') {
                    const _anchor = document.getElementById("live-stream-anchor");
                    if (!_anchor || _anchor.paused) {
                        startLiveAudioAnchor();
                    }
                }
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession && typeof updateMediaSessionPosition === 'function') {
                    const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.currentTime === 'number')
                        ? audioPlayer.currentTime
                        : 0;
                    updateMediaSessionPosition(pos, dur, 0.00001, true);
                }
                if (typeof republishMediaMetadata === 'function') {
                    republishMediaMetadata();
                }
                if (audioPlayer && typeof audioPlayer.instantPause === 'function') {
                    audioPlayer.instantPause();
                } else if (audioPlayer) {
                    audioPlayer.pause();
                }
                const _postPauseAnchor = document.getElementById("live-stream-anchor");
                if ((!_postPauseAnchor || _postPauseAnchor.paused) && typeof startLiveAudioAnchor === 'function') {
                    startLiveAudioAnchor();
                }
                if (typeof startAnchorHeartbeat === 'function') startAnchorHeartbeat(0);
                if (typeof reassertSpoofBurst === 'function') reassertSpoofBurst();
                armAutoKillWatchdog();
            } else {
                // Mode 1: Always pause honestly
                window.wasPausedByUser = true;
                window._coldStartPassiveHydration = false;
                window._pendingOnlineAutoResume = false;
                window._wasExternallyInterrupted = false;
                window.wasPlayingBeforeCall = false;
                if (typeof setPlayUI === 'function') setPlayUI(false);
                if (audioPlayer && typeof audioPlayer.instantPause === 'function') {
                    audioPlayer.instantPause();
                } else if (audioPlayer) {
                    audioPlayer.pause();
                }
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = 'paused';
                    const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.currentTime) || 0;
                    if (typeof updateMediaSessionPosition === 'function') {
                        updateMediaSessionPosition(pos, dur, 1.0, true);
                    }
                }
                stopLiveAudioAnchor();
                cancelAutoKillWatchdog();
            }
        });
            try {} catch (e) {}
        } catch (e) {
            console.warn("MediaSession pause action registration failed:", e);
        }

        let lastPlayPauseToggleTime = 0;
        try {
            navigator.mediaSession.setActionHandler('playpause', () => {
                if (isRecentMediaKeyAction()) return;
                const now = Date.now();
                if (now - lastPlayPauseToggleTime < 300) return;
                lastPlayPauseToggleTime = now;
                if (typeof window._logInterruptDiag === 'function') window._logInterruptDiag('ms:action:playpause', { blockedByCall: Boolean(window.isCallActive) });
                const isActuallyPaused = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.paused || window.wasPausedByUser));
                if (window.isCallActive) return;
                window.mediaSessionDestroyed = false;
                window._coldStartPassiveHydration = false;
                window._lastMediaSessionActionTime = now;
                if (isActuallyPaused) {
                    if (typeof window.isPostCallQuarantine === 'function' && window.isPostCallQuarantine()) {
                        return;
                    }
                    clearSpoofBurst();
                    if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                    const wasExtIntResume = Boolean(window._wasExternallyInterrupted && window.mode2HonestInterruptPause);
                    window._extInterruptAnchorAwaitingForeground = false;
                    window._extInterruptAnchorDeferUntil = wasExtIntResume ? (Date.now() + 1000) : 0;
                    window.wasPausedByUser = false;
                    window._wasExternallyInterrupted = false;
                    window.wasPlayingBeforeCall = true;
                    window.lastBtDisconnectTime = 0;
                    window.isBtDisconnected = false;
                    if (audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
                        audioPlayer._preventAutoplay = false;
                    }
                    if (typeof setPlayUI === 'function') setPlayUI(true);
                    if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                        navigator.mediaSession.playbackState = 'playing';
                    }
                    if (!audioPlayer.src) {
                        if (typeof playQueue !== 'undefined' && playQueue.length > 0 && typeof queueIndex !== 'undefined' && queueIndex !== -1) {
                            executePlayback(false);
                        } else if (typeof playQueue !== 'undefined' && playQueue.length > 0) {
                            queueIndex = 0;
                            executePlayback(false);
                        }
                        return;
                    }
                    const dur = (audioPlayer && audioPlayer.duration) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                    let actualTime = (audioPlayer && typeof audioPlayer.currentTime === 'number')
                        ? audioPlayer.currentTime
                        : 0;
                    if (dur > 0 && actualTime >= dur - 0.5 && (!audioPlayer || audioPlayer._pendingSeek === null)) {
                        audioPlayer.currentTime = 0;
                        actualTime = 0;
                        if (typeof updateTimeUI === 'function') updateTimeUI(0);
                        if (typeof lyricsActive !== 'undefined' && lyricsActive && typeof updateLyricsUI === 'function') {
                            updateLyricsUI(0);
                        }
                    }
                    if (wasExtIntResume) window._forceNextMetadata = true;
                    if (typeof republishMediaMetadata === 'function') {
                        window._skipNextRepublishPositionSync = true;
                        republishMediaMetadata();
                    }
                    if (typeof updateMediaSessionPosition === 'function') {
                        updateMediaSessionPosition(actualTime, dur, 1.0, true);
                    }
                    if (window.playbackMode !== 'mode2' && typeof stopLiveAudioAnchor === 'function') {
                        stopLiveAudioAnchor();
                    }
                    cancelAutoKillWatchdog();
                    const playPromise = audioPlayer.play();
                    const expectedPlaySeq = audioPlayer._playSeq;
                    const onResumeResolved = () => {
                        if (window.wasPausedByUser || (audioPlayer && audioPlayer._playSeq !== expectedPlaySeq)) return;
                        // Start Mode 2 anchor after real playback resolves (see handlePlayAction).
                        if (window.playbackMode === 'mode2' && !window.wasPausedByUser && !window.isBtDisconnected) {
                            try {
                                const _toggleAnchorEl = document.getElementById("live-stream-anchor");
                                if ((!_toggleAnchorEl || _toggleAnchorEl.paused) && typeof startLiveAudioAnchor === 'function') startLiveAudioAnchor();
                            } catch (e) {}
                        }
                        syncResumedPlaybackState(dur);
                    };
                    if (playPromise && playPromise.then) {
                        playPromise.then(() => {
                            if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                            if (window.wasPausedByUser || audioPlayer._playSeq !== expectedPlaySeq) return;
                            onResumeResolved();
                        }).catch(e => {
                            if (audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                            if (window.wasPausedByUser || audioPlayer._playSeq !== expectedPlaySeq) return;
                            console.warn("MediaSession playpause error:", e);
                            retryPausedPlayOnError();
                        });
                    } else {
                        if (audioPlayer && audioPlayer._playSeq === expectedPlaySeq) audioPlayer._playPending = false;
                        if (audioPlayer && !audioPlayer.paused && !window.wasPausedByUser && audioPlayer._playSeq === expectedPlaySeq) {
                            onResumeResolved();
                        }
                    }
                } else {
                    window.wasPausedByUser = true;
                    window._coldStartPassiveHydration = false;
                    window._pendingOnlineAutoResume = false;
                    window._wasExternallyInterrupted = false;
                    window.wasPlayingBeforeCall = false;
                    if (typeof setPlayUI === 'function') setPlayUI(false);
                    if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                        if (window.playbackMode === 'mode2') {
                            navigator.mediaSession.playbackState = (typeof window.declaredPausedState === 'function')
                                ? window.declaredPausedState() : 'playing';
                            if (typeof updateMediaSessionPosition === 'function') {
                                const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                                const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.currentTime === 'number')
                                    ? audioPlayer.currentTime
                                    : 0;
                                updateMediaSessionPosition(pos, dur, 0.00001, true);
                            }
                            if (typeof republishMediaMetadata === 'function') {
                                republishMediaMetadata();
                            }
                        }
                    }
                    if (window.playbackMode === 'mode2' && !window.isCallActive && typeof startLiveAudioAnchor === 'function') {
                        const _anchor = document.getElementById("live-stream-anchor");
                        if (!_anchor || _anchor.paused) {
                            startLiveAudioAnchor();
                        }
                    }
                    if (audioPlayer && typeof audioPlayer.instantPause === 'function') {
                        audioPlayer.instantPause();
                    } else if (audioPlayer) {
                        audioPlayer.pause();
                    }
                    if (window.playbackMode === 'mode2') {
                        const _postPauseAnchor = document.getElementById("live-stream-anchor");
                        if ((!_postPauseAnchor || _postPauseAnchor.paused) && typeof startLiveAudioAnchor === 'function') {
                            startLiveAudioAnchor();
                        }
                        armAutoKillWatchdog();
                        if (typeof startAnchorHeartbeat === 'function') startAnchorHeartbeat(0);
                        if (typeof reassertSpoofBurst === 'function') reassertSpoofBurst();
                    } else {
                        if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                            navigator.mediaSession.playbackState = 'paused';
                            if (typeof updateMediaSessionPosition === 'function') {
                                const dur = (typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.duration || audioPlayer._expectedDuration)) || (typeof seekBar !== 'undefined' && parseFloat(seekBar.max)) || 0;
                                const pos = (typeof audioPlayer !== 'undefined' && audioPlayer && audioPlayer.currentTime) || 0;
                                window._forceNextPosition = true;
                                updateMediaSessionPosition(pos, dur, 1.0, true);
                            }
                        }
                        stopLiveAudioAnchor();
                        cancelAutoKillWatchdog();
                    }
                }
            });
        } catch (e) {
            // playpause action not supported in all browsers
        }

        try {
            navigator.mediaSession.setActionHandler('previoustrack', () => {
            const now = Date.now();
            if (window._lastMediaKeyNav && window._lastMediaKeyNav.dir === 'prev' && (now - window._lastMediaKeyNav.time) < 250) return;
            window._lastMediaSessionNav = { dir: 'prev', time: now };
            if (typeof window.consecutiveTrackErrors !== 'undefined') window.consecutiveTrackErrors = 0;
            if (typeof window.consecutiveDeadTrackSkips !== 'undefined') window.consecutiveDeadTrackSkips = 0;
            window.userInitiatedTrackSelection = true;
            window._coldStartPassiveHydration = false;
            playPrev();
        });
        } catch (e) {
            console.warn("MediaSession previoustrack action registration failed:", e);
        }

        try {
            navigator.mediaSession.setActionHandler('nexttrack', () => {
            const now = Date.now();
            if (window._lastMediaKeyNav && window._lastMediaKeyNav.dir === 'next' && (now - window._lastMediaKeyNav.time) < 250) return;
            window._lastMediaSessionNav = { dir: 'next', time: now };
            if (typeof window.consecutiveTrackErrors !== 'undefined') window.consecutiveTrackErrors = 0;
            if (typeof window.consecutiveDeadTrackSkips !== 'undefined') window.consecutiveDeadTrackSkips = 0;
            window.userInitiatedTrackSelection = true;
            window._coldStartPassiveHydration = false;
            playNext();
        });
        } catch (e) {
            console.warn("MediaSession nexttrack action registration failed:", e);
        }

        registerSeekToHandler();

        try {
            navigator.mediaSession.setActionHandler('seekbackward', (details) => {
            if (typeof window._logInterruptDiag === 'function') {
                window._logInterruptDiag('ms:action:seekbackward');
            }
            const skipTime = details.seekOffset || 10;
            const newTime = Math.max(0, (audioPlayer.currentTime || 0) - skipTime);
            audioPlayer.currentTime = newTime;
            updateTimeUI(newTime);
            if (typeof lyricsActive !== 'undefined' && lyricsActive && typeof updateLyricsUI === 'function') updateLyricsUI(newTime);
            let dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || parseFloat(seekBar.max) || 0;
            if (dur <= 0 && typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                const tr = currentPlaylistData[globalActiveOriginalIndex];
                if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
            }
            if (dur <= 0 && typeof allDatabases !== 'undefined' && allDatabases && typeof globalActivePlaylist !== 'undefined' && allDatabases[globalActivePlaylist] && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && allDatabases[globalActivePlaylist][globalActiveOriginalIndex]) {
                const tr = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
                if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
            }
            updateMediaSessionPosition(newTime, dur, null, true);
            // Mode 2 seek-resume: center Play is swallowed by C++ under spoof,
            // so discrete seek buttons double as the guaranteed resume gesture
            // after video steals (both paused/playing occasions). Seekbar
            // scrub (seekto) stays positioning-only by design. No quarantine
            // gate: head-unit blasts emit play/pause keys, never seek keys.
            if (window.playbackMode === 'mode2' && !window.isCallActive && typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.paused || window.wasPausedByUser)) {
                window.mediaSessionDestroyed = false;
                window.wasPausedByUser = false;
                window.wasPlayingBeforeCall = true;
                window.lastBtDisconnectTime = 0;
                if (audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
                    audioPlayer._preventAutoplay = false;
                }
                if (typeof setPlayUI === 'function') setPlayUI(true);
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = 'playing';
                }
                if (typeof republishMediaMetadata === 'function') republishMediaMetadata();
                if (typeof updateMediaSessionPosition === 'function') {
                    updateMediaSessionPosition(newTime, dur, 1.0, true);
                }
                // Already inside mode2-only block: keep anchor (idempotent).
                if (typeof startLiveAudioAnchor === 'function') {
                    const _anchor = document.getElementById("live-stream-anchor");
                    if (!_anchor || _anchor.paused) {
                        startLiveAudioAnchor();
                    }
                }
                cancelAutoKillWatchdog();
                if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                audioPlayer.play().catch(e => console.warn("MediaSession seekbackward resume error:", e));
            }
        });
        } catch (e) {
            console.warn("MediaSession seekbackward action registration failed:", e);
        }

        try {
            navigator.mediaSession.setActionHandler('seekforward', (details) => {
            if (typeof window._logInterruptDiag === 'function') {
                window._logInterruptDiag('ms:action:seekforward');
            }
            const skipTime = details.seekOffset || 10;
            let dur = audioPlayer.duration || (audioPlayer && audioPlayer._expectedDuration) || parseFloat(seekBar.max) || 0;
            if (dur <= 0 && typeof currentPlaylistData !== 'undefined' && currentPlaylistData && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && currentPlaylistData[globalActiveOriginalIndex]) {
                const tr = currentPlaylistData[globalActiveOriginalIndex];
                if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
            }
            if (dur <= 0 && typeof allDatabases !== 'undefined' && allDatabases && typeof globalActivePlaylist !== 'undefined' && allDatabases[globalActivePlaylist] && typeof globalActiveOriginalIndex === 'number' && globalActiveOriginalIndex >= 0 && allDatabases[globalActivePlaylist][globalActiveOriginalIndex]) {
                const tr = allDatabases[globalActivePlaylist][globalActiveOriginalIndex];
                if (tr.duration && typeof parseISODuration === 'function') dur = parseISODuration(tr.duration);
                if (dur <= 0 && tr.duration_seconds && !isNaN(tr.duration_seconds)) dur = parseInt(tr.duration_seconds, 10);
                if (dur <= 0 && tr.length_seconds && !isNaN(tr.length_seconds)) dur = parseInt(tr.length_seconds, 10);
                if (dur <= 0 && tr.approxDurationMs && !isNaN(tr.approxDurationMs)) dur = Math.floor(parseInt(tr.approxDurationMs, 10) / 1000);
            }
            const newTime = Math.min(dur > 0 ? dur : Infinity, (audioPlayer.currentTime || 0) + skipTime);
            audioPlayer.currentTime = newTime;
            updateTimeUI(newTime);
            if (typeof lyricsActive !== 'undefined' && lyricsActive && typeof updateLyricsUI === 'function') updateLyricsUI(newTime);
            updateMediaSessionPosition(newTime, dur, null, true);
            // Mode 2 seek-resume (mirror of seekbackward): guaranteed resume
            // gesture after video steals; seekto stays positioning-only.
            if (window.playbackMode === 'mode2' && !window.isCallActive && typeof audioPlayer !== 'undefined' && audioPlayer && (audioPlayer.paused || window.wasPausedByUser)) {
                window.mediaSessionDestroyed = false;
                window.wasPausedByUser = false;
                window.wasPlayingBeforeCall = true;
                window.lastBtDisconnectTime = 0;
                if (audioPlayer && typeof audioPlayer._preventAutoplay !== 'undefined') {
                    audioPlayer._preventAutoplay = false;
                }
                if (typeof setPlayUI === 'function') setPlayUI(true);
                if (typeof hasMediaSession !== 'undefined' && hasMediaSession) {
                    navigator.mediaSession.playbackState = 'playing';
                }
                if (typeof republishMediaMetadata === 'function') republishMediaMetadata();
                if (typeof updateMediaSessionPosition === 'function') {
                    updateMediaSessionPosition(newTime, dur, 1.0, true);
                }
                // Already inside mode2-only block: keep anchor (idempotent).
                if (typeof startLiveAudioAnchor === 'function') {
                    const _anchor = document.getElementById("live-stream-anchor");
                    if (!_anchor || _anchor.paused) {
                        startLiveAudioAnchor();
                    }
                }
                cancelAutoKillWatchdog();
                if (typeof stopAnchorHeartbeat === 'function') stopAnchorHeartbeat();
                audioPlayer.play().catch(e => console.warn("MediaSession seekforward resume error:", e));
            }
        });
        } catch (e) {
            console.warn("MediaSession seekforward action registration failed:", e);
        }
    }

    // Detach the OneShot MediaStream anchor cleanly on honest Mode 2 external
    // interrupt pauses so Chromium's AddOrRemovePlayer() clears one_shot_players_
    // even though OnSuspendInternal already marked the session inactive.
    if (typeof audioPlayer !== 'undefined' && audioPlayer && typeof audioPlayer.addEventListener === 'function') {
        audioPlayer.addEventListener('pause', () => {
            if (window.playbackMode === 'mode2' && window.mode2HonestInterruptPause && window._wasExternallyInterrupted && !window.wasPausedByUser) {
                window._extInterruptAnchorAwaitingForeground = true;
                const _intAnchor = document.getElementById("live-stream-anchor");
                if (_intAnchor && (_intAnchor.srcObject || !_intAnchor.paused)) {
                    _isInternalAnchorStop = true;
                    try { _intAnchor.pause(); } catch (e) {}
                    try { _intAnchor.srcObject = null; _intAnchor.load(); } catch (e) {}
                    setTimeout(() => { _isInternalAnchorStop = false; }, 200);
                }
            }
        });
    }

    // Re-arm the Mode 2 silent anchor once the app returns to foreground if it
    // was deferred across a background AUDIOFOCUS_GAIN external interrupt resume.
    function resumeDeferredInterruptAnchorOnForeground() {
        if (!window._extInterruptAnchorAwaitingForeground) return;
        if (typeof document !== 'undefined' && document.hidden) return;
        if (typeof window._logInterruptDiag === 'function') {
            window._logInterruptDiag('ms:fg-anchor-resume');
        }
        window._extInterruptAnchorAwaitingForeground = false;
        window._extInterruptAnchorDeferUntil = 0;
        if (window.playbackMode === 'mode2' && !window.wasPausedByUser && !window.isCallActive && !window.isBtDisconnected && !window.mediaSessionDestroyed && !(window.mode2HonestInterruptPause && window._wasExternallyInterrupted) && typeof audioPlayer !== 'undefined' && audioPlayer && !audioPlayer.paused && !audioPlayer.switching && typeof startLiveAudioAnchor === 'function') {
            const _fgAnchor = document.getElementById("live-stream-anchor");
            if (!_fgAnchor || _fgAnchor.paused) {
                startLiveAudioAnchor();
            }
        }
    }
    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) resumeDeferredInterruptAnchorOnForeground();
        });
    }
    if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
        window.addEventListener('pageshow', resumeDeferredInterruptAnchorOnForeground);
        window.addEventListener('focus', resumeDeferredInterruptAnchorOnForeground);
    }

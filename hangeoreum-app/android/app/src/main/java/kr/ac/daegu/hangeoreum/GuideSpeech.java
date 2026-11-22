package kr.ac.daegu.hangeoreum;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.os.Handler;
import android.provider.Settings;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;

import java.util.Set;
import java.util.UUID;

final class GuideSpeech {
    interface Listener { void update(String message, boolean offerVoiceSetup); }

    private static final long START_TIMEOUT = 8000;
    private static final long END_TIMEOUT = 45000;
    private final Activity activity;
    private final Handler main;
    private final Listener listener;
    private TextToSpeech engine;
    private boolean initialized, initFailed, closed, retryAfterSettings;
    private int generation;
    private String playing;
    private Runnable timeout;

    GuideSpeech(Activity activity, Handler main, Listener listener) {
        this.activity = activity;
        this.main = main;
        this.listener = listener;
        activity.setVolumeControlStream(AudioManager.STREAM_MUSIC);
        initialize();
    }

    private void initialize() {
        initialized = false;
        initFailed = false;
        int attempt = ++generation;
        if (engine != null) engine.shutdown();
        engine = new TextToSpeech(activity, status -> main.post(() -> {
            if (closed || attempt != generation) return;
            initialized = status == TextToSpeech.SUCCESS;
            initFailed = !initialized;
            if (!initialized) return;
            engine.setSpeechRate(0.85f);
            engine.setAudioAttributes(new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
            engine.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                @Override public void onStart(String id) {
                    main.post(() -> {
                        if (!id.equals(playing)) return;
                        armTimeout(id, END_TIMEOUT);
                        listener.update("안내를 읽는 중이에요.", false);
                    });
                }
                @Override public void onDone(String id) { main.post(() -> finish(id, "", false)); }
                @Override public void onError(String id) {
                    main.post(() -> finish(id, "음성을 읽지 못했어요. 한국어 음성 설정을 확인해 주세요.", true));
                }
                @Override public void onError(String id, int code) {
                    main.post(() -> finish(id,
                            code == TextToSpeech.ERROR_OUTPUT
                                ? "소리를 내지 못했어요. 미디어 소리와 이어폰 연결을 확인해 주세요."
                                : "음성을 읽지 못했어요. 한국어 음성 설정을 확인해 주세요.",
                            code != TextToSpeech.ERROR_OUTPUT));
                }
                @Override public void onStop(String id, boolean interrupted) {
                    main.post(() -> finish(id, "읽기를 멈췄어요.", false));
                }
            });
        }));
    }

    private boolean selectOfflineKoreanVoice() {
        Set<Voice> voices = engine.getVoices();
        if (voices == null) return false;
        for (Voice voice : voices) {
            if ("ko".equals(voice.getLocale().getLanguage()) && !voice.isNetworkConnectionRequired()
                    && (voice.getFeatures() == null
                        || !voice.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED))
                    && engine.setVoice(voice) == TextToSpeech.SUCCESS) return true;
        }
        return false;
    }

    boolean active() { return playing != null; }

    void read(String text) {
        stop();
        if (text.trim().isEmpty()) {
            listener.update("읽을 안내가 없어요. 사진을 다시 골라 주세요.", false);
            return;
        }
        if (!initialized) {
            listener.update(initFailed ? "휴대폰에서 음성을 준비하지 못했어요. 음성 설정을 확인해 주세요."
                    : "휴대폰의 음성이 준비 중이에요. 잠시 뒤 다시 눌러 주세요.", true);
            return;
        }
        if (!selectOfflineKoreanVoice()) {
            listener.update("휴대폰에 한국어 음성을 받아 주세요.", true);
            return;
        }
        AudioManager audio = (AudioManager) activity.getSystemService(Activity.AUDIO_SERVICE);
        if (audio != null && audio.getStreamVolume(AudioManager.STREAM_MUSIC) == 0) {
            listener.update("미디어 소리가 꺼져 있어요. 휴대폰 옆의 소리 키로 높여 주세요.", false);
            return;
        }
        String id = UUID.randomUUID().toString();
        playing = id;
        if (engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, id) == TextToSpeech.SUCCESS) {
            armTimeout(id, START_TIMEOUT);
            listener.update("안내를 읽을 준비를 하고 있어요.", false);
        } else {
            finish(id, "안내를 읽지 못했어요. 한국어 음성 설정을 확인해 주세요.", true);
        }
    }

    void openSettings() {
        retryAfterSettings = true;
        try {
            activity.startActivity(new Intent(TextToSpeech.Engine.ACTION_INSTALL_TTS_DATA));
        } catch (ActivityNotFoundException error) {
            try {
                activity.startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
            } catch (ActivityNotFoundException unavailable) {
                retryAfterSettings = false;
                listener.update("휴대폰 설정에서 ‘텍스트 음성 변환’을 찾아 주세요.", false);
            }
        }
    }

    void resume() {
        if (!retryAfterSettings) return;
        retryAfterSettings = false;
        initialize();
        listener.update("음성 설정을 확인했어요. 잠시 뒤 ‘소리로 듣기’를 눌러 주세요.", false);
    }

    void stop() {
        playing = null;
        cancelTimeout();
        if (engine != null && initialized) engine.stop();
    }

    void close() {
        closed = true;
        stop();
        if (engine != null) engine.shutdown();
        engine = null;
        initialized = false;
    }

    private void armTimeout(String id, long delay) {
        cancelTimeout();
        timeout = () -> {
            if (!id.equals(playing)) return;
            stop();
            listener.update("음성 응답이 없어요. 한국어 음성 설정을 확인해 주세요.", true);
        };
        main.postDelayed(timeout, delay);
    }

    private void cancelTimeout() {
        if (timeout != null) main.removeCallbacks(timeout);
        timeout = null;
    }

    private void finish(String id, String message, boolean offerVoiceSetup) {
        if (!id.equals(playing)) return;
        playing = null;
        cancelTimeout();
        listener.update(message, offerVoiceSetup);
    }
}

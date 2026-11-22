"""Run GuideSpeech on a JVM with simulated Android voice callbacks and media volume."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'android/app/src/main/java/kr/ac/daegu/hangeoreum'
STUBS = {
    'android/app/Activity.java': '''
package android.app;
import android.content.*;
import android.media.AudioManager;
public class Activity {
    public static final String AUDIO_SERVICE = "audio";
    public final AudioManager audio = new AudioManager();
    public boolean settingsUnavailable;
    public void setVolumeControlStream(int stream) {}
    public Object getSystemService(String name) { return audio; }
    public void startActivity(Intent intent) {
        if (settingsUnavailable) throw new ActivityNotFoundException();
    }
}
''',
    'android/content/Intent.java': 'package android.content; public class Intent { public Intent(String action) {} }',
    'android/content/ActivityNotFoundException.java':
        'package android.content; public class ActivityNotFoundException extends RuntimeException {}',
    'android/provider/Settings.java':
        'package android.provider; public class Settings { public static final String ACTION_ACCESSIBILITY_SETTINGS = "settings"; }',
    'android/media/AudioManager.java': '''
package android.media;
public class AudioManager {
    public static final int STREAM_MUSIC = 3;
    public int volume = 5;
    public int getStreamVolume(int stream) { return volume; }
}
''',
    'android/media/AudioAttributes.java': '''
package android.media;
public class AudioAttributes {
    public static final int USAGE_MEDIA = 1, CONTENT_TYPE_SPEECH = 1;
    public static class Builder {
        public Builder setUsage(int usage) { return this; }
        public Builder setContentType(int content) { return this; }
        public AudioAttributes build() { return new AudioAttributes(); }
    }
}
''',
    'android/os/Handler.java': '''
package android.os;
public class Handler {
    private Runnable timeout;
    public boolean post(Runnable callback) { callback.run(); return true; }
    public boolean postDelayed(Runnable callback, long delay) { timeout = callback; return true; }
    public void removeCallbacks(Runnable callback) { if (timeout == callback) timeout = null; }
    public void elapse() { if (timeout != null) timeout.run(); }
}
''',
    'android/speech/tts/UtteranceProgressListener.java': '''
package android.speech.tts;
public abstract class UtteranceProgressListener {
    public abstract void onStart(String id);
    public abstract void onDone(String id);
    public abstract void onError(String id);
    public void onError(String id, int code) { onError(id); }
    public void onStop(String id, boolean interrupted) {}
}
''',
    'android/speech/tts/Voice.java': '''
package android.speech.tts;
import java.util.*;
public class Voice {
    private final Locale locale;
    private final boolean network;
    public Voice(Locale locale, boolean network) { this.locale = locale; this.network = network; }
    public Locale getLocale() { return locale; }
    public boolean isNetworkConnectionRequired() { return network; }
    public Set<String> getFeatures() { return Collections.emptySet(); }
}
''',
    'android/speech/tts/TextToSpeech.java': '''
package android.speech.tts;
import android.app.Activity;
import android.media.AudioAttributes;
import java.util.*;
public class TextToSpeech {
    public static final int SUCCESS = 0, ERROR = -1, ERROR_OUTPUT = -5, QUEUE_FLUSH = 0;
    public static class Engine {
        public static final String KEY_FEATURE_NOT_INSTALLED = "missing", ACTION_INSTALL_TTS_DATA = "voice";
    }
    public interface OnInitListener { void onInit(int status); }
    public static TextToSpeech current;
    public final OnInitListener init;
    public UtteranceProgressListener events;
    public Set<Voice> voices = new LinkedHashSet<>();
    public Voice selected;
    public String text, id;
    public boolean failQueue, shut;
    public TextToSpeech(Activity activity, OnInitListener listener) { current = this; init = listener; }
    public int setSpeechRate(float rate) { return SUCCESS; }
    public int setAudioAttributes(AudioAttributes attributes) { return SUCCESS; }
    public int setOnUtteranceProgressListener(UtteranceProgressListener listener) { events = listener; return SUCCESS; }
    public Set<Voice> getVoices() { return voices; }
    public int setVoice(Voice voice) { selected = voice; return SUCCESS; }
    public int speak(String value, int queue, Object params, String token) {
        text = value; id = token; return failQueue ? ERROR : SUCCESS;
    }
    public int stop() { return SUCCESS; }
    public void shutdown() { shut = true; }
}
''',
}
TEST = '''
package kr.ac.daegu.hangeoreum;
import android.app.Activity;
import android.os.Handler;
import android.speech.tts.*;
import java.util.Locale;

public class CheckSpeech {
    private static int passed;
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Speech check " + (passed + 1));
        passed++;
    }
    public static void main(String[] args) {
        Activity screen = new Activity();
        Handler handler = new Handler();
        String[] message = {""};
        boolean[] settings = {false};
        GuideSpeech speech = new GuideSpeech(screen, handler, (text, setup) -> {
            message[0] = text;
            settings[0] = setup;
        });
        TextToSpeech engine = TextToSpeech.current;
        speech.read("");
        check(message[0].contains("읽을 안내가 없어요") && !speech.active());
        speech.read("읽기");
        check(message[0].contains("준비 중") && !speech.active());
        engine.init.onInit(TextToSpeech.ERROR);
        speech.read("읽기");
        check(settings[0] && message[0].contains("준비하지 못했어요"));
        speech.openSettings();
        speech.resume();
        check(engine.shut && engine != TextToSpeech.current);
        engine = TextToSpeech.current;
        engine.init.onInit(TextToSpeech.SUCCESS);
        engine.voices.add(new Voice(Locale.KOREAN, true));
        speech.read("읽기");
        check(settings[0] && message[0].contains("한국어 음성을 받아"));
        Voice offline = new Voice(Locale.KOREAN, false);
        engine.voices.add(offline);
        screen.audio.volume = 0;
        speech.read("읽기");
        check(!settings[0] && !speech.active() && message[0].contains("미디어 소리"));
        screen.audio.volume = 5;
        String text = "‘글자 크기’를 한 번 눌러 주세요.";
        speech.read(text);
        check(speech.active() && text.equals(engine.text) && engine.selected == offline);
        String id = engine.id;
        engine.events.onStart(id);
        check(message[0].contains("읽는 중"));
        engine.events.onDone(id);
        check(!speech.active() && message[0].isEmpty());
        speech.read(text);
        engine.events.onError(engine.id, TextToSpeech.ERROR_OUTPUT);
        check(!speech.active() && !settings[0] && message[0].contains("이어폰"));
        speech.read(text);
        engine.events.onError(engine.id);
        check(!speech.active() && settings[0]);
        speech.read(text);
        handler.elapse();
        check(!speech.active() && settings[0] && message[0].contains("응답이 없어요"));
        speech.read(text);
        id = engine.id;
        speech.stop();
        speech.read(text);
        engine.events.onDone(id);
        check(speech.active() && !id.equals(engine.id));
        speech.stop();
        engine.failQueue = true;
        speech.read(text);
        check(!speech.active() && settings[0] && message[0].contains("읽지 못했어요"));
        screen.settingsUnavailable = true;
        speech.openSettings();
        check(message[0].contains("텍스트 음성 변환"));
        speech.close();
        check(engine.shut && !speech.active());
        System.out.println("Java speech checks passed: " + passed);
    }
}
'''


def main():
    java = shutil.which('java') or 'java'
    javac = shutil.which('javac')
    compiler = [javac] if javac else [java, '-m', 'jdk.compiler/com.sun.tools.javac.Main']
    with TemporaryDirectory(prefix='hangeoreum-speech-') as folder:
        root = Path(folder)
        sources = []
        for name, content in {**STUBS, 'CheckSpeech.java': TEST}.items():
            source = root / name
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(content, encoding='utf-8')
            sources.append(source)
        subprocess.run([*compiler, '-encoding', 'UTF-8', '-d', str(root), str(APP / 'GuideSpeech.java'),
                        *map(str, sources)], check=True)
        subprocess.run([java, '-cp', str(root), 'kr.ac.daegu.hangeoreum.CheckSpeech'], check=True)


if __name__ == '__main__':
    main()

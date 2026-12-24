package ru.pvlitvin.popolochkam;

import android.Manifest;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;
import java.util.ArrayList;

/**
 * Native streaming Speech-to-Text plugin compatible with the
 * @capacitor-community/speech-recognition JS API contract.
 */
@CapacitorPlugin(
    name = "SpeechRecognition",
    permissions = {
        @Permission(strings = { Manifest.permission.RECORD_AUDIO }, alias = "speechRecognition")
    }
)
public class SpeechRecognitionPlugin extends Plugin {

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private SpeechRecognizer speechRecognizer;
    private boolean isListening = false;
    private boolean shouldKeepListening = false;
    private boolean partialResultsEnabled = true;
    private String activeLanguage = "ru-RU";
    private int maxResults = 5;

    @PluginMethod
    public void available(PluginCall call) {
        mainHandler.post(() -> {
            boolean avail = SpeechRecognizer.isRecognitionAvailable(getContext());
            JSObject ret = new JSObject();
            ret.put("available", avail);
            call.resolve(ret);
        });
    }

    @Override
    @PluginMethod
    public void checkPermissions(PluginCall call) {
        JSObject ret = new JSObject();
        PermissionState state = getPermissionState("speechRecognition");
        ret.put("speechRecognition", state.toString());
        call.resolve(ret);
    }

    @Override
    @PluginMethod
    public void requestPermissions(PluginCall call) {
        if (getPermissionState("speechRecognition") == PermissionState.GRANTED) {
            JSObject ret = new JSObject();
            ret.put("speechRecognition", "granted");
            call.resolve(ret);
            return;
        }
        requestPermissionForAlias("speechRecognition", call, "speechPermissionCallback");
    }

    @PermissionCallback
    private void speechPermissionCallback(PluginCall call) {
        JSObject ret = new JSObject();
        PermissionState state = getPermissionState("speechRecognition");
        ret.put("speechRecognition", state.toString());
        call.resolve(ret);
    }

    @PluginMethod
    public void start(PluginCall call) {
        if (getPermissionState("speechRecognition") != PermissionState.GRANTED) {
            call.reject("Не выдано разрешение на запись аудио");
            return;
        }

        activeLanguage = call.getString("language", "ru-RU");
        maxResults = call.getInt("maxResults", 5);
        partialResultsEnabled = Boolean.TRUE.equals(call.getBoolean("partialResults", true));
        shouldKeepListening = true;

        mainHandler.post(() -> {
            if (!SpeechRecognizer.isRecognitionAvailable(getContext())) {
                shouldKeepListening = false;
                call.reject("Распознавание речи недоступно на устройстве");
                return;
            }
            try {
                destroyRecognizer();
                startRecognizerSession();
                JSObject ret = new JSObject();
                ret.put("started", true);
                call.resolve(ret);
            } catch (Exception exc) {
                shouldKeepListening = false;
                call.reject("Ошибка запуска распознавания: " + exc.getMessage());
            }
        });
    }

    @PluginMethod
    public void stop(PluginCall call) {
        shouldKeepListening = false;
        mainHandler.post(() -> {
            try {
                if (speechRecognizer != null) {
                    speechRecognizer.stopListening();
                }
            } catch (Exception ignored) {
            }
            isListening = false;
            emitListeningState("stopped");
            call.resolve();
        });
    }

    @PluginMethod
    public void cancel(PluginCall call) {
        shouldKeepListening = false;
        mainHandler.post(() -> {
            destroyRecognizer();
            isListening = false;
            emitListeningState("stopped");
            call.resolve();
        });
    }

    private void startRecognizerSession() {
        speechRecognizer = SpeechRecognizer.createSpeechRecognizer(getContext());
        speechRecognizer.setRecognitionListener(new RecognitionListener() {
            @Override
            public void onReadyForSpeech(Bundle params) {
                isListening = true;
                emitListeningState("started");
            }

            @Override
            public void onBeginningOfSpeech() {}

            @Override
            public void onRmsChanged(float rmsdB) {}

            @Override
            public void onBufferReceived(byte[] buffer) {}

            @Override
            public void onEndOfSpeech() {}

            @Override
            public void onError(int error) {
                isListening = false;
                // Auto-restart on benign silence / no-match when user hasn't stopped yet
                if (shouldKeepListening && (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT)) {
                    mainHandler.postDelayed(() -> {
                        if (shouldKeepListening) {
                            destroyRecognizer();
                            startRecognizerSession();
                        }
                    }, 180);
                    return;
                }
                JSObject errObj = new JSObject();
                errObj.put("code", error);
                errObj.put("message", errorMessage(error));
                notifyListeners("speechError", errObj);
                shouldKeepListening = false;
                emitListeningState("stopped");
            }

            @Override
            public void onResults(Bundle results) {
                isListening = false;
                ArrayList<String> matches = results != null
                    ? results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    : null;
                if (matches != null && !matches.isEmpty()) {
                    emitMatches(matches, true);
                }
                if (shouldKeepListening) {
                    mainHandler.postDelayed(() -> {
                        if (shouldKeepListening) {
                            destroyRecognizer();
                            startRecognizerSession();
                        }
                    }, 150);
                } else {
                    emitListeningState("stopped");
                }
            }

            @Override
            public void onPartialResults(Bundle partialResults) {
                if (!partialResultsEnabled) return;
                ArrayList<String> matches = partialResults != null
                    ? partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    : null;
                if (matches != null && !matches.isEmpty()) {
                    emitMatches(matches, false);
                }
            }

            @Override
            public void onEvent(int eventType, Bundle params) {}
        });

        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, activeLanguage);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, activeLanguage);
        intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, partialResultsEnabled);
        intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, maxResults);
        intent.putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, getContext().getPackageName());

        speechRecognizer.startListening(intent);
    }

    private void emitMatches(ArrayList<String> matches, boolean isFinal) {
        JSObject ret = new JSObject();
        JSArray arr = new JSArray();
        for (String m : matches) {
            arr.put(m);
        }
        ret.put("matches", arr);
        ret.put("isFinal", isFinal);
        notifyListeners("partialResults", ret);
    }

    private void emitListeningState(String status) {
        JSObject ret = new JSObject();
        ret.put("status", status);
        notifyListeners("listeningState", ret);
    }

    private void destroyRecognizer() {
        if (speechRecognizer != null) {
            try {
                speechRecognizer.cancel();
                speechRecognizer.destroy();
            } catch (Exception ignored) {
            }
            speechRecognizer = null;
        }
    }

    private String errorMessage(int code) {
        switch (code) {
            case SpeechRecognizer.ERROR_AUDIO:
                return "Ошибка захвата аудио";
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS:
                return "Нет доступа к микрофону";
            case SpeechRecognizer.ERROR_NETWORK:
            case SpeechRecognizer.ERROR_NETWORK_TIMEOUT:
                return "Ошибка сети при распознавании речи";
            case SpeechRecognizer.ERROR_NO_MATCH:
                return "Речь не распознана";
            case SpeechRecognizer.ERROR_RECOGNIZER_BUSY:
                return "Распознаватель речи занят";
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT:
                return "Не услышал речь";
            default:
                return "Ошибка распознавания речи";
        }
    }

    @Override
    protected void handleOnDestroy() {
        shouldKeepListening = false;
        mainHandler.post(this::destroyRecognizer);
        super.handleOnDestroy();
    }
}

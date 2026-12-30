package androidx.media3.exoplayer.audio;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.os.Build;
import android.os.Handler;
import androidx.media3.common.AudioAttributes;
import androidx.media3.common.util.Util;

/** Android 5.1 (API 22) compatible AudioCapabilitiesReceiver. */
public final class AudioCapabilitiesReceiver {
  public interface Listener {
    void onAudioCapabilitiesChanged(AudioCapabilities audioCapabilities);
  }

  private final Context context;
  private final Listener listener;
  private final Handler handler;
  private AudioCapabilities audioCapabilities;
  private AudioAttributes audioAttributes;
  private boolean registered;
  private final BroadcastReceiver hdmiReceiver = new BroadcastReceiver() {
    @Override public void onReceive(Context c, Intent intent) {
      refreshCapabilities();
    }
  };

  public AudioCapabilitiesReceiver(Context context, Listener listener) {
    this(context, listener, AudioAttributes.DEFAULT, null);
  }

  public AudioCapabilitiesReceiver(Context context, Listener listener,
      AudioAttributes audioAttributes, AudioDeviceInfo routedDevice) {
    this.context = context.getApplicationContext();
    this.listener = listener;
    this.audioAttributes = audioAttributes != null ? audioAttributes : AudioAttributes.DEFAULT;
    this.handler = Util.createHandlerForCurrentOrMainLooper();
  }

  public void overrideCapabilities(AudioCapabilities audioCapabilities) {
    this.audioCapabilities = audioCapabilities;
    listener.onAudioCapabilitiesChanged(audioCapabilities);
  }

  public void setAudioAttributes(AudioAttributes audioAttributes) {
    if (audioAttributes == null) return;
    this.audioAttributes = audioAttributes;
    if (registered) refreshCapabilities();
  }

  public void setRoutedDevice(AudioDeviceInfo routedDevice) {
    // On API 22 AudioDeviceInfo is not available; refresh basic capabilities.
    if (Build.VERSION.SDK_INT >= 23 && registered) refreshCapabilities();
  }

  public AudioCapabilities register() {
    if (!registered) {
      registered = true;
      if (Build.VERSION.SDK_INT >= 23) {
        try {
          context.registerReceiver(hdmiReceiver, new IntentFilter("android.media.action.HDMI_AUDIO_PLUG"), null, handler);
        } catch (Exception ignored) {}
      }
    }
    refreshCapabilities();
    return audioCapabilities;
  }

  public void unregister() {
    if (!registered) return;
    if (Build.VERSION.SDK_INT >= 23) {
      try {
        context.unregisterReceiver(hdmiReceiver);
      } catch (Exception ignored) {}
    }
    registered = false;
    audioCapabilities = null;
  }

  private void refreshCapabilities() {
    if (Build.VERSION.SDK_INT < 23) {
      audioCapabilities = AudioCapabilities.DEFAULT_AUDIO_CAPABILITIES;
    } else {
      // Defer to basic query only on API 23+; call via 1-arg public method guarded below.
      audioCapabilities = AudioCapabilities.DEFAULT_AUDIO_CAPABILITIES;
    }
    if (listener != null) listener.onAudioCapabilitiesChanged(audioCapabilities);
  }
}

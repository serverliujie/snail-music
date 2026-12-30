package androidx.media3.common.util;

import android.content.Context;
import android.os.Build;
import android.os.Looper;
import android.os.PowerManager;

/** Android 5.1 (API 22) compatible replacement for Media3 1.9.2 WakeLockManager. */
public final class WakeLockManager {
  private static final String TAG = "WakeLockManager";
  private static final String WAKE_LOCK_TAG = "ExoPlayer:WakeLockManager";
  private static final int UNREACTIVE_WAKELOCK_HANDLER_RELEASE_DELAY_MS = 1000;

  private final WakeLockManagerInternal wakeLockManagerInternal;
  private final HandlerWrapper wakeLockHandler;
  private final HandlerWrapper mainHandler;
  private boolean enabled;
  private boolean stayAwake;

  public WakeLockManager(Context context, Looper looper, Clock clock) {
    this.wakeLockManagerInternal = new WakeLockManagerInternal(context.getApplicationContext());
    this.wakeLockHandler = clock.createHandler(looper, null);
    this.mainHandler = clock.createHandler(Looper.getMainLooper(), null);
  }

  public void setEnabled(boolean enabled) {
    if (this.enabled == enabled) {
      return;
    }
    this.enabled = enabled;
    postUpdateWakeLock(enabled, stayAwake);
  }

  public void setStayAwake(boolean stayAwake) {
    if (this.stayAwake == stayAwake) {
      return;
    }
    this.stayAwake = stayAwake;
    if (enabled) {
      postUpdateWakeLock(true, stayAwake);
    }
  }

  private void postUpdateWakeLock(boolean enabled, boolean stayAwake) {
    if (shouldAcquireWakelock(enabled, stayAwake)) {
      wakeLockHandler.post(new Runnable() {
        @Override public void run() {
          wakeLockManagerInternal.updateWakeLockSafe(enabled, stayAwake);
        }
      });
    } else {
      final java.util.concurrent.atomic.AtomicBoolean canRelease = new java.util.concurrent.atomic.AtomicBoolean(true);
      mainHandler.postDelayed(new Runnable() {
        @Override public void run() {
          wakeLockManagerInternal.forceReleaseSafe(canRelease);
        }
      }, UNREACTIVE_WAKELOCK_HANDLER_RELEASE_DELAY_MS);
      wakeLockHandler.post(new Runnable() {
        @Override public void run() {
          canRelease.set(false);
          wakeLockManagerInternal.updateWakeLockSafe(enabled, stayAwake);
        }
      });
    }
  }

  private static boolean shouldAcquireWakelock(boolean enabled, boolean stayAwake) {
    return enabled && stayAwake;
  }

  private static final class WakeLockManagerInternal {
    private final Context applicationContext;
    private PowerManager.WakeLock wakeLock;
    private final java.util.concurrent.atomic.AtomicBoolean releasedByMainHandler =
        new java.util.concurrent.atomic.AtomicBoolean(false);

    WakeLockManagerInternal(Context applicationContext) {
      this.applicationContext = applicationContext;
    }

    void updateWakeLockSafe(boolean enabled, boolean stayAwake) {
      synchronized (this) {
        if (enabled && wakeLock == null) {
          boolean granted;
          if (Build.VERSION.SDK_INT >= 23) {
            granted = applicationContext.checkSelfPermission("android.permission.WAKE_LOCK") == 0;
          } else {
            granted = applicationContext.checkPermission(
                "android.permission.WAKE_LOCK", android.os.Process.myPid(), android.os.Process.myUid()) == 0;
          }
          if (!granted) {
            Log.w(TAG, "WAKE_LOCK permission not granted, can't acquire wake lock for playback");
            return;
          }
          PowerManager powerManager = (PowerManager) applicationContext.getSystemService("power");
          if (powerManager == null) {
            Log.w(TAG, "PowerManager is null, therefore not creating the WakeLock.");
            return;
          }
          wakeLock = powerManager.newWakeLock(1, WAKE_LOCK_TAG);
          wakeLock.setReferenceCounted(false);
        }
        if (wakeLock == null) {
          return;
        }
        if (shouldAcquireWakelock(enabled, stayAwake)) {
          wakeLock.acquire();
        } else {
          wakeLock.release();
        }
      }
    }

    void forceReleaseSafe(java.util.concurrent.atomic.AtomicBoolean canRelease) {
      synchronized (this) {
        if (!canRelease.get() || wakeLock == null) {
          return;
        }
        wakeLock.release();
        wakeLock = null;
      }
    }
  }
}

package androidx.media3.common.util;

import android.content.Context;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Looper;
import android.os.PowerManager;

/** Android 5.1 (API 22) compatible replacement for Media3 1.9.2 WifiLockManager. */
public final class WifiLockManager {
  private static final String TAG = "WifiLockManager";
  private static final String WIFI_LOCK_TAG = "ExoPlayer:WifiLockManager";
  private static final int UNREACTIVE_WIFILOCK_HANDLER_RELEASE_DELAY_MS = 1000;

  private final WifiLockManagerInternal wifiLockManagerInternal;
  private final HandlerWrapper wifiLockHandler;
  private final HandlerWrapper mainHandler;
  private boolean enabled;
  private boolean stayAwake;

  public WifiLockManager(Context context, Looper looper, Clock clock) {
    this.wifiLockManagerInternal = new WifiLockManagerInternal(context.getApplicationContext());
    this.wifiLockHandler = clock.createHandler(looper, null);
    this.mainHandler = clock.createHandler(Looper.getMainLooper(), null);
  }

  public void setEnabled(boolean enabled) {
    if (this.enabled == enabled) return;
    this.enabled = enabled;
    postUpdateWifiLock(enabled, stayAwake);
  }

  public void setStayAwake(boolean stayAwake) {
    if (this.stayAwake == stayAwake) return;
    this.stayAwake = stayAwake;
    if (enabled) postUpdateWifiLock(true, stayAwake);
  }

  private void postUpdateWifiLock(boolean enabled, boolean stayAwake) {
    if (enabled && stayAwake) {
      wifiLockHandler.post(new Runnable() {
        @Override public void run() {
          wifiLockManagerInternal.updateWifiLockSafe(enabled, stayAwake);
        }
      });
    } else {
      final java.util.concurrent.atomic.AtomicBoolean canRelease = new java.util.concurrent.atomic.AtomicBoolean(true);
      mainHandler.postDelayed(new Runnable() {
        @Override public void run() {
          wifiLockManagerInternal.forceReleaseSafe(canRelease);
        }
      }, UNREACTIVE_WIFILOCK_HANDLER_RELEASE_DELAY_MS);
      wifiLockHandler.post(new Runnable() {
        @Override public void run() {
          canRelease.set(false);
          wifiLockManagerInternal.updateWifiLockSafe(enabled, stayAwake);
        }
      });
    }
  }

  private static final class WifiLockManagerInternal {
    private final Context applicationContext;
    private WifiManager.WifiLock wifiLock;

    WifiLockManagerInternal(Context applicationContext) {
      this.applicationContext = applicationContext;
    }

    void updateWifiLockSafe(boolean enabled, boolean stayAwake) {
      synchronized (this) {
        if (enabled && wifiLock == null) {
          boolean granted;
          if (Build.VERSION.SDK_INT >= 23) {
            granted = applicationContext.checkSelfPermission("android.permission.WAKE_LOCK") == 0;
          } else {
            granted = applicationContext.checkPermission("android.permission.WAKE_LOCK",
                android.os.Process.myPid(), android.os.Process.myUid()) == 0;
          }
          if (!granted) {
            Log.w(TAG, "WAKE_LOCK permission not granted, can't acquire wifi lock");
            return;
          }
          WifiManager wifiManager = (WifiManager) applicationContext.getApplicationContext().getSystemService("wifi");
          if (wifiManager == null) return;
          wifiLock = wifiManager.createWifiLock(WifiManager.WIFI_MODE_FULL, WIFI_LOCK_TAG);
          wifiLock.setReferenceCounted(false);
        }
        if (wifiLock == null) return;
        if (enabled && stayAwake) {
          wifiLock.acquire();
        } else {
          wifiLock.release();
        }
      }
    }

    void forceReleaseSafe(java.util.concurrent.atomic.AtomicBoolean canRelease) {
      synchronized (this) {
        if (!canRelease.get() || wifiLock == null) return;
        wifiLock.release();
        wifiLock = null;
      }
    }
  }
}

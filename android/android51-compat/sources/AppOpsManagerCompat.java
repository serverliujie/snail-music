package androidx.core.app;

import android.app.AppOpsManager;
import android.content.Context;
import android.os.Binder;
import android.os.Build;

/** Android 5.1 (API 22) compatibility shim for androidx.core:core:1.18.0. */
public final class AppOpsManagerCompat {
  public static final int MODE_ALLOWED = AppOpsManager.MODE_ALLOWED;
  public static final int MODE_IGNORED = AppOpsManager.MODE_IGNORED;
  public static final int MODE_ERRORED = AppOpsManager.MODE_ERRORED;
  public static final int MODE_DEFAULT = AppOpsManager.MODE_DEFAULT;

  private AppOpsManagerCompat() {}

  public static String permissionToOp(String permission) {
    if (Build.VERSION.SDK_INT >= 23) {
      return AppOpsManager.permissionToOp(permission);
    }
    return null;
  }

  public static int noteOp(Context context, String op, int uid, String packageName) {
    if (Build.VERSION.SDK_INT < 23) {
      return MODE_ALLOWED;
    }
    AppOpsManager appOps = (AppOpsManager) context.getSystemService("appops");
    return appOps.noteOp(op, uid, packageName);
  }

  public static int noteOpNoThrow(Context context, String op, int uid, String packageName) {
    if (Build.VERSION.SDK_INT < 23) {
      return MODE_ALLOWED;
    }
    AppOpsManager appOps = (AppOpsManager) context.getSystemService("appops");
    return appOps.noteOpNoThrow(op, uid, packageName);
  }

  public static int noteProxyOp(Context context, String op, String proxiedPackageName) {
    if (Build.VERSION.SDK_INT < 23) {
      return MODE_ALLOWED;
    }
    AppOpsManager appOps = (AppOpsManager) context.getSystemService(AppOpsManager.class);
    return appOps.noteProxyOp(op, proxiedPackageName);
  }

  public static int noteProxyOpNoThrow(Context context, String op, String proxiedPackageName) {
    if (Build.VERSION.SDK_INT < 23) {
      return MODE_ALLOWED;
    }
    AppOpsManager appOps = (AppOpsManager) context.getSystemService(AppOpsManager.class);
    return appOps.noteProxyOpNoThrow(op, proxiedPackageName);
  }

  public static int checkOrNoteProxyOp(Context context, int uid, String op, String proxiedPackageName) {
    if (Build.VERSION.SDK_INT >= 29) {
      AppOpsManager appOps = context.getSystemService(AppOpsManager.class);
      int callingUid = Binder.getCallingUid();
      int opResult = appOps.checkOpNoThrow(op, callingUid, proxiedPackageName);
      if (opResult != MODE_ALLOWED) {
        return opResult;
      }
      String opPackageName = context.getOpPackageName();
      return appOps.checkOpNoThrow(op, uid, opPackageName);
    }
    return noteProxyOpNoThrow(context, op, proxiedPackageName);
  }
}

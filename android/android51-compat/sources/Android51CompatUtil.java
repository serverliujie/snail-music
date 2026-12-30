package androidx.core.app;

import android.app.Notification;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.Drawable;
import android.os.Build;
import androidx.core.graphics.drawable.IconCompat;

/** Android 5.1 (API 22) runtime bridges for NotificationCompatBuilder. */
public final class Android51CompatUtil {
  private Android51CompatUtil() {}

  public static Object largeIconToBitmapOrIcon(IconCompat icon, Context context) {
    if (icon == null || context == null) return null;
    if (Build.VERSION.SDK_INT >= 23) {
      return icon.toIcon(context);
    }
    // 注意：core-1.18.0 的 IconCompat.loadDrawable 在 API<23 也会直接调 toIcon(context)
    // （触发不存在的 android.graphics.drawable.Icon），绝不可调用！只能走 getBitmap()/getResId()。
    try {
      Bitmap b = icon.getBitmap();
      if (b != null) return b;
    } catch (Throwable ignored) {
    }
    try {
      int resId = icon.getResId();
      if (resId > 0) {
        Drawable d = context.getResources().getDrawable(resId);
        if (d instanceof BitmapDrawable) {
          return ((BitmapDrawable) d).getBitmap();
        }
        if (d != null) {
          int w = d.getIntrinsicWidth() > 0 ? d.getIntrinsicWidth() : 192;
          int h = d.getIntrinsicHeight() > 0 ? d.getIntrinsicHeight() : 192;
          Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
          Canvas c = new Canvas(bmp);
          d.setBounds(0, 0, w, h);
          d.draw(c);
          return bmp;
        }
      }
    } catch (Throwable ignored) {
    }
    return null;
  }

  @SuppressWarnings("deprecation")
  public static Notification.Builder setLargeIconCompat(Notification.Builder builder, Object icon) {
    if (builder == null) return builder;
    if (icon instanceof Bitmap) {
      return builder.setLargeIcon((Bitmap) icon);
    } else if (Build.VERSION.SDK_INT >= 23 && icon instanceof android.graphics.drawable.Icon) {
      return builder.setLargeIcon((android.graphics.drawable.Icon) icon);

    }
    return builder;
  }

  @SuppressWarnings("deprecation")
  public static Notification.Builder setSmallIconCompat(Notification.Builder builder, Object smallIcon) {
    if (builder == null || smallIcon == null) return builder;
    if (smallIcon instanceof Integer) {
      return builder.setSmallIcon(((Integer) smallIcon).intValue());
    } else if (Build.VERSION.SDK_INT >= 23 && smallIcon instanceof android.graphics.drawable.Icon) {
      return builder.setSmallIcon((android.graphics.drawable.Icon) smallIcon);
    }
    return builder;
  }

  @SuppressWarnings("deprecation")
  public static void addLegacyAction(Notification.Builder builder, NotificationCompat.Action action) {
    if (builder == null || action == null) return;
    IconCompat ic = action.getIconCompat();
    int iconRes = -1;
    if (ic != null) {
      try { iconRes = ic.getResId(); } catch (Throwable ignored) {}
    }
    if (iconRes <= 0) {
      iconRes = android.R.drawable.ic_media_play;
    }
    Notification.Action.Builder ab = new Notification.Action.Builder(
        iconRes, action.getTitle(), action.getActionIntent());
    if (action.getExtras() != null) {
      ab.addExtras(new android.os.Bundle(action.getExtras()));
    }
    builder.addAction(ab.build());
  }
}

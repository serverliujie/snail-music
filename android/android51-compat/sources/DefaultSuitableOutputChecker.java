package androidx.media3.exoplayer;

import android.content.Context;
import android.os.Looper;
import androidx.media3.common.util.Clock;

/** Android 5.1 (API 22) compatible stub: always treat current output as suitable. */
public final class DefaultSuitableOutputChecker implements SuitableOutputChecker {
  public DefaultSuitableOutputChecker() {}

  @Override
  public void enable(SuitableOutputChecker.Callback callback, Context context,
      Looper playerLooper, Looper mainLooper, Clock clock) {}

  @Override
  public void disable() {}

  @Override
  public boolean isSelectedOutputSuitableForPlayback() {
    return true;
  }
}

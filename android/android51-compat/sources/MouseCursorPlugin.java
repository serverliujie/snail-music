package io.flutter.plugin.mouse;

import android.os.Build;
import android.view.PointerIcon;
import io.flutter.embedding.engine.systemchannels.MouseCursorChannel;
import java.util.HashMap;

/** Android 5.1 (API 22) compatible MouseCursorPlugin: PointerIcon requires API 24. */
public class MouseCursorPlugin {
  private final MouseCursorViewDelegate mView;
  private final MouseCursorChannel mouseCursorChannel;
  private static HashMap<String, Integer> systemCursorConstants;

  public MouseCursorPlugin(
      MouseCursorViewDelegate view, MouseCursorChannel mouseCursorChannel) {
    this.mView = view;
    this.mouseCursorChannel = mouseCursorChannel;
    this.mouseCursorChannel.setMethodHandler(new MouseCursorChannel.MouseCursorMethodHandler() {
      @Override
      public void activateSystemCursor(String kind) {
        if (Build.VERSION.SDK_INT < 24) {
          return;
        }
        PointerIcon icon = resolveSystemCursor(kind);
        if (icon != null) {
          mView.setPointerIcon(icon);
        }
      }
    });
  }

  private PointerIcon resolveSystemCursor(String kind) {
    if (Build.VERSION.SDK_INT < 24) {
      return null;
    }
    if (systemCursorConstants == null) {
      systemCursorConstants = buildConstants();
    }
    Integer cursorConstant = systemCursorConstants.get(kind);
    int code = cursorConstant != null ? cursorConstant : 1000;
    return mView.getSystemPointerIcon(code);
  }

  private static HashMap<String, Integer> buildConstants() {
    HashMap<String, Integer> map = new HashMap<>();
    map.put("alias", 1010);
    map.put("allScroll", 1013);
    map.put("basic", 1000);
    map.put("cell", 1006);
    map.put("click", 1002);
    map.put("contextMenu", 1001);
    map.put("copy", 1011);
    map.put("forbidden", 1012);
    map.put("grab", 1020);
    map.put("grabbing", 1021);
    map.put("help", 1003);
    map.put("move", 1013);
    map.put("none", 0);
    map.put("noDrop", 1012);
    map.put("precise", 1007);
    map.put("text", 1008);
    map.put("resizeColumn", 1014);
    map.put("resizeDown", 1015);
    map.put("resizeUpLeft", 1016);
    map.put("resizeDownRight", 1017);
    map.put("resizeLeft", 1014);
    map.put("resizeLeftRight", 1014);
    map.put("resizeRight", 1014);
    map.put("resizeRow", 1015);
    map.put("resizeUp", 1015);
    map.put("resizeUpDown", 1015);
    map.put("resizeUpLeftDownRight", 1017);
    map.put("resizeUpRightDownLeft", 1016);
    map.put("verticalText", 1009);
    map.put("wait", 1004);
    map.put("zoomIn", 1018);
    map.put("zoomOut", 1019);
    return map;
  }

  public void destroy() {
    mouseCursorChannel.setMethodHandler(null);
  }

  public interface MouseCursorViewDelegate {
    PointerIcon getSystemPointerIcon(int type);
    void setPointerIcon(PointerIcon icon);
  }
}

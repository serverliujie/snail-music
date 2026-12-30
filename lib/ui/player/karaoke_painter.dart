import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../../models/music_models.dart';

/// 逐字卡拉OK着色 painter：底层整行 base 色，上层按每个字的播放进度
/// 裁剪绘制高亮层。
///
/// 生命周期契约：本 Flutter 版本的 [CustomPainter] 没有 dispose 钩子，
/// 框架不会回收 painter 持有的 TextPainter 原生排版资源——必须由持有方
/// （LyricText 的 State）在替换/销毁时显式调用 [release]。
///
/// 性能约定（车机/移动端共用，低端设备每帧都在跑）：
/// - 每个词对应的选区矩形在构造时一次性缓存（只依赖排版，不随进度变化），
///   不再每帧对每个词调用 `getBoxesForSelection`；
/// - 相邻/重叠的高亮矩形按视觉行合并后整段裁剪绘制一次高亮层，整行点亮时
///   只需 1 次 clip + 1 次 TextPainter.paint（旧实现是每个词把整行重画一遍）；
/// - 支持 [positionListenable]：传入后由 CustomPaint 的 repaint 监听驱动重绘，
///   进度变化不触发任何 Widget rebuild/layout（移动端全屏歌词、车机歌词使用）。
class KaraokeLinePainter extends CustomPainter {
  KaraokeLinePainter({
    required this.line,
    required Duration position,
    ValueListenable<Duration>? positionListenable,
    required this.style,
    required this.baseColor,
    required this.activeColor,
    required this.textDirection,
    required this.textAlign,
    required this.maxLines,
    required this.maxWidth,
  }) : _fixedPosition = position,
       positionListenable = positionListenable,
       _ownsPainters = true,
       super(repaint: positionListenable) {
    // 对齐修复：TextPainter.layout 的 minWidth 缺省为 0，段宽会收缩为
    // 文本固有宽，textAlign 无从生效（paint 恒从最左起画——激活行无视
    // 居中/右对齐设置的根因）。多行排版路径把段宽撑到 maxWidth，让
    // textAlign 在整行宽度内分配；单行路径（maxWidth 为 infinity，海报
    // 页跑马灯按内容宽滚动）保持固有宽。
    final forcedWidth =
        (maxLines == 1 || maxWidth == double.infinity) ? 0.0 : maxWidth;
    _textPainter = TextPainter(
      text: TextSpan(
        text: line.text,
        style: style.copyWith(color: baseColor),
      ),
      textDirection: textDirection,
      textAlign: textAlign,
      maxLines: maxLines,
    )..layout(
      minWidth: forcedWidth,
      maxWidth: maxLines == 1 ? double.infinity : maxWidth,
    );
    // 高亮 painter 必须与主 painter 共享同一份排版参数（仅颜色不同），
    // 否则逐字裁剪矩形会与高亮文字错位。paint() 只做裁剪与复绘。
    _highlightPainter = TextPainter(
      text: TextSpan(
        text: line.text,
        style: style.copyWith(color: activeColor),
      ),
      textDirection: textDirection,
      textAlign: textAlign,
      maxLines: maxLines,
    )..layout(
      minWidth: forcedWidth,
      maxWidth: maxLines == 1 ? double.infinity : maxWidth,
    );
    _wordRects = _collectWordRects();
  }

  KaraokeLinePainter._reuse({
    required this.line,
    required Duration position,
    required this.style,
    required this.baseColor,
    required this.activeColor,
    required this.textDirection,
    required this.textAlign,
    required this.maxLines,
    required this.maxWidth,
    required TextPainter textPainter,
    required TextPainter highlightPainter,
    required List<List<Rect>> wordRects,
  }) : _fixedPosition = position,
       positionListenable = null,
       _textPainter = textPainter,
       _highlightPainter = highlightPainter,
       _wordRects = wordRects,
       _ownsPainters = true,
       super(repaint: null);

  final LyricLine line;
  final TextStyle style;
  final Color baseColor;
  final Color activeColor;
  final TextDirection textDirection;
  final TextAlign textAlign;
  final int? maxLines;
  final double maxWidth;

  /// 非 null 时进度由此监听对象实时提供（由 RenderCustomPaint 直接驱动重绘）。
  final ValueListenable<Duration>? positionListenable;

  /// 非监听模式下的固定进度（海报页预览、桌面歌词列表等 setState 驱动路径）。
  final Duration _fixedPosition;

  late final TextPainter _textPainter;
  late final TextPainter _highlightPainter;

  /// 每个词在排版结果中的选区矩形（构造时缓存，不随进度变化）。
  late final List<List<Rect>> _wordRects;

  bool _ownsPainters;

  double get width => _textPainter.width;
  double get height => _textPainter.height;

  Duration get position => positionListenable?.value ?? _fixedPosition;

  List<List<Rect>> _collectWordRects() {
    final words = line.words;
    if (words.isEmpty) return const [];
    final result = <List<Rect>>[];
    var start = 0;
    final textLength = line.text.length;
    for (final word in words) {
      final end = start + word.text.length;
      if (end > start && end <= textLength) {
        final boxes = _textPainter.getBoxesForSelection(
          TextSelection(baseOffset: start, extentOffset: end),
        );
        result.add([for (final box in boxes) box.toRect()]);
      } else {
        result.add(const []);
      }
      start = end;
    }
    return result;
  }

  /// 用新的播放位置生成共享排版结果的副本：不重新 layout，直接复用
  /// 本实例的两个 TextPainter 与词选区缓存。调用后本实例放弃所有权
  /// （不再可释放），由副本负责最终释放。
  KaraokeLinePainter withPosition(Duration newPosition) {
    _ownsPainters = false;
    return KaraokeLinePainter._reuse(
      line: line,
      position: newPosition,
      style: style,
      baseColor: baseColor,
      activeColor: activeColor,
      textDirection: textDirection,
      textAlign: textAlign,
      maxLines: maxLines,
      maxWidth: maxWidth,
      textPainter: _textPainter,
      highlightPainter: _highlightPainter,
      wordRects: _wordRects,
    );
  }

  /// 释放原生排版资源（框架无 dispose 钩子，必须由持有方显式调用）。
  /// 已让渡所有权（withPosition 之后）的实例调用是安全的空操作。
  void release() {
    if (!_ownsPainters) return;
    _ownsPainters = false;
    _textPainter.dispose();
    _highlightPainter.dispose();
  }

  @override
  void paint(Canvas canvas, Size size) {
    _textPainter.paint(canvas, Offset.zero);
    final words = line.words;
    if (words.isEmpty) return;
    final current = position;
    final rects = <Rect>[];
    for (var i = 0; i < words.length && i < _wordRects.length; i++) {
      final progress = _wordProgress(words[i], current);
      if (progress <= 0) continue;
      for (final box in _wordRects[i]) {
        final clipWidth = box.width * progress.clamp(0, 1);
        if (clipWidth <= 0) continue;
        rects.add(Rect.fromLTWH(box.left, box.top, clipWidth, box.height));
      }
    }
    if (rects.isEmpty) return;
    // 合并同一行内相邻/重叠的高亮段：整行点亮时只需一次裁剪+一次高亮绘制。
    for (final rect in _mergeAdjacentRects(rects)) {
      canvas.save();
      canvas.clipRect(rect);
      _highlightPainter.paint(canvas, Offset.zero);
      canvas.restore();
    }
  }

  List<Rect> _mergeAdjacentRects(List<Rect> rects) {
    final merged = <Rect>[];
    const eps = 0.5;
    for (final rect in rects) {
      var placed = false;
      for (var i = merged.length - 1; i >= 0; i--) {
        final m = merged[i];
        final sameLine =
            (rect.top - m.top).abs() < eps &&
            (rect.bottom - m.bottom).abs() < eps;
        if (!sameLine) continue;
        final touches = rect.left <= m.right + eps && rect.right >= m.left - eps;
        if (!touches) continue;
        merged[i] = m.expandToInclude(rect);
        placed = true;
        break;
      }
      if (!placed) merged.add(rect);
    }
    return merged;
  }

  double _wordProgress(LyricWord word, Duration current) {
    if (current < word.time) return 0;
    final durationMs = word.duration.inMilliseconds;
    if (durationMs <= 0) return 1;
    final elapsed = current.inMilliseconds - word.time.inMilliseconds;
    return (elapsed / durationMs).clamp(0, 1).toDouble();
  }

  @override
  bool shouldRepaint(covariant KaraokeLinePainter oldDelegate) {
    return oldDelegate.position != position ||
        oldDelegate.positionListenable != positionListenable ||
        oldDelegate.line != line ||
        oldDelegate.style != style ||
        oldDelegate.maxWidth != maxWidth ||
        // 对齐/方向变更必须重绘：否则播放中切换对齐方式，激活行仍按
        // 旧对齐绘制（CustomPaint 对新旧 painter 实例也要经此判定）。
        oldDelegate.textAlign != textAlign ||
        oldDelegate.textDirection != textDirection;
  }
}

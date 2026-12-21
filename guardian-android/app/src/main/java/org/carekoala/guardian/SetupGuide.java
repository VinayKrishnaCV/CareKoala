package org.carekoala.guardian;

final class SetupGuide {
  static final int CLOSED = -1;
  static final int COUNT = 3;
  private int step = CLOSED;

  void restore(int savedStep) {
    step = savedStep >= 0 && savedStep < COUNT ? savedStep : CLOSED;
  }

  void offer(boolean dismissed, boolean hasPeople, boolean notification) {
    if (!dismissed && !hasPeople && !notification) open();
  }

  void open() {
    step = 0;
  }

  void close() {
    step = CLOSED;
  }

  int step() {
    return step;
  }

  boolean visible() {
    return step != CLOSED;
  }

  boolean last() {
    return step == COUNT - 1;
  }

  void next() {
    if (visible() && !last()) step++;
  }

  void back() {
    if (visible()) step--;
  }
}

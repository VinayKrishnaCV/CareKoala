package org.carekoala.guardian;

enum AlertAccess {
  ALLOWED(""),
  APP_BLOCKED("Android has blocked Guardian notifications. Allow them to receive alerts."),
  CHANNEL_BLOCKED("Android has muted check-in requests. Enable them to see alerts and unlock requests.");

  final String warning;

  AlertAccess(String warning) {
    this.warning = warning;
  }

  static AlertAccess check(boolean appEnabled, boolean channelBlocked) {
    if (!appEnabled) return APP_BLOCKED;
    return channelBlocked ? CHANNEL_BLOCKED : ALLOWED;
  }
}

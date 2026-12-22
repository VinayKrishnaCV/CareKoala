package org.carekoala.guardian;

final class UnlockAuthorization {
  private static final long MAX_AGE_MS = 120_000;
  private String profile;
  private String event;
  private int action;
  private long started;

  void begin(String profile, String event, int action, long now) {
    if (this.profile != null) throw new IllegalStateException("Finish device verification first.");
    this.profile = profile;
    this.event = event;
    this.action = action;
    started = now;
  }

  String consume(String currentProfile, int request, boolean verified, long now) {
    String authorizedEvent = null;
    if (verified && profile != null && profile.equals(currentProfile) && action == request
        && now >= started && now - started <= MAX_AGE_MS) {
      authorizedEvent = event;
    }
    clear();
    return authorizedEvent;
  }

  void clear() {
    profile = null;
    event = null;
    action = 0;
    started = 0;
  }
}

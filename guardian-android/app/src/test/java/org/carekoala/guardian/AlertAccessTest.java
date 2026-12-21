package org.carekoala.guardian;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class AlertAccessTest {
  @Test public void appPermissionTakesPriorityOverChannel() {
    assertEquals(AlertAccess.APP_BLOCKED, AlertAccess.check(false, false));
    assertEquals(AlertAccess.APP_BLOCKED, AlertAccess.check(false, true));
  }

  @Test public void blockedCheckinsAreVisibleEvenWithAppPermission() {
    assertEquals(AlertAccess.CHANNEL_BLOCKED, AlertAccess.check(true, true));
    assertEquals(AlertAccess.ALLOWED, AlertAccess.check(true, false));
  }
}

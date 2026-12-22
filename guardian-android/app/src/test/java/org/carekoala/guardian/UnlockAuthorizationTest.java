package org.carekoala.guardian;

import static org.junit.Assert.*;
import org.junit.Test;

public class UnlockAuthorizationTest {
  private final UnlockAuthorization auth = new UnlockAuthorization();

  @Test public void approvalIsSingleUse() {
    auth.begin("a", "event-1", 23, 100);
    assertEquals("event-1", auth.consume("a", 23, true, 101));
    assertNull(auth.consume("a", 23, true, 102));
  }

  @Test public void cancelOrChangeInvalidatesApproval() {
    auth.begin("a", "event-1", 23, 100);
    assertNull(auth.consume("a", 23, false, 101));
    assertNull(auth.consume("a", 23, true, 102));
    auth.begin("a", "event-1", 23, 100);
    assertNull(auth.consume("b", 23, true, 101));
    auth.begin("a", "event-1", 22, 100);
    assertNull(auth.consume("a", 23, true, 101));
  }

  @Test public void lateOrUnsolicitedResultIsIgnored() {
    assertNull(auth.consume("a", 23, true, 101));
    auth.begin("a", "event-1", 23, 100);
    assertNull(auth.consume("a", 23, true, 120101));
  }
}

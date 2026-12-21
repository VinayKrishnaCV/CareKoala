package org.carekoala.guardian;

import static org.junit.Assert.*;
import org.junit.Test;

public final class SetupGuideTest {
  @Test public void onlyOffersOnFreshLaunch() {
    for (int flags = 0; flags < 8; flags++) {
      SetupGuide guide = new SetupGuide();
      guide.offer((flags & 1) != 0, (flags & 2) != 0, (flags & 4) != 0);
      assertEquals(flags == 0, guide.visible());
    }
  }

  @Test public void restoredGuideSupportsBackDismissAndReplay() {
    SetupGuide guide = new SetupGuide();
    guide.open();
    guide.next();
    SetupGuide restored = new SetupGuide();
    restored.restore(guide.step());
    assertEquals(1, restored.step());
    restored.next();
    restored.next();
    assertTrue(restored.last());
    restored.back();
    restored.back();
    restored.back();
    assertFalse(restored.visible());
    restored.open();
    assertEquals(0, restored.step());
    restored.close();
    restored.next();
    assertFalse(restored.visible());
    restored.restore(SetupGuide.COUNT);
    assertFalse(restored.visible());
  }
}

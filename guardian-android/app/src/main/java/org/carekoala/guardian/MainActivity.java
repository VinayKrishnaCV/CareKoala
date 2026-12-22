package org.carekoala.guardian;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.*;
import android.view.*;
import android.widget.*;
import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.appcompat.app.AppCompatDelegate;
import androidx.core.content.ContextCompat;
import androidx.lifecycle.ViewModelProvider;
import com.google.android.material.appbar.MaterialToolbar;
import com.google.android.material.bottomnavigation.BottomNavigationView;
import com.google.android.material.button.MaterialButton;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import com.google.android.material.textfield.TextInputEditText;
import com.google.android.material.textfield.TextInputLayout;
import com.google.zxing.integration.android.IntentIntegrator;
import com.google.zxing.integration.android.IntentResult;
import org.json.*;

public final class MainActivity extends AppCompatActivity {
  private static final int PEOPLE = 1, ADD = 2, SETTINGS = 3, REVEAL = 22, SEND = 23;
  private LinearLayout content;
  private ScrollView scroll;
  private String renderedKey = "";
  private BottomNavigationView nav;
  private TextView pageStatus;
  private MaterialButton cancelPairing;
  private EditText code, guardianName;
  private GuardianState ui;
  private SharedPreferences.OnSharedPreferenceChangeListener changes;
  private boolean refreshQueued;
  private final OnBackPressedCallback guideBack =
      new OnBackPressedCallback(false) {
        @Override
        public void handleOnBackPressed() {
          if (ui.guide.step() == 0) dismissGuide(false);
          else {
            ui.guide.back();
            render();
          }
        }
      };

  private int dp(int n) {
    return Math.round(n * getResources().getDisplayMetrics().density);
  }

  @Override
  public void onCreate(Bundle state) {
    AppCompatDelegate.setDefaultNightMode(
        getSharedPreferences("appearance", 0)
            .getInt("night_mode", AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM));
    super.onCreate(state);
    ui = new ViewModelProvider(this).get(GuardianState.class);
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
    if (!ui.initialized && state != null) {
      ui.detail = state.getString("detail", "");
      ui.page = state.getInt("page", PEOPLE);
      ui.guide.restore(state.getInt("guide", SetupGuide.CLOSED));
    } else if (!ui.initialized) {
      try {
        ui.guide.offer(
            getSharedPreferences("appearance", 0).getBoolean("setup_seen", false),
            PairStore.list(this).length() > 0,
            getIntent().hasExtra("profile_id"));
      } catch (Exception ignored) {
        // Open People so that a storage error is visible.
      }
    }
    ui.initialized = true;
    getOnBackPressedDispatcher().addCallback(this, guideBack);
    LinearLayout root = new LinearLayout(this);
    root.setOrientation(LinearLayout.VERTICAL);
    root.setBackgroundColor(color(R.color.ck_background));
    MaterialToolbar toolbar = new MaterialToolbar(this);
    toolbar.setTitle("CareKoala Guardian");
    toolbar.setTitleTextColor(color(R.color.ck_text));
    toolbar.setBackgroundColor(color(R.color.ck_background));
    toolbar.setPadding(0, 0, dp(8), 0);
    boolean dark =
        (getResources().getConfiguration().uiMode
                & android.content.res.Configuration.UI_MODE_NIGHT_MASK)
            == android.content.res.Configuration.UI_MODE_NIGHT_YES;
    new androidx.core.view.WindowInsetsControllerCompat(getWindow(), getWindow().getDecorView())
        .setAppearanceLightNavigationBars(!dark);
    toolbar
        .getMenu()
        .add(0, 4, 0, dark ? R.string.theme_light : R.string.theme_dark)
        .setIcon(dark ? R.drawable.ic_theme_light : R.drawable.ic_theme_dark)
        .setShowAsAction(MenuItem.SHOW_AS_ACTION_IF_ROOM);
    toolbar.setOnMenuItemClickListener(
        item -> {
          if (item.getItemId() != 4) return false;
          captureDraft();
          int mode = dark ? AppCompatDelegate.MODE_NIGHT_NO : AppCompatDelegate.MODE_NIGHT_YES;
          getSharedPreferences("appearance", 0).edit().putInt("night_mode", mode).apply();
          AppCompatDelegate.setDefaultNightMode(mode);
          return true;
        });
    root.addView(toolbar, new LinearLayout.LayoutParams(-1, dp(56)));
    scroll = new ScrollView(this);
    scroll.setFillViewport(true);
    content = new LinearLayout(this);
    content.setOrientation(LinearLayout.VERTICAL);
    content.setPadding(dp(16), dp(8), dp(16), dp(20));
    scroll.addView(content);
    root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
    nav = new BottomNavigationView(this);
    nav.setBackgroundColor(color(R.color.ck_surface));
    nav.getMenu().add(0, PEOPLE, 0, "People").setIcon(R.drawable.ic_people);
    nav.getMenu().add(0, ADD, 1, "Add person").setIcon(R.drawable.ic_add);
    nav.getMenu().add(0, SETTINGS, 2, "Settings").setIcon(R.drawable.ic_settings);
    root.addView(nav);
    setContentView(root);
    root.setOnApplyWindowInsetsListener(
        (v, insets) -> {
          v.setPadding(
              insets.getSystemWindowInsetLeft(),
              insets.getSystemWindowInsetTop(),
              insets.getSystemWindowInsetRight(),
              insets.getSystemWindowInsetBottom());
          return insets;
        });
    nav.setSelectedItemId(ui.page);
    nav.setOnItemSelectedListener(
        item -> {
          if (ui.isPairing() && item.getItemId() != ADD) {
            new MaterialAlertDialogBuilder(this)
                .setTitle("Cancel pairing?")
                .setMessage("Saved connections will be retained.")
                .setNegativeButton("Continue pairing", null)
                .setPositiveButton(
                    "Cancel pairing",
                    (d, w) -> {
                      ui.cancelEnrollment();
                      nav.setSelectedItemId(item.getItemId());
                    })
                .show();
            return false;
          }
          if (ui.page == ADD && item.getItemId() == ADD) captureDraft();
          if (ui.page == ADD && item.getItemId() != ADD) ui.draftCode = "";
          ui.page = item.getItemId();
          ui.detail = "";
          render();
          return true;
        });
    changes =
        (prefs, key) -> {
          if (ui.page == PEOPLE && !refreshQueued) {
            refreshQueued = true;
            content.post(
                () -> {
                  refreshQueued = false;
                  if (ui.page == PEOPLE && !isFinishing()) render();
                });
          }
        };
    getSharedPreferences("receiver", 0).registerOnSharedPreferenceChangeListener(changes);
    if (state == null) openNotification(getIntent());
    render();
    ui.updates()
        .observe(
            this,
            update -> {
              if (update == null || !ui.isCurrent(update)) return;
              if (!update.profileId.isEmpty()) {
                ui.consumeUpdate();
                act(
                    () -> {
                      ReceiverState.enabled(this, true);
                      enableReceiver();
                      ui.detail = update.profileId;
                      nav.setSelectedItemId(PEOPLE);
                      ui.detail = update.profileId;
                      render();
                      Toast.makeText(this, "Pairing saved", Toast.LENGTH_SHORT).show();
                    });
              } else if (ui.page == ADD && pageStatus != null) pageStatus.setText(update.message);
            });
  }

  @Override
  protected void onResume() {
    super.onResume();
    ReceiverState.resume(this);
    if (content != null && (ui.page == PEOPLE || ui.page == SETTINGS)) render();
  }

  @Override
  protected void onNewIntent(Intent intent) {
    super.onNewIntent(intent);
    setIntent(intent);
    openNotification(intent);
    render();
  }

  private void openNotification(Intent intent) {
    String id = intent.getStringExtra("profile_id");
    if (id == null) return;
    try {
      PairStore.profile(this, id);
    } catch (Exception e) {
      return;
    }
    if (ui.isPairing()) {
      new MaterialAlertDialogBuilder(this)
          .setTitle("Open this check-in?")
          .setMessage("Your current pairing attempt will close. Existing people stay connected.")
          .setNegativeButton("Keep pairing", null)
          .setPositiveButton(
              "Open check-in",
              (d, w) -> {
                ui.cancelEnrollment();
                openNotification(intent);
                render();
              })
          .show();
      return;
    }
    try {
      PairStore.select(this, id);
      ui.guide.close();
      ui.detail = id;
      ui.page = PEOPLE;
      nav.setSelectedItemId(PEOPLE);
      ui.detail = id;
    } catch (Exception ignored) {
    }
  }

  @Override
  protected void onSaveInstanceState(Bundle out) {
    captureDraft();
    super.onSaveInstanceState(out);
    out.putString("detail", ui.detail);
    out.putInt("page", ui.page);
    out.putInt("guide", ui.guide.step());
  }

  @Override
  protected void onDestroy() {
    getSharedPreferences("receiver", 0).unregisterOnSharedPreferenceChangeListener(changes);
    super.onDestroy();
  }

  private void render() {
    String key = ui.page + ":" + ui.detail + ":" + ui.guide.step();
    int y = key.equals(renderedKey) ? scroll.getScrollY() : 0;
    renderedKey = key;
    content.removeAllViews();
    nav.setVisibility(ui.guide.visible() ? View.GONE : View.VISIBLE);
    guideBack.setEnabled(ui.guide.visible());
    if (!ui.guide.visible()) androidx.core.view.ViewCompat.setAccessibilityPaneTitle(content, null);
    pageStatus = null;
    try {
      if (ui.guide.visible()) guidePage();
      else if (ui.page == ADD) addPage();
      else if (ui.page == SETTINGS) settingsPage();
      else if (!ui.detail.isEmpty()) personPage(ui.detail);
      else peoplePage();
    } catch (Exception e) {
      message(e.getMessage());
      button(
          content,
          "Back to people",
          () -> {
            ui.detail = "";
            ui.page = PEOPLE;
            nav.setSelectedItemId(PEOPLE);
            render();
          },
          true);
    }
    scroll.post(() -> scroll.scrollTo(0, y));
  }

  private void dismissGuide(boolean continueSetup) {
    ui.guide.close();
    getSharedPreferences("appearance", 0).edit().putBoolean("setup_seen", true).apply();
    if (continueSetup) nav.setSelectedItemId(ADD);
    else render();
  }

  private void illustration(LinearLayout parent, int drawable) {
    ImageView image = new ImageView(this);
    image.setImageResource(drawable);
    image.setScaleType(ImageView.ScaleType.FIT_CENTER);
    image.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
    int height = Math.min(184, getResources().getConfiguration().screenHeightDp / 4);
    parent.addView(image, new LinearLayout.LayoutParams(-1, dp(height)));
  }

  private void guidePage() {
    int step = ui.guide.step();
    int[] images = {R.drawable.guide_pc, R.drawable.guide_pair, R.drawable.guide_alert};
    String[] titles = {"Guardian check-ins", "Pair with a PC", "Test delivery"};
    String[] copy = {
      "Agree on monitoring with the person using the PC. Their screen text stays on their PC."
          + " This phone receives encrypted check-in requests over the internet.",
      "On the PC, open Guardian and select Create pairing QR & code. On this phone, choose"
          + " Add person and scan the QR. Ask them to approve your name on the PC.",
      "Allow notifications here. On the PC, choose Guardian, then Send test notification."
          + " Confirm it arrives before they turn on real mode."
    };
    String[] hints = {
      "In real mode, a score of 6–7 sends an alert. At 8 or higher the PC also pauses for"
          + " guardian unlock.",
      "Pairing remotely? Enter the private CK2 code instead. It expires after 10 minutes.",
      "Set a screen lock on this phone. When a PC pauses, check in with the person first,"
          + " then verify your identity to unlock it."
    };
    LinearLayout hero = card(content);
    hero.setBackground(surface(R.color.ck_accent_container));
    illustration(hero, images[step]);
    LinearLayout progress = new LinearLayout(this);
    progress.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
    for (int i = 0; i < SetupGuide.COUNT; i++) {
      View bar = new View(this);
      bar.setBackground(surface(i <= step ? R.color.ck_accent : R.color.ck_surface_alt));
      LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, dp(5), 1);
      params.setMargins(0, 0, i == SetupGuide.COUNT - 1 ? 0 : dp(6), dp(14));
      progress.addView(bar, params);
    }
    content.addView(progress);
    String count = "Setup · " + (step + 1) + " of " + SetupGuide.COUNT;
    text(content, count, 14, true).setTextColor(color(R.color.ck_accent));
    TextView title = text(content, titles[step], 26, true);
    androidx.core.view.ViewCompat.setAccessibilityHeading(title, true);
    text(content, copy[step], 17, false);
    text(content, hints[step], 15, false).setTextColor(color(R.color.ck_muted));
    button(
        content,
        ui.guide.last() ? "Add person" : "Next",
        () -> {
          if (ui.guide.last()) dismissGuide(true);
          else {
            ui.guide.next();
            render();
          }
        },
        true);
    if (step > 0) button(content, "Back", guideBack::handleOnBackPressed, false);
    button(content, "Skip guide", () -> dismissGuide(false), false).setStrokeWidth(0);
    androidx.core.view.ViewCompat.setAccessibilityPaneTitle(content, count + ". " + titles[step]);
  }

  private void peoplePage() throws Exception {
    text(content, "People", 26, true);
    JSONArray profiles = PairStore.list(this);
    LinearLayout summary = card(content);
    summary.setBackground(surface(R.color.ck_accent_container));
    if (profiles.length() == 0) {
      illustration(summary, R.drawable.guide_pair);
      text(summary, "Pair your first PC", 21, true);
      text(summary, "Open CareKoala on the PC and choose Guardian to create a private code.", 16, false);
      button(summary, "Add person", () -> nav.setSelectedItemId(ADD), true);
      button(content, "Setup guide", this::openGuide, false);
      return;
    }
    boolean receiving = ReceiverState.enabled(this);
    text(summary, profiles.length() + (profiles.length() == 1 ? " paired PC" : " paired PCs"), 19, true);
    if (!receiving) text(summary, "All alerts paused", 16, false);
    showNotificationWarning(summary);
    button(
        summary,
        receiving ? "Pause all alerts" : "Resume all alerts",
        () -> {
          if (ReceiverState.enabled(this)) {
            ReceiverState.enabled(this, false);
            stopService(new Intent(this, GuardianService.class));
          } else enableReceiver();
          render();
        },
        !receiving);
    for (boolean urgent : new boolean[] {true, false}) {
      for (int i = 0; i < profiles.length(); i++) {
        JSONObject profile = profiles.getJSONObject(i);
        if (profile.getBoolean("hasLockdown") == urgent) personRow(profile, receiving, urgent);
      }
    }
  }

  private void personRow(JSONObject profile, boolean receiving, boolean urgent) throws Exception {
    String id = profile.getString("id"), name = profile.getString("name");
    LinearLayout item = card(content);
    LinearLayout header = new LinearLayout(this);
    header.setGravity(Gravity.CENTER_VERTICAL);
    item.addView(header);
    TextView avatar = new TextView(this);
    avatar.setText(name.isEmpty() ? "?" : name.substring(0, name.offsetByCodePoints(0, 1))
        .toUpperCase(java.util.Locale.getDefault()));
    avatar.setBackground(surface(R.color.ck_accent_container));
    avatar.setTextColor(color(R.color.ck_text));
    avatar.setTextSize(18);
    avatar.setGravity(Gravity.CENTER);
    avatar.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
    LinearLayout.LayoutParams icon = new LinearLayout.LayoutParams(dp(44), dp(44));
    icon.setMargins(0, 0, dp(14), dp(8));
    header.addView(avatar, icon);
    LinearLayout labels = new LinearLayout(this);
    labels.setOrientation(LinearLayout.VERTICAL);
    header.addView(labels, new LinearLayout.LayoutParams(0, -2, 1));
    text(labels, name, 19, true);
    String connection = !receiving ? "All alerts paused"
        : !profile.getBoolean("enabled") ? "Paused for this person" : connectionStatus(id);
    text(labels, connection, 15, false).setTextColor(color(R.color.ck_muted));
    if (urgent) text(item, "Unlock request received", 16, true).setTextColor(color(R.color.ck_error));
    MaterialButton action = button(
        item, urgent ? "Review check-in" : "View person",
        () -> {
          PairStore.select(this, id);
          ui.detail = id;
          render();
        }, urgent);
    action.setContentDescription(action.getText() + " · " + name);
  }

  private void personPage(String id) throws Exception {
    JSONObject profile = PairStore.profile(this, id);
    String name = profile.getString("name");
    button(
        content,
        "‹  All people",
        () -> {
          ui.detail = "";
          render();
        },
        false);
    text(content, name, 22, true);
    LinearLayout connection = card(content);
    text(connection, "Connection", 20, true);
    showNotificationWarning(connection);
    text(
        connection,
        !ReceiverState.enabled(this)
            ? "Receiving is paused for everyone"
            : !profile.optBoolean("enabled", true)
                ? "Paused for this person"
                : connectionStatus(id),
        16,
        false);
    button(
        connection,
        profile.optBoolean("enabled", true)
            ? "Pause alerts for " + name
            : "Resume alerts for " + name,
        () -> {
          boolean enable = !profile.optBoolean("enabled", true);
          PairStore.enabled(this, id, enable);
          if (enable) enableReceiver();
          else ReceiverState.resume(this);
          render();
        },
        false);
    LinearLayout request = card(content);
    text(request, "Guardian check-in", 22, true);
    JSONObject event = PairStore.lockdown(this, id);
    if (event == null)
      text(
          request,
          profile.has("unlock_confirmed")
              ? "PC unlocked. No pending unlock request."
              : "No pending unlock request. To check delivery, choose Guardian on the PC,"
                    + " then Send test notification.",
          16,
          false);
    else {
      text(
          request,
          (event.optBoolean("test") ? "Demo request" : "Latest unlock request")
              + " · "
              + new java.text.SimpleDateFormat("d MMM, h:mm a", java.util.Locale.getDefault())
                  .format(new java.util.Date(event.getLong("issued_at") * 1000)),
          16,
          false);
      text(request, "Check in with " + name + " before unlocking their PC.", 16, false);
      String eventId = event.getString("id");
      boolean sent = eventId.equals(profile.optString("unlock_sent"));
      button(
          request,
          sent ? "Send unlock again" : "Unlock " + name + "'s PC",
          () -> confirmIdentity(id, eventId, SEND),
          true);
      button(request, "Read key instead", () -> confirmIdentity(id, eventId, REVEAL), false);
      if (event.getString("id").equals(profile.optString("unlock_sent")))
        text(request, "Unlock sent. Delivery to the PC is not yet confirmed.", 14, false);
      text(
          request,
          "Both actions require your phone PIN or biometric. The key stays private.",
          14,
          false);
    }
    if (event != null) {
      content.removeView(request);
      content.addView(request, content.indexOfChild(connection));
    }
    LinearLayout manage = card(content);
    text(manage, "Manage person", 20, true);
    button(manage, "Rename", () -> rename(id, name), false);
    button(
        manage,
        "Connection details",
        () ->
            new MaterialAlertDialogBuilder(this)
                .setTitle("Connection details")
                .setMessage(
                    "Pairing fingerprint\n"
                        + id
                        + "\n\n"
                        + "Public key and alert encryption are set up on this device. Your private"
                        + " key stays in Android Keystore.")
                .setPositiveButton("Done", null)
                .show(),
        false);
    button(
        manage,
        "Remove person",
        () ->
            new MaterialAlertDialogBuilder(this)
                .setTitle("Remove " + name + "?")
                .setMessage(
                    "This phone will stop receiving their alerts. Other people stay connected."
                        + " Their PC may still need its guardian pairing removed.")
                .setNegativeButton("Keep", null)
                .setPositiveButton(
                    "Remove",
                    (d, w) ->
                        act(
                            () -> {
                              PairStore.remove(this, id);
                              ReceiverState.resume(this);
                              ui.detail = "";
                              render();
                            }))
                .show(),
        false);
  }

  private void rename(String id, String name) {
    EditText field = new EditText(this);
    field.setText(name);
    field.setSingleLine(true);
    new MaterialAlertDialogBuilder(this)
        .setTitle("Name this person")
        .setView(field)
        .setNegativeButton("Cancel", null)
        .setPositiveButton(
            "Save",
            (d, w) ->
                act(
                    () -> {
                      PairStore.rename(this, id, field.getText().toString());
                      render();
                    }))
        .show();
  }

  private void addPage() throws Exception {
    text(content, "Add person", 26, true);
    LinearLayout setup = card(content);
    text(setup, "1. Create a code on the PC", 19, true);
    text(setup, "Open Guardian and choose Create pairing QR & code. Keep the PC online.", 16, false);
    text(setup, "2. Identify yourself", 19, true);
    guardianName =
        field(
            setup,
            "Guardian name",
            ui.draftGuardian.isEmpty()
                ? getSharedPreferences("receiver", 0).getString("guardian_name", "Guardian")
                : ui.draftGuardian);
    text(setup, "3. Scan or enter the code", 19, true);
    button(
        setup,
        "Scan PC QR code",
        () ->
            new IntentIntegrator(this)
                .setDesiredBarcodeFormats(IntentIntegrator.QR_CODE)
                .setPrompt("Scan the CareKoala pairing QR shown on the PC")
                .setOrientationLocked(true)
                .setBeepEnabled(false)
                .setCaptureActivity(SecureCaptureActivity.class)
                .initiateScan(),
        true);
    code = field(setup, "Pairing code (CK2-…)", ui.draftCode);
    code.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
    button(setup, "Connect using code", () -> beginEnrollment(code.getText().toString()), false);
    pageStatus =
        text(
            setup,
            "Ask the PC user to approve your name within 10 minutes. Keep the code private.",
            16,
            false);
    pageStatus.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
    cancelPairing = button(
        setup,
        "Cancel pairing",
        () -> {
          if (ui.isPairing()) {
            ui.cancelEnrollment();
          }
          ui.draftCode = "";
          code.setText("");
          pageStatus.setText(R.string.pairing_closed);
          cancelPairing.setVisibility(View.GONE);
        },
        false);
    cancelPairing.setVisibility(ui.isPairing() ? View.VISIBLE : View.GONE);
    text(
        content,
        "The camera is optional. QR scanning happens on this phone; images are not uploaded.",
        14,
        false);
  }

  private void beginEnrollment(String value) throws Exception {
    if (PairStore.list(this).length() >= Profiles.MAX)
      throw new IllegalStateException("Maximum 10 people. Remove a profile before adding another.");
    String name = Profiles.cleanName(guardianName.getText().toString());
    getSharedPreferences("receiver", 0).edit().putString("guardian_name", name).apply();
    ui.draftCode = "";
    ui.draftGuardian = name;
    ui.beginEnrollment(value, name);
    code.setText("");
    pageStatus.setText(R.string.pairing_preparing);
    cancelPairing.setVisibility(View.VISIBLE);
    scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
  }

  private AlertAccess alertAccess() {
    NotificationManager manager = getSystemService(NotificationManager.class);
    NotificationChannel channel = manager.getNotificationChannel("checkins");
    return AlertAccess.check(
        manager.areNotificationsEnabled(),
        channel != null && channel.getImportance() == NotificationManager.IMPORTANCE_NONE);
  }

  private String connectionStatus(String id) {
    return alertAccess() == AlertAccess.APP_BLOCKED
        ? "Notifications disabled"
        : ReceiverState.personStatus(this, id);
  }

  private void showNotificationWarning(LinearLayout container) {
    AlertAccess access = alertAccess();
    if (access == AlertAccess.ALLOWED) return;
    text(container, access.warning, 16, true);
    button(container, "Open notification settings", () -> openNotificationSettings(access), false);
  }

  private void openNotificationSettings(AlertAccess access) {
    Intent appSettings = new Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
        .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, getPackageName());
    if (access == AlertAccess.CHANNEL_BLOCKED) {
      Intent channelSettings = new Intent(android.provider.Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
          .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, getPackageName())
          .putExtra(android.provider.Settings.EXTRA_CHANNEL_ID, "checkins");
      try {
        startActivity(channelSettings);
        return;
      } catch (ActivityNotFoundException ignored) {
        // Some Android variants only expose per-app notification settings.
      }
    }
    startActivity(appSettings);
  }

  private void settingsPage() {
    text(content, "Settings", 26, true);
    button(content, "Setup guide", this::openGuide, false);
    LinearLayout card = card(content);
    text(card, "Notifications", 22, true);
    text(
        card,
        "Keep notifications allowed so you can respond to check-ins. Background recovery also"
            + " depends on Android's battery settings.",
        16,
        false);
    if (alertAccess() == AlertAccess.ALLOWED)
      button(card, "Notification settings", () -> openNotificationSettings(alertAccess()), false);
    else showNotificationWarning(card);
    button(card, "Test on this phone only", () -> testNotification(), false);
    LinearLayout privacy = card(content);
    text(privacy, "Privacy and delivery", 20, true);
    text(
        privacy,
        "Each person has separate encryption keys and alert history. Screen content stays on their"
            + " PC. Only encrypted messages pass through ntfy.sh.",
        16,
        false);
    text(
        privacy,
        "Force stop can pause background delivery until you reopen Guardian. A sent unlock message"
            + " does not confirm that the PC received it.",
        14,
        false);
    try {
      String version = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
      text(content, "CareKoala Guardian " + version, 14, false);
    } catch (PackageManager.NameNotFoundException ignored) {
      text(content, "CareKoala Guardian", 14, false);
    }
  }

  private void openGuide() {
    ui.guide.open();
    render();
  }

  private void confirmIdentity(String id, String eventId, int request) throws Exception {
    JSONObject event = PairStore.lockdown(this, id);
    if (event == null || !eventId.equals(event.getString("id")) || !id.equals(ui.detail))
      throw new IllegalStateException("Review the latest unlock request and try again.");
    KeyguardManager km = getSystemService(KeyguardManager.class);
    if (!km.isDeviceSecure())
      throw new IllegalStateException("Set a phone screen-lock PIN, password or pattern first");
    Intent confirm =
        km.createConfirmDeviceCredentialIntent(
            "CareKoala guardian unlock",
            "Verify it is you before unlocking "
                + PairStore.profile(this, id).getString("name")
                + "'s PC");
    if (confirm == null) throw new IllegalStateException("Device verification is unavailable");
    ui.authorization.begin(id, eventId, request, android.os.SystemClock.elapsedRealtime());
    try {
      startActivityForResult(confirm, request);
    } catch (RuntimeException failure) {
      ui.authorization.clear();
      throw failure;
    }
  }

  @Override
  protected void onActivityResult(int request, int result, Intent data) {
    super.onActivityResult(request, result, data);
    IntentResult scan = IntentIntegrator.parseActivityResult(request, result, data);
    if (scan != null) {
      if (scan.getContents() != null)
        act(
            () -> {
              if (ui.page != ADD) {
                ui.page = ADD;
                render();
              }
              beginEnrollment(scan.getContents());
            });
      else message("Camera scanning closed. You can enter the single code instead.");
      return;
    }
    if (request != REVEAL && request != SEND) return;
    final String id = ui.detail;
    final String eventId = ui.authorization.consume(
        id, request, result == RESULT_OK, android.os.SystemClock.elapsedRealtime());
    if (result != RESULT_OK) {
      message("Verification cancelled. Nothing was sent.");
      return;
    }
    if (eventId == null) {
      message("Review the current unlock request and verify again.");
      return;
    }
    act(
        () -> {
          JSONObject event = PairStore.lockdown(this, id);
          if (event == null || !eventId.equals(event.getString("id")))
            throw new IllegalStateException("A newer request arrived. Review it and verify again.");
          if (request == REVEAL) {
            AlertDialog dialog =
                new MaterialAlertDialogBuilder(this)
                    .setTitle("Unlock key for " + PairStore.profile(this, id).getString("name"))
                    .setMessage(
                        event.getString("key")
                            + "\n\n"
                            + "Use only for this person's latest request. A replacement key"
                            + " invalidates it.")
                    .setPositiveButton("Done", null)
                    .create();
            dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
            dialog.show();
          } else sendUnlock(id, event);
        });
  }

  private void sendUnlock(String id, JSONObject event) {
    message("Sending encrypted unlock key…");
    new Thread(
            () -> {
              try {
                JSONObject pair = PairStore.profile(this, id).getJSONObject("pair");
                Relay.publish(
                    Protocol.unlockTopic(pair),
                    Protocol.sealUnlock(pair, event, System.currentTimeMillis() / 1000));
                PairStore.sent(this, id, event.getString("id"));
                runOnUiThread(
                    () -> {
                      render();
                      message("Unlock sent. The PC will unlock when it receives the key.");
                    });
              } catch (Exception e) {
                runOnUiThread(
                    () ->
                        message("Could not send. Check your connection, or use Read key instead."));
              }
            })
        .start();
  }

  private void enableReceiver() throws Exception {
    if (PairStore.list(this).length() == 0) return;
    ReceiverState.enabled(this, true);
    if (Build.VERSION.SDK_INT >= 33
        && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
            != PackageManager.PERMISSION_GRANTED) {
      requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, 11);
      return;
    }
    if (!getSystemService(NotificationManager.class).areNotificationsEnabled())
      throw new IllegalStateException("Enable Guardian notifications in Android settings");
    ReceiverState.resume(this);
  }

  @Override
  public void onRequestPermissionsResult(int request, String[] permissions, int[] grants) {
    super.onRequestPermissionsResult(request, permissions, grants);
    if (request == 11 || request == 10) {
      if (grants.length > 0 && grants[0] == PackageManager.PERMISSION_GRANTED)
        act(
            () -> {
              if (request == 10) testNotification();
              else ReceiverState.resume(this);
            });
      else message("Allow notifications in Settings to receive check-ins.");
    }
  }

  private void testNotification() throws Exception {
    if (Build.VERSION.SDK_INT >= 33
        && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
            != PackageManager.PERMISSION_GRANTED) {
      requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, 10);
      return;
    }
    NotificationManager nm = getSystemService(NotificationManager.class);
    if (!nm.areNotificationsEnabled())
      throw new IllegalStateException("Enable notifications in Android settings first");
    nm.createNotificationChannel(
        new NotificationChannel(
            "checkins", "Guardian check-in requests", NotificationManager.IMPORTANCE_HIGH));
    AlertAccess access = alertAccess();
    if (access != AlertAccess.ALLOWED) throw new IllegalStateException(access.warning);
    nm.notify(
        2,
        new Notification.Builder(this, "checkins")
            .setSmallIcon(R.drawable.ic_guardian)
            .setContentTitle("CareKoala notification test")
            .setContentText("Local test only. Send a test from the paired PC to check delivery.")
            .setAutoCancel(true)
            .build());
    message("Test notification posted.");
  }

  private int color(int resource) {
    return ContextCompat.getColor(this, resource);
  }

  private void captureDraft() {
    if (ui != null && ui.page == ADD && code != null && guardianName != null) {
      ui.draftCode = code.getText().toString();
      ui.draftGuardian = guardianName.getText().toString();
    }
  }

  private GradientDrawable surface(int resource) {
    GradientDrawable background = new GradientDrawable();
    background.setCornerRadius(dp(20));
    background.setColor(color(resource));
    return background;
  }

  private LinearLayout card(LinearLayout parent) {
    LinearLayout body = new LinearLayout(this);
    body.setOrientation(LinearLayout.VERTICAL);
    body.setPadding(dp(18), dp(18), dp(18), dp(10));
    body.setBackground(surface(R.color.ck_surface));
    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
    lp.bottomMargin = dp(12);
    parent.addView(body, lp);
    return body;
  }

  private TextView text(LinearLayout parent, String value, int size, boolean bold) {
    TextView v = new TextView(this);
    v.setText(value);
    v.setTextSize(size);
    v.setTextColor(color(R.color.ck_text));
    v.setLineSpacing(dp(3), 1);
    if (bold) v.setTypeface(null, Typeface.BOLD);
    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
    lp.bottomMargin = dp(8);
    parent.addView(v, lp);
    return v;
  }

  private EditText field(LinearLayout parent, String label, String value) {
    TextInputLayout layout = new TextInputLayout(this);
    layout.setHint(label);
    layout.setBoxBackgroundMode(TextInputLayout.BOX_BACKGROUND_OUTLINE);
    layout.setBoxCornerRadii(dp(12), dp(12), dp(12), dp(12));
    TextInputEditText edit = new TextInputEditText(layout.getContext());
    edit.setText(value);
    edit.setTextSize(16);
    edit.setSingleLine(true);
    edit.setInputType(
        android.text.InputType.TYPE_CLASS_TEXT
            | android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
    layout.addView(edit);
    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
    lp.bottomMargin = dp(16);
    parent.addView(layout, lp);
    return edit;
  }

  interface Action {
    void run() throws Exception;
  }

  private void act(Action action) {
    try {
      action.run();
    } catch (Exception e) {
      message(
          e.getMessage() == null
              ? "Could not complete that action. Please try again."
              : e.getMessage());
    }
  }

  private MaterialButton button(LinearLayout parent, String label, Action action, boolean primary) {
    MaterialButton b =
        new MaterialButton(
            this,
            null,
            primary
                ? com.google.android.material.R.attr.materialButtonStyle
                : com.google.android.material.R.attr.materialButtonOutlinedStyle);
    b.setText(label);
    b.setAllCaps(false);
    b.setTextSize(15);
    b.setMinHeight(dp(52));
    b.setCornerRadius(dp(24));
    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
    lp.bottomMargin = dp(8);
    parent.addView(b, lp);
    b.setOnClickListener(v -> act(action));
    return b;
  }

  private void message(String text) {
    if (pageStatus != null) pageStatus.setText(text);
    else new MaterialAlertDialogBuilder(this).setMessage(text).setPositiveButton("OK", null).show();
  }
}

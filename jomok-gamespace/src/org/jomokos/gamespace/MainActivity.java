package org.jomokos.gamespace;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final class AppEntry {
        final String label;
        final String pkg;
        final boolean autoGame;
        final String engine;
        boolean tracked;

        AppEntry(String label, String pkg, boolean autoGame, String engine, boolean tracked) {
            this.label = label;
            this.pkg = pkg;
            this.autoGame = autoGame;
            this.engine = engine;
            this.tracked = tracked;
        }
    }

    private LinearLayout appsContainer;
    private TextView statusBanner;
    private TextView overlayWarnBtn;
    private LinearLayout profileRow;
    private final Handler uiHandler = new Handler(Looper.getMainLooper());
    private ExecutorService loader;

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    private GradientDrawable cardBg(int color, int radiusDp, int stroke) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radiusDp));
        if (stroke != 0) d.setStroke(Math.max(1, dp(1)), stroke);
        return d;
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(Color.BLACK);
        getWindow().setNavigationBarColor(Color.BLACK);
        loader = Executors.newSingleThreadExecutor();

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(Color.BLACK);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(18), dp(22), dp(18), dp(28));

        TextView title = new TextView(this);
        title.setText("JomokGameSpace");
        title.setTypeface(Typeface.SERIF, Typeface.BOLD);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 26);
        title.setTextColor(Color.parseColor("#EBBA4E"));
        root.addView(title);

        statusBanner = new TextView(this);
        statusBanner.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        statusBanner.setTextColor(Color.parseColor("#A1A1AA"));
        statusBanner.setPadding(0, dp(4), 0, dp(14));
        root.addView(statusBanner);

        overlayWarnBtn = new TextView(this);
        overlayWarnBtn.setText("Grant Overlay Permission (Required for Floating FPS HUD)");
        overlayWarnBtn.setTextColor(Color.BLACK);
        overlayWarnBtn.setTypeface(Typeface.SANS_SERIF, Typeface.BOLD);
        overlayWarnBtn.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        overlayWarnBtn.setGravity(Gravity.CENTER);
        overlayWarnBtn.setPadding(dp(12), dp(10), dp(12), dp(10));
        overlayWarnBtn.setBackground(cardBg(Color.parseColor("#EBBA4E"), 12, 0));
        overlayWarnBtn.setOnClickListener(v -> {
            Intent i = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:" + getPackageName()));
            startActivity(i);
        });
        root.addView(overlayWarnBtn);

        LinearLayout settingsCard = new LinearLayout(this);
        settingsCard.setOrientation(LinearLayout.VERTICAL);
        settingsCard.setPadding(dp(14), dp(12), dp(14), dp(12));
        settingsCard.setBackground(cardBg(Color.parseColor("#0E0E14"), 14, Color.parseColor("#272734")));
        LinearLayout.LayoutParams scLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        scLp.topMargin = dp(10);
        settingsCard.setLayoutParams(scLp);

        addSwitch(settingsCard, "Enable GameSpace Monitor", "Auto-detect games in background",
                Prefs.isServiceEnabled(this), val -> {
                    Prefs.sp(this).edit().putBoolean(Prefs.KEY_ENABLED, val).apply();
                    notifyService();
                });
        addSwitch(settingsCard, "Real-Time FPS Counter HUD", "Show floating FPS + thermal overlay",
                Prefs.isFpsHudEnabled(this), val -> {
                    Prefs.sp(this).edit().putBoolean(Prefs.KEY_FPS_HUD, val).apply();
                    notifyService();
                });
        addSwitch(settingsCard, "Show FPS HUD on ALL Apps", "Overlay FPS even outside detected games",
                Prefs.isAllAppsHud(this), val -> {
                    Prefs.sp(this).edit().putBoolean(Prefs.KEY_ALL_APPS_HUD, val).apply();
                    notifyService();
                });
        addSwitch(settingsCard, "Auto Game Mode (Performance)", "Enable Android GameManager tuning",
                Prefs.isAutoGameMode(this), val -> {
                    Prefs.sp(this).edit().putBoolean(Prefs.KEY_AUTO_GAMEMODE, val).apply();
                    notifyService();
                });
        addSwitch(settingsCard, "Mute Pop-up Heads-Up in Game", "Hide banner notifications during play",
                Prefs.isDndHeadsUp(this), val -> {
                    Prefs.sp(this).edit().putBoolean(Prefs.KEY_DND_HEADSUP, val).apply();
                    notifyService();
                });
        addSwitch(settingsCard, "Lock Edge Back Gesture in Game", "Prevent accidental edge swipes",
                Prefs.isLockBackGesture(this), val -> {
                    Prefs.sp(this).edit().putBoolean(Prefs.KEY_LOCK_BACK, val).apply();
                    notifyService();
                });

        TextView profLbl = new TextView(this);
        profLbl.setText("Default Game Profile");
        profLbl.setTextColor(Color.parseColor("#E4E4E7"));
        profLbl.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        profLbl.setTypeface(Typeface.SANS_SERIF, Typeface.BOLD);
        profLbl.setPadding(0, dp(10), 0, dp(6));
        settingsCard.addView(profLbl);

        profileRow = new LinearLayout(this);
        profileRow.setOrientation(LinearLayout.HORIZONTAL);
        settingsCard.addView(profileRow);
        rebuildProfileChips();

        root.addView(settingsCard);

        TextView appsHdr = new TextView(this);
        appsHdr.setText("Detected Games & App Overrides");
        appsHdr.setTypeface(Typeface.SERIF, Typeface.BOLD);
        appsHdr.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        appsHdr.setTextColor(Color.parseColor("#F4F4F5"));
        appsHdr.setPadding(0, dp(18), 0, dp(8));
        root.addView(appsHdr);

        appsContainer = new LinearLayout(this);
        appsContainer.setOrientation(LinearLayout.VERTICAL);
        root.addView(appsContainer);

        scroll.addView(root);
        setContentView(scroll);
    }

    @Override
    protected void onResume() {
        super.onResume();
        updateHeaderAndService();
        loadAppsAsync();
    }

    @Override
    protected void onDestroy() {
        if (loader != null) loader.shutdownNow();
        super.onDestroy();
    }

    private void updateHeaderAndService() {
        boolean overlayOk = Settings.canDrawOverlays(this);
        overlayWarnBtn.setVisibility(overlayOk ? View.GONE : View.VISIBLE);

        int[] tel = NativeEngine.readTelemetry();
        StringBuilder sb = new StringBuilder(NativeEngine.banner());
        if (tel[1] > 0) sb.append(String.format("\nTemp %.1f°C", tel[1] / 10.0f));
        if (tel[2] > 0) sb.append(" • Avail RAM ").append(tel[2]).append(" MB");
        sb.append(overlayOk ? " • Overlay Ready" : " • Overlay Needed");
        statusBanner.setText(sb.toString());

        if (Prefs.isServiceEnabled(this)) {
            try {
                startForegroundService(new Intent(this, GameMonitorService.class));
            } catch (Throwable ignored) {
            }
        }
    }

    private void notifyService() {
        if (Prefs.isServiceEnabled(this)) {
            try {
                startForegroundService(new Intent(this, GameMonitorService.class));
            } catch (Throwable ignored) {
            }
        }
        Intent i = new Intent(Prefs.ACTION_CONFIG_CHANGED);
        i.setPackage(getPackageName());
        sendBroadcast(i);
        updateHeaderAndService();
    }

    private interface BoolCb {
        void onChange(boolean v);
    }

    private void addSwitch(LinearLayout parent, String title, String sub, boolean init, BoolCb cb) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(7), 0, dp(7));

        LinearLayout textCol = new LinearLayout(this);
        textCol.setOrientation(LinearLayout.VERTICAL);
        textCol.setLayoutParams(new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        TextView t = new TextView(this);
        t.setText(title);
        t.setTextColor(Color.parseColor("#F4F4F5"));
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        textCol.addView(t);

        TextView s = new TextView(this);
        s.setText(sub);
        s.setTextColor(Color.parseColor("#71717A"));
        s.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        textCol.addView(s);

        Switch sw = new Switch(this);
        sw.setChecked(init);
        sw.setOnCheckedChangeListener((b, c) -> cb.onChange(c));

        row.addView(textCol);
        row.addView(sw);
        parent.addView(row);
    }

    private void rebuildProfileChips() {
        profileRow.removeAllViews();
        String cur = Prefs.getGameProfile(this);
        addProfChip("Standard", Prefs.PROFILE_STANDARD, cur);
        addProfChip("Perf", Prefs.PROFILE_PERFORMANCE, cur);
        addProfChip("Extreme OC", "extreme", cur);
        addProfChip("Battery", Prefs.PROFILE_BATTERY, cur);
    }

    private void addProfChip(String label, String key, String activeKey) {
        boolean active = key.equals(activeKey);
        TextView tv = new TextView(this);
        tv.setText(label);
        tv.setGravity(Gravity.CENTER);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tv.setTypeface(Typeface.SANS_SERIF, Typeface.BOLD);
        tv.setTextColor(active ? Color.BLACK : Color.parseColor("#E4E4E7"));
        tv.setBackground(cardBg(
                active ? Color.parseColor("#EBBA4E") : Color.parseColor("#1D1D27"),
                10,
                active ? 0 : Color.parseColor("#323244")));
        tv.setPadding(dp(6), dp(8), dp(6), dp(8));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        p.setMargins(dp(3), 0, dp(3), 0);
        tv.setLayoutParams(p);
        tv.setOnClickListener(v -> {
            Prefs.sp(this).edit().putString(Prefs.KEY_GAME_PROFILE, key).apply();
            rebuildProfileChips();
            notifyService();
        });
        profileRow.addView(tv);
    }

    private void loadAppsAsync() {
        loader.execute(() -> {
            PackageManager pm = getPackageManager();
            List<ApplicationInfo> apps = pm.getInstalledApplications(0);
            Set<String> added = Prefs.getAddedGames(this);
            Set<String> excluded = Prefs.getExcludedGames(this);
            List<AppEntry> entries = new ArrayList<>();

            for (ApplicationInfo ai : apps) {
                if (Prefs.isSelfOrSystemOverlayIgnored(ai.packageName)) continue;
                boolean isAuto = Prefs.isAutoDetectedGame(ai);
                boolean hasLaunch = pm.getLaunchIntentForPackage(ai.packageName) != null;
                if (!isAuto && !hasLaunch && !added.contains(ai.packageName)) continue;
                String lbl = ai.loadLabel(pm).toString();
                String eng = Prefs.detectEngineCached(ai);
                boolean tracked = !excluded.contains(ai.packageName)
                        && (isAuto || added.contains(ai.packageName));
                entries.add(new AppEntry(lbl, ai.packageName, isAuto, eng, tracked));
            }

            Collections.sort(entries, (a, b) -> {
                if (a.tracked != b.tracked) return a.tracked ? -1 : 1;
                if (a.autoGame != b.autoGame) return a.autoGame ? -1 : 1;
                return a.label.compareToIgnoreCase(b.label);
            });

            uiHandler.post(() -> renderAppList(entries));
        });
    }

    private void renderAppList(List<AppEntry> entries) {
        appsContainer.removeAllViews();
        for (AppEntry e : entries) {
            LinearLayout row = new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(12), dp(10), dp(12), dp(10));
            row.setBackground(cardBg(Color.parseColor("#0D0D13"), 12, Color.parseColor("#1F1F29")));
            LinearLayout.LayoutParams rLp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            rLp.bottomMargin = dp(6);
            row.setLayoutParams(rLp);

            LinearLayout info = new LinearLayout(this);
            info.setOrientation(LinearLayout.VERTICAL);
            info.setLayoutParams(new LinearLayout.LayoutParams(
                    0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

            TextView nameTv = new TextView(this);
            String title = e.label;
            if (!e.engine.isEmpty()) title += " [" + e.engine + "]";
            else if (e.autoGame) title += " [GAME]";
            nameTv.setText(title);
            nameTv.setTextColor(e.tracked ? Color.parseColor("#EBBA4E") : Color.parseColor("#E4E4E7"));
            nameTv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
            nameTv.setTypeface(Typeface.SANS_SERIF, e.tracked ? Typeface.BOLD : Typeface.NORMAL);
            info.addView(nameTv);

            TextView pkgTv = new TextView(this);
            pkgTv.setText(e.pkg);
            pkgTv.setTextColor(Color.parseColor("#71717A"));
            pkgTv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
            info.addView(pkgTv);

            Switch sw = new Switch(this);
            sw.setChecked(e.tracked);
            sw.setOnCheckedChangeListener((b, c) -> {
                e.tracked = c;
                Prefs.setPackageOverride(this, e.pkg, c, e.autoGame);
                nameTv.setTextColor(c ? Color.parseColor("#EBBA4E") : Color.parseColor("#E4E4E7"));
                notifyService();
            });

            row.addView(info);
            row.addView(sw);
            appsContainer.addView(row);
        }
    }
}

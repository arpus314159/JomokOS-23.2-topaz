package org.jomokos.gamespace;

import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.provider.Settings;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.Locale;

public final class FpsHudOverlay {
    public interface Listener {
        void onProfileSelected(String profile);
        void onOptionToggled();
        void onBoostRequested();
        void onHideRequested();
    }

    private final Context ctx;
    private final WindowManager wm;
    private final Listener listener;

    private LinearLayout root;
    private TextView fpsText;
    private TextView subText;
    private LinearLayout panel;
    private TextView panelStatus;
    private WindowManager.LayoutParams lp;
    private boolean attached = false;
    private boolean expanded = false;

    private float lastFps = 0f;
    private float avgFps = 0f;
    private float lowFps = 0f;
    private String currentPkg = "";
    private String currentEngine = "";

    public FpsHudOverlay(Context ctx, Listener listener) {
        this.ctx = ctx;
        this.wm = ctx.getSystemService(WindowManager.class);
        this.listener = listener;
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, ctx.getResources().getDisplayMetrics()));
    }

    private GradientDrawable roundBg(int color, int radiusDp, int strokeColor) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radiusDp));
        if (strokeColor != 0) {
            d.setStroke(Math.max(1, dp(1)), strokeColor);
        }
        return d;
    }

    public boolean isShowing() {
        return attached;
    }

    public void show(String pkg, String engine) {
        this.currentPkg = pkg == null ? "" : pkg;
        this.currentEngine = engine == null ? "" : engine;
        if (!Settings.canDrawOverlays(ctx)) return;
        if (!attached) {
            buildViews();
            try {
                wm.addView(root, lp);
                attached = true;
            } catch (Throwable ignored) {
                root = null;
                attached = false;
                return;
            }
        }
        refreshUi();
    }

    public void hide() {
        expanded = false;
        if (attached && root != null) {
            try {
                wm.removeViewImmediate(root);
            } catch (Throwable ignored) {
            }
        }
        attached = false;
        root = null;
        panel = null;
        lastFps = 0f;
        avgFps = 0f;
        lowFps = 0f;
    }

    public void updateStats(float instFps, float avg, float low, int[] telemetry) {
        if (!attached || root == null) return;
        this.lastFps = instFps;
        this.avgFps = avg;
        this.lowFps = low;
        renderValues(telemetry);
    }

    public void refreshUi() {
        if (!attached || root == null) return;
        renderValues(NativeEngine.readTelemetry());
        rebuildPanelButtons();
    }

    private void renderValues(int[] tel) {
        if (fpsText == null || subText == null) return;
        if (lastFps > 0.5f) {
            int rounded = Math.round(lastFps);
            fpsText.setText(rounded + " FPS");
            if (rounded >= 55) {
                fpsText.setTextColor(Color.parseColor("#4ADE80"));
            } else if (rounded >= 35) {
                fpsText.setTextColor(Color.parseColor("#EBBA4E"));
            } else {
                fpsText.setTextColor(Color.parseColor("#F87171"));
            }
        } else {
            fpsText.setText("-- FPS");
            fpsText.setTextColor(Color.parseColor("#EBBA4E"));
        }

        String prof = Prefs.getGameProfile(ctx);
        String profShort = "PERF";
        if (Prefs.PROFILE_STANDARD.equals(prof)) profShort = "STD";
        else if (Prefs.PROFILE_BATTERY.equals(prof)) profShort = "ECO";
        else if ("extreme".equals(prof)) profShort = "MAX";

        StringBuilder sb = new StringBuilder(profShort);
        if (!currentEngine.isEmpty()) {
            sb.append(" • ").append(currentEngine);
        }
        if (tel != null && tel.length >= 3) {
            if (tel[1] > 0) {
                sb.append(String.format(Locale.US, " • %.1f°C", tel[1] / 10.0f));
            }
            if (tel[0] >= 0) {
                sb.append(" • CPU ").append(tel[0]).append("%");
            }
            if (tel[2] > 0) {
                sb.append(String.format(Locale.US, " • %.1fG", tel[2] / 1024.0f));
            }
        }
        subText.setText(sb.toString());

        if (panelStatus != null && expanded) {
            StringBuilder p = new StringBuilder();
            p.append(currentPkg);
            if (avgFps > 0.5f) {
                p.append(String.format(Locale.US, "\nAvg %.1f FPS  |  Low %.1f FPS", avgFps, lowFps));
            }
            if (tel != null && tel.length >= 5 && tel[3] > 0) {
                p.append("\nGPU ").append(tel[3]).append(" MHz");
                if (tel[4] >= 0) p.append(" (").append(tel[4]).append("%)");
            }
            panelStatus.setText(p.toString());
        }
    }

    private void buildViews() {
        lp = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.START;
        lp.x = Prefs.sp(ctx).getInt(Prefs.KEY_HUD_X, dp(16));
        lp.y = Prefs.sp(ctx).getInt(Prefs.KEY_HUD_Y, dp(42));

        root = new LinearLayout(ctx);
        root.setOrientation(LinearLayout.VERTICAL);

        LinearLayout pill = new LinearLayout(ctx);
        pill.setOrientation(LinearLayout.HORIZONTAL);
        pill.setGravity(Gravity.CENTER_VERTICAL);
        pill.setPadding(dp(10), dp(5), dp(10), dp(5));
        pill.setBackground(roundBg(Color.parseColor("#CC0A0A0E"), 14, Color.parseColor("#55EBBA4E")));

        LinearLayout col = new LinearLayout(ctx);
        col.setOrientation(LinearLayout.VERTICAL);

        fpsText = new TextView(ctx);
        fpsText.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        fpsText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        fpsText.setText("-- FPS");
        fpsText.setTextColor(Color.parseColor("#EBBA4E"));

        subText = new TextView(ctx);
        subText.setTypeface(Typeface.SANS_SERIF, Typeface.BOLD);
        subText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10);
        subText.setTextColor(Color.parseColor("#D4D4D8"));
        subText.setText("PERF");

        col.addView(fpsText);
        col.addView(subText);
        pill.addView(col);

        attachDragListener(pill);
        root.addView(pill);

        panel = new LinearLayout(ctx);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(10), dp(8), dp(10), dp(10));
        panel.setBackground(roundBg(Color.parseColor("#E6101016"), 14, Color.parseColor("#66EBBA4E")));
        LinearLayout.LayoutParams panelLp = new LinearLayout.LayoutParams(
                dp(230), WindowManager.LayoutParams.WRAP_CONTENT);
        panelLp.topMargin = dp(4);
        panel.setLayoutParams(panelLp);
        panel.setVisibility(View.GONE);

        TextView title = new TextView(ctx);
        title.setText("JomokGameSpace");
        title.setTypeface(Typeface.SERIF, Typeface.BOLD);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        title.setTextColor(Color.parseColor("#EBBA4E"));
        panel.addView(title);

        panelStatus = new TextView(ctx);
        panelStatus.setTextSize(TypedValue.COMPLEX_UNIT_SP, 10);
        panelStatus.setTextColor(Color.parseColor("#A1A1AA"));
        panelStatus.setPadding(0, dp(2), 0, dp(6));
        panel.addView(panelStatus);

        rebuildPanelButtons();
        root.addView(panel);
    }

    private void rebuildPanelButtons() {
        if (panel == null) return;
        while (panel.getChildCount() > 2) {
            panel.removeViewAt(2);
        }
        String prof = Prefs.getGameProfile(ctx);

        LinearLayout modeRow = new LinearLayout(ctx);
        modeRow.setOrientation(LinearLayout.HORIZONTAL);
        modeRow.addView(chipBtn("Std", Prefs.PROFILE_STANDARD.equals(prof), v -> {
            Prefs.sp(ctx).edit().putString(Prefs.KEY_GAME_PROFILE, Prefs.PROFILE_STANDARD).apply();
            listener.onProfileSelected(Prefs.PROFILE_STANDARD);
            refreshUi();
        }));
        modeRow.addView(chipBtn("Perf", Prefs.PROFILE_PERFORMANCE.equals(prof), v -> {
            Prefs.sp(ctx).edit().putString(Prefs.KEY_GAME_PROFILE, Prefs.PROFILE_PERFORMANCE).apply();
            listener.onProfileSelected(Prefs.PROFILE_PERFORMANCE);
            refreshUi();
        }));
        modeRow.addView(chipBtn("Max", "extreme".equals(prof), v -> {
            Prefs.sp(ctx).edit().putString(Prefs.KEY_GAME_PROFILE, "extreme").apply();
            listener.onProfileSelected("extreme");
            refreshUi();
        }));
        panel.addView(modeRow);

        LinearLayout togglesRow = new LinearLayout(ctx);
        togglesRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams tLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tLp.topMargin = dp(6);
        togglesRow.setLayoutParams(tLp);

        boolean dnd = Prefs.isDndHeadsUp(ctx);
        boolean lock = Prefs.isLockBackGesture(ctx);
        togglesRow.addView(chipBtn("DND " + (dnd ? "ON" : "OFF"), dnd, v -> {
            Prefs.sp(ctx).edit().putBoolean(Prefs.KEY_DND_HEADSUP, !dnd).apply();
            listener.onOptionToggled();
            refreshUi();
        }));
        togglesRow.addView(chipBtn("Edge " + (lock ? "LCK" : "OFF"), lock, v -> {
            Prefs.sp(ctx).edit().putBoolean(Prefs.KEY_LOCK_BACK, !lock).apply();
            listener.onOptionToggled();
            refreshUi();
        }));
        panel.addView(togglesRow);

        LinearLayout actRow = new LinearLayout(ctx);
        actRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams aLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        aLp.topMargin = dp(6);
        actRow.setLayoutParams(aLp);
        actRow.addView(chipBtn("Boost RAM", false, v -> listener.onBoostRequested()));
        actRow.addView(chipBtn("Settings", false, v -> {
            expanded = false;
            panel.setVisibility(View.GONE);
            Intent i = new Intent(ctx, MainActivity.class);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(i);
        }));
        actRow.addView(chipBtn("Hide", false, v -> listener.onHideRequested()));
        panel.addView(actRow);
    }

    private TextView chipBtn(String text, boolean active, View.OnClickListener click) {
        TextView tv = new TextView(ctx);
        tv.setText(text);
        tv.setGravity(Gravity.CENTER);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11);
        tv.setTypeface(Typeface.SANS_SERIF, Typeface.BOLD);
        tv.setTextColor(active ? Color.parseColor("#0B0B0F") : Color.parseColor("#F4F4F5"));
        tv.setBackground(roundBg(
                active ? Color.parseColor("#EBBA4E") : Color.parseColor("#23232F"),
                8,
                active ? 0 : Color.parseColor("#3F3F52")));
        tv.setPadding(dp(7), dp(5), dp(7), dp(5));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        p.setMargins(dp(2), 0, dp(2), 0);
        tv.setLayoutParams(p);
        tv.setOnClickListener(click);
        return tv;
    }

    private void attachDragListener(View target) {
        target.setOnTouchListener(new View.OnTouchListener() {
            private int startX, startY;
            private float touchX, touchY;
            private boolean moved;

            @Override
            public boolean onTouch(View v, MotionEvent e) {
                if (lp == null || root == null) return false;
                switch (e.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        startX = lp.x;
                        startY = lp.y;
                        touchX = e.getRawX();
                        touchY = e.getRawY();
                        moved = false;
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        int dx = Math.round(e.getRawX() - touchX);
                        int dy = Math.round(e.getRawY() - touchY);
                        if (!moved && (dx * dx + dy * dy) > dp(6) * dp(6)) {
                            moved = true;
                        }
                        if (moved) {
                            lp.x = Math.max(0, startX + dx);
                            lp.y = Math.max(0, startY + dy);
                            try {
                                wm.updateViewLayout(root, lp);
                            } catch (Throwable ignored) {
                            }
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                        if (moved) {
                            Prefs.sp(ctx).edit()
                                    .putInt(Prefs.KEY_HUD_X, lp.x)
                                    .putInt(Prefs.KEY_HUD_Y, lp.y)
                                    .apply();
                        } else {
                            expanded = !expanded;
                            if (panel != null) {
                                panel.setVisibility(expanded ? View.VISIBLE : View.GONE);
                                refreshUi();
                            }
                        }
                        return true;
                    default:
                        return false;
                }
            }
        });
    }
}

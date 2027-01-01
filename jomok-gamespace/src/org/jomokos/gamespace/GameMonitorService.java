package org.jomokos.gamespace;

import android.app.ActivityManager;
import android.app.GameManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;
import android.content.BroadcastReceiver;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.window.TaskFpsCallback;
import android.view.WindowManager;
import java.io.File;
import java.lang.reflect.Method;
import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class GameMonitorService extends Service implements FpsHudOverlay.Listener {
    private static final String CHANNEL_ID = "jomok_gamespace_monitor";
    private static final int NOTIF_ID = 1001;
    private static final long POLL_MS = 600L;

    private Handler handler;
    private Executor mainExecutor;
    private ExecutorService bgExecutor;
    private WindowManager wm;
    private ActivityManager am;
    private UsageStatsManager usm;
    private GameManager gm;
    private PackageManager pm;
    private FpsHudOverlay overlay;

    private Method regFpsMethod;
    private Method unregFpsMethod;
    private Method setGameModeMethod;
    private TaskFpsCallback activeFpsCallback;
    private int registeredTaskId = -1;
    private String activePkg = null;
    private boolean screenOn = true;
    private boolean hudHiddenForTask = false;
    private boolean polling = false;

    private String savedHeadsUp = null;
    private String savedBackLeft = null;
    private String savedBackRight = null;
    private boolean modifiedSystemToggles = false;

    private final BroadcastReceiver sysReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            if (intent == null) return;
            String act = intent.getAction();
            if (Intent.ACTION_SCREEN_OFF.equals(act)) {
                screenOn = false;
                exitActiveGame();
            } else if (Intent.ACTION_SCREEN_ON.equals(act) || Intent.ACTION_USER_PRESENT.equals(act)) {
                screenOn = true;
                scheduleNextPoll(150L);
            } else if (Prefs.ACTION_CONFIG_CHANGED.equals(act)) {
                if (!Prefs.isServiceEnabled(GameMonitorService.this)) {
                    exitActiveGame();
                    stopSelf();
                    return;
                }
                hudHiddenForTask = false;
                pollOnce();
            }
        }
    };

    private final Runnable pollTask = new Runnable() {
        @Override
        public void run() {
            polling = false;
            if (!Prefs.isServiceEnabled(GameMonitorService.this)) {
                exitActiveGame();
                return;
            }
            if (screenOn) {
                pollOnce();
                scheduleNextPoll(POLL_MS);
            }
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        handler = new Handler(Looper.getMainLooper());
        mainExecutor = r -> handler.post(r);
        bgExecutor = Executors.newSingleThreadExecutor();
        wm = getSystemService(WindowManager.class);
        am = getSystemService(ActivityManager.class);
        usm = getSystemService(UsageStatsManager.class);
        gm = getSystemService(GameManager.class);
        pm = getPackageManager();
        overlay = new FpsHudOverlay(this, this);

        PowerManager pw = getSystemService(PowerManager.class);
        if (pw != null) screenOn = pw.isInteractive();

        initHiddenMethods();

        IntentFilter f = new IntentFilter();
        f.addAction(Intent.ACTION_SCREEN_OFF);
        f.addAction(Intent.ACTION_SCREEN_ON);
        f.addAction(Intent.ACTION_USER_PRESENT);
        f.addAction(Prefs.ACTION_CONFIG_CHANGED);
        registerReceiver(sysReceiver, f, RECEIVER_NOT_EXPORTED);

        createNotificationChannel();
        startForegroundCompat();
        scheduleNextPoll(200L);
    }

    private void initHiddenMethods() {
        try {
            regFpsMethod = WindowManager.class.getMethod(
                    "registerTaskFpsCallback", int.class, Executor.class, TaskFpsCallback.class);
            unregFpsMethod = WindowManager.class.getMethod(
                    "unregisterTaskFpsCallback", TaskFpsCallback.class);
        } catch (Throwable ignored) {
        }
        try {
            setGameModeMethod = GameManager.class.getMethod("setGameMode", String.class, int.class);
        } catch (Throwable ignored) {
        }
    }

    private void createNotificationChannel() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm == null) return;
        NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID, getString(R.string.notif_channel_name), NotificationManager.IMPORTANCE_LOW);
        ch.setShowBadge(false);
        nm.createNotificationChannel(ch);
    }

    private void startForegroundCompat() {
        Intent open = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(
                this, 0, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification n = new Notification.Builder(this, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_game)
                .setContentTitle(getString(R.string.notif_title))
                .setContentText(getString(R.string.notif_text))
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
        try {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } catch (Throwable t) {
            startForeground(NOTIF_ID, n);
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (!Prefs.isServiceEnabled(this)) {
            exitActiveGame();
            stopSelf();
            return START_NOT_STICKY;
        }
        scheduleNextPoll(100L);
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        try {
            unregisterReceiver(sysReceiver);
        } catch (Throwable ignored) {
        }
        handler.removeCallbacks(pollTask);
        exitActiveGame();
        if (bgExecutor != null) bgExecutor.shutdownNow();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private void scheduleNextPoll(long delayMs) {
        if (polling || !screenOn) return;
        polling = true;
        handler.postDelayed(pollTask, delayMs);
    }

    @SuppressWarnings("deprecation")
    private void pollOnce() {
        String fgPkg = null;
        int fgTaskId = -1;
        try {
            if (am != null) {
                List<ActivityManager.RunningTaskInfo> tasks = am.getRunningTasks(1);
                if (tasks != null && !tasks.isEmpty()) {
                    ActivityManager.RunningTaskInfo ti = tasks.get(0);
                    if (ti.topActivity != null) {
                        fgPkg = ti.topActivity.getPackageName();
                    }
                    fgTaskId = ti.taskId > 0 ? ti.taskId : ti.id;
                }
            }
        } catch (Throwable ignored) {
        }
        if ((fgPkg == null || fgPkg.isEmpty()) && usm != null) {
            fgPkg = queryForegroundFromUsage();
        }
        if (fgPkg == null || Prefs.isSelfOrSystemOverlayIgnored(fgPkg)) {
            if (!"com.android.systemui".equals(fgPkg) && !"org.jomokos.gamespace".equals(fgPkg)) {
                exitActiveGame();
            }
            return;
        }

        ApplicationInfo ai;
        try {
            ai = pm.getApplicationInfo(fgPkg, 0);
        } catch (PackageManager.NameNotFoundException e) {
            exitActiveGame();
            return;
        }

        if (!Prefs.shouldActivateForApp(this, ai)) {
            exitActiveGame();
            return;
        }

        if (!fgPkg.equals(activePkg)) {
            onEnterGame(ai, fgTaskId);
        } else {
            if (fgTaskId > 0 && fgTaskId != registeredTaskId && Prefs.isFpsHudEnabled(this)) {
                registerTaskFps(fgTaskId);
            }
            if (Prefs.isFpsHudEnabled(this) && !hudHiddenForTask) {
                if (!overlay.isShowing()) {
                    overlay.show(fgPkg, Prefs.detectEngineCached(ai));
                } else {
                    overlay.refreshUi();
                }
            } else {
                overlay.hide();
            }
        }
    }

    private String queryForegroundFromUsage() {
        long now = System.currentTimeMillis();
        UsageEvents evs = usm.queryEvents(now - 6000L, now);
        if (evs == null) return null;
        UsageEvents.Event ev = new UsageEvents.Event();
        String lastPkg = null;
        long lastTs = 0L;
        while (evs.hasNextEvent()) {
            evs.getNextEvent(ev);
            if (ev.getEventType() == UsageEvents.Event.ACTIVITY_RESUMED && ev.getTimeStamp() >= lastTs) {
                lastTs = ev.getTimeStamp();
                lastPkg = ev.getPackageName();
            }
        }
        return lastPkg;
    }

    private void onEnterGame(ApplicationInfo ai, int taskId) {
        unregisterTaskFps();
        NativeEngine.resetFps();
        activePkg = ai.packageName;
        hudHiddenForTask = false;

        if (Prefs.isAutoGameMode(this)) {
            applyGameProfile(activePkg, Prefs.getGameProfile(this));
            applySystemGameToggles();
        }
        if (Prefs.isFpsHudEnabled(this)) {
            overlay.show(activePkg, Prefs.detectEngineCached(ai));
            if (taskId > 0) registerTaskFps(taskId);
        } else {
            overlay.hide();
        }
    }

    private void exitActiveGame() {
        unregisterTaskFps();
        overlay.hide();
        if (activePkg != null) {
            restoreSystemGameToggles();
            maybeRunRootCmd("/system/bin/jomok-oc stock");
            activePkg = null;
        }
        hudHiddenForTask = false;
    }

    private void registerTaskFps(int taskId) {
        unregisterTaskFps();
        if (wm == null || regFpsMethod == null || taskId <= 0) return;
        final String boundPkg = activePkg;
        TaskFpsCallback cb = new TaskFpsCallback() {
            @Override
            public void onFpsReported(float fps) {
                if (boundPkg != null && boundPkg.equals(activePkg)) {
                    float[] stats = NativeEngine.pushFpsSample(fps);
                    int[] tel = NativeEngine.readTelemetry();
                    overlay.updateStats(stats[0], stats[1], stats[2], tel);
                }
            }
        };
        try {
            regFpsMethod.invoke(wm, taskId, mainExecutor, cb);
            activeFpsCallback = cb;
            registeredTaskId = taskId;
        } catch (Throwable ignored) {
        }
    }

    private void unregisterTaskFps() {
        if (wm != null && unregFpsMethod != null && activeFpsCallback != null) {
            try {
                unregFpsMethod.invoke(wm, activeFpsCallback);
            } catch (Throwable ignored) {
            }
        }
        activeFpsCallback = null;
        registeredTaskId = -1;
    }

    private void applyGameProfile(String pkg, String profile) {
        if (pkg == null) return;
        int mode = GameManager.GAME_MODE_PERFORMANCE;
        String ocCmd = null;
        if (Prefs.PROFILE_STANDARD.equals(profile)) {
            mode = GameManager.GAME_MODE_STANDARD;
            ocCmd = "/system/bin/jomok-oc stock";
        } else if (Prefs.PROFILE_BATTERY.equals(profile)) {
            mode = GameManager.GAME_MODE_BATTERY;
            ocCmd = "/system/bin/jomok-oc stock";
        } else if ("extreme".equals(profile)) {
            mode = GameManager.GAME_MODE_PERFORMANCE;
            ocCmd = "/system/bin/jomok-oc extreme";
        } else {
            ocCmd = "/system/bin/jomok-oc oc";
        }

        if (gm != null && setGameModeMethod != null) {
            try {
                setGameModeMethod.invoke(gm, pkg, mode);
            } catch (Throwable ignored) {
            }
        }
        if (ocCmd != null) {
            maybeRunRootCmd(ocCmd);
        }
    }

    private void applySystemGameToggles() {
        ContentResolver cr = getContentResolver();
        try {
            if (!modifiedSystemToggles) {
                savedHeadsUp = Settings.Global.getString(cr, "heads_up_notifications_enabled");
                savedBackLeft = Settings.Secure.getString(cr, "back_gesture_inset_scale_left");
                savedBackRight = Settings.Secure.getString(cr, "back_gesture_inset_scale_right");
                modifiedSystemToggles = true;
            }
            if (Prefs.isDndHeadsUp(this)) {
                Settings.Global.putInt(cr, "heads_up_notifications_enabled", 0);
            } else if (savedHeadsUp != null) {
                Settings.Global.putString(cr, "heads_up_notifications_enabled", savedHeadsUp);
            }
            if (Prefs.isLockBackGesture(this)) {
                Settings.Secure.putString(cr, "back_gesture_inset_scale_left", "0");
                Settings.Secure.putString(cr, "back_gesture_inset_scale_right", "0");
            } else {
                if (savedBackLeft != null) Settings.Secure.putString(cr, "back_gesture_inset_scale_left", savedBackLeft);
                if (savedBackRight != null) Settings.Secure.putString(cr, "back_gesture_inset_scale_right", savedBackRight);
            }
        } catch (Throwable ignored) {
        }
    }

    private void restoreSystemGameToggles() {
        if (!modifiedSystemToggles) return;
        ContentResolver cr = getContentResolver();
        try {
            Settings.Global.putString(cr, "heads_up_notifications_enabled",
                    savedHeadsUp != null ? savedHeadsUp : "1");
            Settings.Secure.putString(cr, "back_gesture_inset_scale_left",
                    savedBackLeft != null ? savedBackLeft : "1.0");
            Settings.Secure.putString(cr, "back_gesture_inset_scale_right",
                    savedBackRight != null ? savedBackRight : "1.0");
        } catch (Throwable ignored) {
        }
        modifiedSystemToggles = false;
    }

    private void maybeRunRootCmd(String cmd) {
        bgExecutor.execute(() -> {
            String su = findSu();
            if (su == null) return;
            try {
                Process p = new ProcessBuilder(su, "-c", cmd).start();
                p.waitFor();
            } catch (Throwable ignored) {
            }
        });
    }

    private static String findSu() {
        String[] cands = new String[] {
            "/system/bin/su", "/system/xbin/su", "/debug_ramdisk/su", "/sbin/su"
        };
        for (String c : cands) {
            File f = new File(c);
            if (f.exists() && f.canExecute()) return c;
        }
        return null;
    }

    @Override
    public void onProfileSelected(String profile) {
        if (activePkg != null) {
            applyGameProfile(activePkg, profile);
        }
    }

    @Override
    public void onOptionToggled() {
        if (activePkg != null && Prefs.isAutoGameMode(this)) {
            applySystemGameToggles();
        }
    }

    @Override
    public void onBoostRequested() {
        System.gc();
        maybeRunRootCmd("sync && echo 3 > /proc/sys/vm/drop_caches");
    }

    @Override
    public void onHideRequested() {
        hudHiddenForTask = true;
        overlay.hide();
    }
}

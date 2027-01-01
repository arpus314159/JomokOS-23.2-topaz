package org.jomokos.gamespace;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

public final class Prefs {
    public static final String PREF_NAME = "jomok_gamespace";
    public static final String KEY_ENABLED = "service_enabled";
    public static final String KEY_FPS_HUD = "fps_hud_enabled";
    public static final String KEY_ALL_APPS_HUD = "hud_all_apps";
    public static final String KEY_AUTO_GAMEMODE = "auto_gamemode";
    public static final String KEY_GAME_PROFILE = "game_profile"; // performance | standard | battery
    public static final String KEY_DND_HEADSUP = "dnd_headsup";
    public static final String KEY_LOCK_BACK = "lock_back_gesture";
    public static final String KEY_ADDED_GAMES = "added_games";
    public static final String KEY_EXCLUDED_GAMES = "excluded_games";
    public static final String KEY_HUD_X = "hud_x";
    public static final String KEY_HUD_Y = "hud_y";
    public static final String ACTION_CONFIG_CHANGED = "org.jomokos.gamespace.CONFIG_CHANGED";

    public static final String PROFILE_PERFORMANCE = "performance";
    public static final String PROFILE_STANDARD = "standard";
    public static final String PROFILE_BATTERY = "battery";

    private static final String[] GAME_KEYWORDS = new String[] {
        "com.mobile.legends",
        "com.tencent.ig",
        "com.pubg.",
        "com.dts.freefire",
        "com.activision.callofduty",
        "com.garena.",
        "com.mihoyo.",
        "com.hoyoverse.",
        "com.kurogame.",
        "com.roblox.",
        "com.mojang.",
        "com.supercell.",
        "com.ea.",
        "com.gameloft.",
        "com.epicgames.",
        "com.riotgames.",
        "com.valvesoftware.",
        "com.kiloo.",
        "com.innersloth.",
        "com.firsttouchgames.",
        "org.ppsspp.",
        "org.dolphinemu.",
        "xyz.aethersx2.",
        "com.github.stenzek.duckstation",
        "org.citra.",
        "org.yuzu.",
        "dev.miiku.",
        "com.retroarch",
        "com.futuremark.",
        "com.primatelabs.geekbench",
        "com.antutu.",
        "com.heaven.",
        "com.kombustor"
    };

    private static final Map<String, String> ENGINE_CACHE = new HashMap<>();

    private Prefs() {}

    public static SharedPreferences sp(Context ctx) {
        return ctx.createDeviceProtectedStorageContext()
                .getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE);
    }

    public static boolean isServiceEnabled(Context ctx) {
        return sp(ctx).getBoolean(KEY_ENABLED, true);
    }

    public static boolean isFpsHudEnabled(Context ctx) {
        return sp(ctx).getBoolean(KEY_FPS_HUD, true);
    }

    public static boolean isAllAppsHud(Context ctx) {
        return sp(ctx).getBoolean(KEY_ALL_APPS_HUD, false);
    }

    public static boolean isAutoGameMode(Context ctx) {
        return sp(ctx).getBoolean(KEY_AUTO_GAMEMODE, true);
    }

    public static String getGameProfile(Context ctx) {
        return sp(ctx).getString(KEY_GAME_PROFILE, PROFILE_PERFORMANCE);
    }

    public static boolean isDndHeadsUp(Context ctx) {
        return sp(ctx).getBoolean(KEY_DND_HEADSUP, true);
    }

    public static boolean isLockBackGesture(Context ctx) {
        return sp(ctx).getBoolean(KEY_LOCK_BACK, false);
    }

    public static Set<String> getAddedGames(Context ctx) {
        return new HashSet<>(sp(ctx).getStringSet(KEY_ADDED_GAMES, Collections.emptySet()));
    }

    public static Set<String> getExcludedGames(Context ctx) {
        return new HashSet<>(sp(ctx).getStringSet(KEY_EXCLUDED_GAMES, Collections.emptySet()));
    }

    public static void setPackageOverride(Context ctx, String pkg, boolean tracked, boolean autoDetected) {
        SharedPreferences p = sp(ctx);
        Set<String> added = new HashSet<>(p.getStringSet(KEY_ADDED_GAMES, Collections.emptySet()));
        Set<String> excluded = new HashSet<>(p.getStringSet(KEY_EXCLUDED_GAMES, Collections.emptySet()));
        if (tracked) {
            excluded.remove(pkg);
            if (!autoDetected) added.add(pkg); else added.remove(pkg);
        } else {
            added.remove(pkg);
            if (autoDetected) excluded.add(pkg); else excluded.remove(pkg);
        }
        p.edit()
                .putStringSet(KEY_ADDED_GAMES, added)
                .putStringSet(KEY_EXCLUDED_GAMES, excluded)
                .apply();
    }

    public static boolean isSelfOrSystemOverlayIgnored(String pkg) {
        if (pkg == null || pkg.isEmpty()) return true;
        return "org.jomokos.gamespace".equals(pkg)
                || "com.android.systemui".equals(pkg)
                || "com.android.settings".equals(pkg)
                || "com.android.launcher3".equals(pkg)
                || "android".equals(pkg)
                || pkg.startsWith("com.android.inputmethod.");
    }

    public static String detectEngineCached(ApplicationInfo ai) {
        if (ai == null) return "";
        synchronized (ENGINE_CACHE) {
            String cached = ENGINE_CACHE.get(ai.packageName);
            if (cached != null) return cached;
        }
        String eng = NativeEngine.detectGameEngine(ai.nativeLibraryDir);
        if (eng == null) eng = "";
        synchronized (ENGINE_CACHE) {
            ENGINE_CACHE.put(ai.packageName, eng);
        }
        return eng;
    }

    @SuppressWarnings("deprecation")
    public static boolean isAutoDetectedGame(ApplicationInfo ai) {
        if (ai == null || isSelfOrSystemOverlayIgnored(ai.packageName)) return false;
        if (ai.category == ApplicationInfo.CATEGORY_GAME) return true;
        if ((ai.flags & ApplicationInfo.FLAG_IS_GAME) != 0) return true;
        if ((ai.flags & (ApplicationInfo.FLAG_SYSTEM | ApplicationInfo.FLAG_UPDATED_SYSTEM_APP)) == 0) {
            String low = ai.packageName.toLowerCase(Locale.ROOT);
            for (String kw : GAME_KEYWORDS) {
                if (low.startsWith(kw) || low.contains(kw)) {
                    return true;
                }
            }
            if (!detectEngineCached(ai).isEmpty()) {
                return true;
            }
        }
        return false;
    }

    public static boolean shouldActivateForApp(Context ctx, ApplicationInfo ai) {
        if (ai == null || isSelfOrSystemOverlayIgnored(ai.packageName)) return false;
        String pkg = ai.packageName;
        if (getExcludedGames(ctx).contains(pkg)) return false;
        if (getAddedGames(ctx).contains(pkg)) return true;
        if (isAutoDetectedGame(ai)) return true;
        return isAllAppsHud(ctx);
    }
}

package org.jomokos.gamespace;

public final class NativeEngine {
    private static final boolean LOADED;

    static {
        boolean ok = false;
        try {
            System.loadLibrary("jomok_gamespace");
            ok = true;
        } catch (Throwable ignored) {
        }
        LOADED = ok;
    }

    private NativeEngine() {}

    public static boolean isLoaded() {
        return LOADED;
    }

    public static String banner() {
        if (!LOADED) return "JomokGameSpace Java Fallback";
        try {
            return nativeBanner();
        } catch (Throwable t) {
            return "JomokGameSpace";
        }
    }

    public static void resetFps() {
        if (!LOADED) return;
        try {
            nativeResetFps();
        } catch (Throwable ignored) {
        }
    }

    public static float[] pushFpsSample(float fps) {
        if (!LOADED) return new float[] { fps, fps, fps };
        try {
            return nativePushFpsSample(fps);
        } catch (Throwable t) {
            return new float[] { fps, fps, fps };
        }
    }

    public static int[] readTelemetry() {
        if (!LOADED) return new int[] { -1, -1, -1, -1, -1 };
        try {
            return nativeReadTelemetry();
        } catch (Throwable t) {
            return new int[] { -1, -1, -1, -1, -1 };
        }
    }

    public static String detectGameEngine(String nativeLibDir) {
        if (!LOADED || nativeLibDir == null) return "";
        try {
            return nativeDetectGameEngine(nativeLibDir);
        } catch (Throwable t) {
            return "";
        }
    }

    private static native String nativeBanner();
    private static native void nativeResetFps();
    private static native float[] nativePushFpsSample(float fps);
    private static native int[] nativeReadTelemetry();
    private static native String nativeDetectGameEngine(String nativeLibDir);
}

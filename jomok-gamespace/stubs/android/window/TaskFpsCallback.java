package android.window;

public abstract class TaskFpsCallback {
    public TaskFpsCallback() {}

    public abstract void onFpsReported(float fps);
}

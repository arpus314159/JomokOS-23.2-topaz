package org.jomokos.gamespace;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        if (Prefs.isServiceEnabled(context)) {
            Intent svc = new Intent(context, GameMonitorService.class);
            try {
                context.startForegroundService(svc);
            } catch (Throwable ignored) {
            }
        }
    }
}

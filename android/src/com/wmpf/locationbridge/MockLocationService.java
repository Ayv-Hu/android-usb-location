package com.wmpf.locationbridge;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.location.Criteria;
import android.location.Location;
import android.location.LocationManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

public final class MockLocationService extends Service {
    private static final String CHANNEL_ID = "usb_mock_location";
    private static final int NOTIFICATION_ID = 26316;
    private static final String[] PROVIDERS = {
        LocationManager.GPS_PROVIDER,
        LocationManager.NETWORK_PROVIDER
    };

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final List<String> activeProviders = new ArrayList<>();
    private LocationManager locationManager;
    private double longitude;
    private double latitude;
    private float accuracy = 8.0f;
    private boolean configured = false;

    private final Runnable publishRunnable = new Runnable() {
        @Override
        public void run() {
            if (!configured) {
                return;
            }
            publishLocation();
            handler.postDelayed(this, 1000);
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        locationManager = (LocationManager) getSystemService(Context.LOCATION_SERVICE);
        createNotificationChannel();
        startForeground(NOTIFICATION_ID, buildNotification("等待 USB 坐标"));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) {
            return START_NOT_STICKY;
        }
        String command = intent.getStringExtra("command");
        if ("stop".equals(command)) {
            stopSelf();
            return START_NOT_STICKY;
        }

        try {
            longitude = Double.parseDouble(intent.getStringExtra("longitude"));
            latitude = Double.parseDouble(intent.getStringExtra("latitude"));
            String accuracyText = intent.getStringExtra("accuracy");
            accuracy = accuracyText == null ? 8.0f : Float.parseFloat(accuracyText);
        } catch (Exception error) {
            return START_NOT_STICKY;
        }
        if (longitude < -180.0 || longitude > 180.0 || latitude < -90.0 || latitude > 90.0) {
            return START_NOT_STICKY;
        }

        configured = true;
        handler.removeCallbacks(publishRunnable);
        publishLocation();
        handler.postDelayed(publishRunnable, 1000);
        NotificationManager manager =
            (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        manager.notify(
            NOTIFICATION_ID,
            buildNotification(String.format(
                Locale.US,
                "%.7f, %.7f · %.0f 米",
                longitude,
                latitude,
                accuracy
            ))
        );
        return START_NOT_STICKY;
    }

    private void publishLocation() {
        for (String provider : PROVIDERS) {
            try {
                ensureProvider(provider);
                Location location = new Location(provider);
                location.setLongitude(longitude);
                location.setLatitude(latitude);
                location.setAccuracy(accuracy);
                location.setAltitude(0.0);
                location.setSpeed(0.0f);
                location.setBearing(0.0f);
                location.setTime(System.currentTimeMillis());
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.JELLY_BEAN_MR1) {
                    location.setElapsedRealtimeNanos(SystemClock.elapsedRealtimeNanos());
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    location.setVerticalAccuracyMeters(Math.max(accuracy, 10.0f));
                    location.setSpeedAccuracyMetersPerSecond(0.2f);
                    location.setBearingAccuracyDegrees(1.0f);
                }
                locationManager.setTestProviderEnabled(provider, true);
                locationManager.setTestProviderLocation(provider, location);
            } catch (SecurityException error) {
                configured = false;
                NotificationManager manager =
                    (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
                manager.notify(
                    NOTIFICATION_ID,
                    buildNotification("手机尚未授予模拟位置权限，请重新运行准备步骤")
                );
                return;
            } catch (Exception ignored) {
                // Some vendor ROMs expose only one provider. Continue with the other.
            }
        }
    }

    private void ensureProvider(String provider) {
        if (activeProviders.contains(provider)) {
            return;
        }
        try {
            locationManager.addTestProvider(
                provider,
                false,
                false,
                false,
                false,
                true,
                true,
                true,
                Criteria.POWER_LOW,
                Criteria.ACCURACY_FINE
            );
        } catch (IllegalArgumentException ignored) {
            // A previous process may already have registered this test provider.
        }
        if (!activeProviders.contains(provider)) {
            activeProviders.add(provider);
        }
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }
        NotificationChannel channel = new NotificationChannel(
            CHANNEL_ID,
            "USB 自定义定位",
            NotificationManager.IMPORTANCE_LOW
        );
        channel.setDescription("通过 USB 接收电脑发送的模拟位置");
        NotificationManager manager =
            (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        manager.createNotificationChannel(channel);
    }

    private Notification buildNotification(String text) {
        Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
            ? new Notification.Builder(this, CHANNEL_ID)
            : new Notification.Builder(this);
        return builder
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("USB 自定义定位正在运行")
            .setContentText(text)
            .setOngoing(true)
            .build();
    }

    @Override
    public void onDestroy() {
        handler.removeCallbacks(publishRunnable);
        for (String provider : activeProviders) {
            try {
                locationManager.setTestProviderEnabled(provider, false);
                locationManager.removeTestProvider(provider);
            } catch (Exception ignored) {
            }
        }
        activeProviders.clear();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}

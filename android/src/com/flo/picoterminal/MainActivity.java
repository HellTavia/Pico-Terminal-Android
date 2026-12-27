package com.flo.picoterminal;

import android.app.Activity;
import android.content.Intent;
import android.content.IntentFilter;
import android.graphics.Color;
import android.os.BatteryManager;
import android.os.Bundle;
import android.util.Log;
import android.view.KeyEvent;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.net.Uri;
import android.webkit.ConsoleMessage;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.util.Map;

public class MainActivity extends Activity {
    static final String TAG = "PicoTerminal";

    private WebView web;
    private volatile LocalServer server;
    private PhoneNfc nfc;
    private ValueCallback<Uri[]> fileCallback;
    private static final int REQ_FILE = 42;
    private Vfs vfs;
    private File dataDir;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        Window w = getWindow();
        w.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        w.setStatusBarColor(Color.BLACK);
        w.setNavigationBarColor(Color.BLACK);
        w.getDecorView().setBackgroundColor(Color.BLACK);

        dataDir = new File(getFilesDir(), "device");
        dataDir.mkdirs();
        try {
            vfs = new Vfs(getAssets(), dataDir);
        } catch (IOException e) {
            Log.e(TAG, "vfs", e);
        }

        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setTextZoom(100);
        web.setVerticalScrollBarEnabled(false);
        web.setHorizontalScrollBarEnabled(false);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(ConsoleMessage m) {
                Log.d(TAG, m.message());
                return true;
            }

            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("*/*");
                try {
                    startActivityForResult(Intent.createChooser(i, "Image de carte DiM (.bin)"), REQ_FILE);
                } catch (Exception e) {
                    fileCallback = null;
                    return false;
                }
                return true;
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !"127.0.0.1".equals(request.getUrl().getHost());
            }
        });
        setContentView(web);
        final HostApi api = new HostApi(vfs, dataDir, new HostApi.Assets() {
            @Override
            public InputStream open(String name) throws IOException {
                return getAssets().open(name);
            }
        }, new HostApi.Battery() {
            @Override
            public int[] read() {
                return readBattery();
            }
        });
        nfc = new PhoneNfc(this);
        api.setNfc(nfc);
        // sockets are opened off the UI thread
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    server = new LocalServer(api);
                    server.start();
                    final String url = server.baseUrl() + "index.html";
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            if (web != null) web.loadUrl(url);
                        }
                    });
                } catch (IOException e) {
                    Log.e(TAG, "server", e);
                }
            }
        }, "pico-start").start();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
        if (nfc != null) nfc.onResume();
    }

    @Override
    protected void onPause() {
        if (nfc != null) nfc.onPause();
        if (web != null) web.onPause();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.destroy();
            web = null;
        }
        if (server != null) server.shutdown();
        super.onDestroy();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_FILE) {
            if (fileCallback != null) {
                Uri[] r = null;
                if (resultCode == RESULT_OK && data != null && data.getData() != null) r = new Uri[]{data.getData()};
                fileCallback.onReceiveValue(r);
                fileCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    // hardware keyboard / gamepad support
    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        int mask = 0;
        switch (e.getKeyCode()) {
            case KeyEvent.KEYCODE_DPAD_UP: mask = 1; break;
            case KeyEvent.KEYCODE_DPAD_DOWN: mask = 2; break;
            case KeyEvent.KEYCODE_DPAD_LEFT: mask = 4; break;
            case KeyEvent.KEYCODE_DPAD_RIGHT: mask = 8; break;
            case KeyEvent.KEYCODE_BUTTON_A:
            case KeyEvent.KEYCODE_DPAD_CENTER:
            case KeyEvent.KEYCODE_ENTER: mask = 16; break;
            case KeyEvent.KEYCODE_BUTTON_B:
            case KeyEvent.KEYCODE_ESCAPE: mask = 32; break;
            default: break;
        }
        if (mask != 0 && web != null) {
            if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) {
                web.evaluateJavascript("window.hwPress&&window.hwPress(" + mask + ",true)", null);
            } else if (e.getAction() == KeyEvent.ACTION_UP) {
                web.evaluateJavascript("window.hwPress&&window.hwPress(" + mask + ",false)", null);
            }
            return true;
        }
        return super.dispatchKeyEvent(e);
    }

    private int[] readBattery() {
        Intent b = getApplicationContext().registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        int pct = 100, chg = 1;
        if (b != null) {
            int level = b.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
            int scale = b.getIntExtra(BatteryManager.EXTRA_SCALE, -1);
            if (level >= 0 && scale > 0) pct = Math.round(100f * level / scale);
            int plugged = b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0);
            chg = plugged != 0 ? 1 : 0;
        }
        return new int[]{pct, chg};
    }
}

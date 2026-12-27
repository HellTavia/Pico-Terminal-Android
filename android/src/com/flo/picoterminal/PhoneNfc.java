package com.flo.picoterminal;

import android.app.Activity;
import android.nfc.NfcAdapter;
import android.nfc.Tag;
import android.nfc.TagLostException;
import android.nfc.tech.NfcA;
import android.os.Bundle;
import android.widget.Toast;

import java.io.IOException;

/**
 * The phone's NFC reader, used as the RF front-end of the emulated PN532:
 * ISO14443-A targets (NTAG / Vital Bracelet) are found in reader mode and
 * raw frames are exchanged with NfcA.transceive().
 */
final class PhoneNfc implements NfcAdapter.ReaderCallback, HostApi.Nfc {
    private final Activity act;
    private final NfcAdapter adapter;
    private volatile boolean wanted = false;
    private volatile boolean resumed = false;
    private volatile boolean readerOn = false;
    private volatile NfcA tag;
    private volatile byte[] uid;
    private volatile boolean warned = false;

    PhoneNfc(Activity act) {
        this.act = act;
        NfcAdapter a = null;
        try {
            a = NfcAdapter.getDefaultAdapter(act);
        } catch (Exception ignored) {
        }
        adapter = a;
    }

    @Override
    public boolean available() {
        return adapter != null;
    }

    @Override
    public void start() {
        wanted = true;
        act.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                apply();
                if (adapter != null && !adapter.isEnabled() && !warned) {
                    warned = true;
                    Toast.makeText(act, "NFC désactivé dans les réglages du téléphone", Toast.LENGTH_LONG).show();
                }
            }
        });
    }

    @Override
    public void stop() {
        wanted = false;
        closeTag();
        act.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                apply();
            }
        });
    }

    void onResume() {
        resumed = true;
        apply();
    }

    void onPause() {
        resumed = false;
        apply();
    }

    private void apply() {
        if (adapter == null) return;
        try {
            if (wanted && resumed) {
                if (!readerOn) {
                    Bundle extras = new Bundle();
                    extras.putInt(NfcAdapter.EXTRA_READER_PRESENCE_CHECK_DELAY, 500);
                    adapter.enableReaderMode(act, this,
                            NfcAdapter.FLAG_READER_NFC_A | NfcAdapter.FLAG_READER_SKIP_NDEF_CHECK
                                    | NfcAdapter.FLAG_READER_NO_PLATFORM_SOUNDS, extras);
                    readerOn = true;
                }
            } else if (readerOn) {
                adapter.disableReaderMode(act);
                readerOn = false;
            }
        } catch (Exception ignored) {
        }
    }

    private void closeTag() {
        NfcA t = tag;
        tag = null;
        if (t != null) {
            try {
                t.close();
            } catch (IOException ignored) {
            }
        }
    }

    @Override
    public void onTagDiscovered(Tag t) {
        NfcA a = NfcA.get(t);
        if (a == null) return;
        try {
            a.connect();
            a.setTimeout(1000);
        } catch (IOException e) {
            return;
        }
        closeTag();
        uid = t.getId();
        tag = a;
    }

    private static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder();
        if (b != null) for (byte x : b) sb.append(String.format("%02x", x & 0xff));
        return sb.toString();
    }

    /** "uidhex atqahex sak" or null. fresh=true re-selects the target (like InListPassiveTarget). */
    @Override
    public synchronized String poll(boolean fresh) {
        NfcA a = tag;
        if (a == null) return null;
        try {
            if (fresh) {
                a.close();
                a.connect();
                a.setTimeout(1000);
            } else if (!a.isConnected()) {
                a.connect();
            }
        } catch (Exception e) {
            closeTag();
            return null;
        }
        return hex(uid) + " " + hex(a.getAtqa()) + " " + (a.getSak() & 0xff);
    }

    @Override
    public synchronized byte[] transceive(byte[] data, int timeoutMs) throws IOException {
        NfcA a = tag;
        if (a == null) throw new IOException("no target");
        try {
            if (timeoutMs > 0) a.setTimeout(timeoutMs);
            return a.transceive(data);
        } catch (TagLostException e) {
            closeTag();
            throw e;
        }
    }
}

package com.flo.picoterminal;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** HTTP API used by the web runtime: static files, emulated filesystem, host state. */
final class HostApi implements LocalServer.Handler {
    // ------------------------------------------------------------------
    // request handling (LocalServer)
    // ------------------------------------------------------------------

    private static String mimeOf(String p) {
        String l = p.toLowerCase();
        if (l.endsWith(".html")) return "text/html; charset=utf-8";
        if (l.endsWith(".js")) return "text/javascript; charset=utf-8";
        if (l.endsWith(".py")) return "text/x-python; charset=utf-8";
        if (l.endsWith(".css")) return "text/css; charset=utf-8";
        if (l.endsWith(".json")) return "application/json";
        if (l.endsWith(".png")) return "image/png";
        if (l.endsWith(".bmp")) return "image/bmp";
        if (l.endsWith(".mp3")) return "audio/mpeg";
        if (l.endsWith(".wav")) return "audio/wav";
        return "application/octet-stream";
    }

    private static byte[] readAll(InputStream in) throws IOException {
        java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();
        byte[] buf = new byte[65536];
        int n;
        while ((n = in.read(buf)) > 0) b.write(buf, 0, n);
        in.close();
        return b.toByteArray();
    }

    static byte[] b64(String s) {
        if (s == null || s.isEmpty()) return new byte[0];
        int n = s.length();
        byte[] out = new byte[n * 3 / 4 + 3];
        int o = 0, acc = 0, bits = 0;
        for (int i = 0; i < n; i++) {
            char c = s.charAt(i);
            int v;
            if (c >= 'A' && c <= 'Z') v = c - 'A';
            else if (c >= 'a' && c <= 'z') v = c - 'a' + 26;
            else if (c >= '0' && c <= '9') v = c - '0' + 52;
            else if (c == '-' || c == '+') v = 62;
            else if (c == '_' || c == '/') v = 63;
            else continue;
            acc = (acc << 6) | v;
            bits += 6;
            if (bits >= 8) {
                bits -= 8;
                out[o++] = (byte) ((acc >> bits) & 0xff);
            }
        }
        byte[] r = new byte[o];
        System.arraycopy(out, 0, r, 0, o);
        return r;
    }

    private static String nz(String s, String d) {
        return s == null ? d : s;
    }

    private static LocalServer.Response text(int code, String s) {
        return LocalServer.Response.text(code, s);
    }

    private static LocalServer.Response bytes(int code, String mime, byte[] b) {
        return LocalServer.Response.bytes(code, mime, b);
    }

    private final Map<String, byte[]> assetCache = new HashMap<>();

    private LocalServer.Response asset(String name) {
        try {
            byte[] d;
            synchronized (assetCache) {
                d = assetCache.get(name);
            }
            if (d == null) {
                d = readAll(assets.open(name));
                synchronized (assetCache) {
                    assetCache.put(name, d);
                }
            }
            return bytes(200, mimeOf(name), d);
        } catch (IOException e) {
            return text(404, "");
        }
    }

    public LocalServer.Response handle(String path, Map<String, String> q, Map<String, String> h) throws Exception {
        if (path.equals("/") || path.equals("/index.html")) return asset("web/index.html");
        if (path.equals("/main.js") || path.equals("/worker.js") || path.equals("/hw.js")
                || path.startsWith("/brython/") || path.startsWith("/py/")) {
            return asset("web" + path);
        }
        if (path.startsWith("/c/")) {
            String p = path.substring(2);
            long[] st = vfs.stat(p);
            if (st == null || st[0] == 1) return text(404, "");
            return bytes(200, "text/x-python; charset=utf-8", vfs.read(p, 0, (int) st[1]));
        }
        if (path.startsWith("/vfs/")) return vfsOp(path.substring(5), q);
        if (path.startsWith("/api/")) return api(path.substring(5), q);
        return text(404, "");
    }

    private LocalServer.Response vfsOp(String op, Map<String, String> q) throws IOException {
        String p = nz(q.get("p"), "/");
        switch (op) {
            case "stat": {
                long[] st = vfs.stat(p);
                if (st == null) return text(404, "");
                return text(200, (st[0] == 1 ? "d 0 " : "f " + st[1] + " ") + "946684800");
            }
            case "list": {
                List<String> l = vfs.list(p);
                if (l == null) return text(404, "");
                StringBuilder sb = new StringBuilder();
                for (int i = 0; i < l.size(); i++) {
                    if (i > 0) sb.append('\n');
                    sb.append(l.get(i));
                }
                return text(200, sb.toString());
            }
            case "read": {
                long off = Long.parseLong(nz(q.get("o"), "0"));
                int n = Integer.parseInt(nz(q.get("n"), "0"));
                byte[] d = vfs.read(p, off, n);
                if (d == null) return text(404, "");
                return bytes(200, "application/octet-stream", d);
            }
            case "raw": {
                long[] st = vfs.stat(p);
                if (st == null || st[0] == 1) return text(404, "");
                InputStream in = vfs.openStream(p);
                if (in == null) return text(404, "");
                LocalServer.Response r = new LocalServer.Response();
                r.mime = mimeOf(p);
                r.stream = in;
                r.length = st[1];
                return r;
            }
            case "write": {
                long off = Long.parseLong(nz(q.get("o"), "0"));
                boolean t = "1".equals(q.get("t"));
                return text(vfs.write(p, off, b64(q.get("d")), t), "");
            }
            case "remove": return text(vfs.remove(p), "");
            case "mkdir": return text(vfs.mkdir(p), "");
            case "rmdir": return text(vfs.rmdir(p), "");
            case "rename": return text(vfs.rename(p, nz(q.get("q"), "")), "");
            case "mount":
                if ("/sd".equals(p)) vfs.sdMounted = true;
                return text(200, "");
            default:
                return text(404, "");
        }
    }

    interface Battery {
        int[] read();
    }

    interface Nfc {
        boolean available();

        void start();

        void stop();

        String poll(boolean fresh);

        byte[] transceive(byte[] data, int timeoutMs) throws IOException;
    }

    interface Assets {
        InputStream open(String name) throws IOException;
    }

    private final Vfs vfs;
    private final File dataDir;
    private final Assets assets;
    private final Battery batterySrc;
    private volatile int sButtons = 0, sAudio = 0, sPaused = 0;
    private long lastEpoch = 0, lastSeq = 0;

    private Nfc nfc;

    void setNfc(Nfc n) {
        nfc = n;
    }

    HostApi(Vfs vfs, File dataDir, Assets assets, Battery battery) {
        this.vfs = vfs;
        this.dataDir = dataDir;
        this.assets = assets;
        this.batterySrc = battery;
    }

    private int[] battery() {
        try {
            return batterySrc.read();
        } catch (Exception e) {
            return new int[]{100, 1};
        }
    }

    private volatile int[] lastBattery = {100, 1};

    private LocalServer.Response api(String op, Map<String, String> q) throws IOException {
        switch (op) {
            case "state": {
                int[] bat = lastBattery;
                return bytes(200, "application/json", ("{\"b\":" + sButtons + ",\"a\":" + sAudio
                        + ",\"bat\":" + bat[0] + ",\"chg\":" + bat[1] + ",\"p\":" + sPaused + "}").getBytes("UTF-8"));
            }
            case "set": {
                synchronized (this) {
                    long e = Long.parseLong(nz(q.get("e"), "0"));
                    long sq = Long.parseLong(nz(q.get("s"), "0"));
                    // drop updates that arrive out of order
                    if (e < lastEpoch || (e == lastEpoch && sq < lastSeq)) return text(200, "stale");
                    lastEpoch = e;
                    lastSeq = sq;
                    String b = q.get("b");
                    String a = q.get("a");
                    if (b != null) sButtons = Integer.parseInt(b);
                    if (a != null) sAudio = Integer.parseInt(a);
                    String pz = q.get("p");
                    if (pz != null) sPaused = Integer.parseInt(pz);
                }
                return text(200, "");
            }
            case "boot":
                vfs.sdMounted = false;
                return text(200, "");
            case "slot": {
                String m = "sd";
                File f = new File(dataDir, "slot.txt");
                if (f.exists()) m = new String(readAll(new FileInputStream(f)), "UTF-8").trim();
                if (m.equals("dim") && !new File(dataDir, "dim.bin").exists()) m = "none";
                return text(200, m.isEmpty() ? "sd" : m);
            }
            case "slot/set": {
                try (FileOutputStream o = new FileOutputStream(new File(dataDir, "slot.txt"))) {
                    o.write(nz(q.get("m"), "sd").getBytes("UTF-8"));
                }
                return text(200, "");
            }
            case "dim/info": {
                File f = new File(dataDir, "dim.bin");
                return text(200, String.valueOf(f.exists() ? f.length() : 0));
            }
            case "dim/upload":
            case "dim/write": {
                // uploads go to dim.tmp (committed at the end); writes patch dim.bin
                boolean up = op.equals("dim/upload");
                File f = new File(dataDir, up ? "dim.tmp" : "dim.bin");
                if (up && "1".equals(q.get("t"))) f.delete();
                if (!up && !f.exists()) return text(404, "");
                try (java.io.RandomAccessFile r = new java.io.RandomAccessFile(f, "rw")) {
                    r.seek(Long.parseLong(nz(q.get("o"), "0")));
                    r.write(b64(q.get("d")));
                }
                return text(200, "");
            }
            case "dim/commit": {
                File tmp = new File(dataDir, "dim.tmp");
                File dst = new File(dataDir, "dim.bin");
                if (!tmp.exists()) return text(404, "");
                dst.delete();
                return text(tmp.renameTo(dst) ? 200 : 500, "");
            }
            case "dim/read": {
                File f = new File(dataDir, "dim.bin");
                if (!f.exists()) return text(404, "");
                long off = Long.parseLong(nz(q.get("o"), "0"));
                int n = Integer.parseInt(nz(q.get("n"), "0"));
                byte[] out = new byte[(int) Math.max(0, Math.min(n, f.length() - off))];
                try (java.io.RandomAccessFile r = new java.io.RandomAccessFile(f, "r")) {
                    r.seek(off);
                    r.readFully(out);
                }
                return bytes(200, "application/octet-stream", out);
            }
            case "dim/erase": {
                File f = new File(dataDir, "dim.bin");
                if (!f.exists()) return text(404, "");
                long off = Long.parseLong(nz(q.get("o"), "0"));
                int n = Integer.parseInt(nz(q.get("n"), "0"));
                byte[] ff = new byte[n];
                java.util.Arrays.fill(ff, (byte) 0xff);
                try (java.io.RandomAccessFile r = new java.io.RandomAccessFile(f, "rw")) {
                    r.seek(off);
                    r.write(ff);
                }
                return text(200, "");
            }
            case "nfc/info":
                return text(200, nfc != null && nfc.available() ? "1" : "0");
            case "nfc/start":
                if (nfc != null) nfc.start();
                return text(200, "");
            case "nfc/stop":
                if (nfc != null) nfc.stop();
                return text(200, "");
            case "nfc/poll": {
                String r = nfc == null ? null : nfc.poll("1".equals(q.get("fresh")));
                return r == null ? text(404, "") : text(200, r);
            }
            case "nfc/tx": {
                if (nfc == null) return text(404, "");
                int t = Integer.parseInt(nz(q.get("t"), "0"));
                try {
                    return bytes(200, "application/octet-stream", nfc.transceive(b64(q.get("d")), t));
                } catch (IOException e) {
                    return text(500, "");
                }
            }
            case "battery": {
                int[] bat = battery();
                lastBattery = bat;
                return bytes(200, "application/json", ("{\"pct\":" + bat[0] + ",\"chg\":" + bat[1] + "}").getBytes("UTF-8"));
            }
            case "nvm": {
                File f = new File(dataDir, "nvm.bin");
                if (!f.exists()) return bytes(200, "application/octet-stream", new byte[0]);
                return bytes(200, "application/octet-stream", readAll(new FileInputStream(f)));
            }
            case "nvmset": {
                byte[] d = b64(q.get("d"));
                try (FileOutputStream o = new FileOutputStream(new File(dataDir, "nvm.bin"))) {
                    o.write(d);
                }
                return text(200, "");
            }
            default:
                return text(404, "");
        }
    }
}

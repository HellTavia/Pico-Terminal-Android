package com.flo.picoterminal;

import android.content.res.AssetManager;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;

/**
 * Overlay filesystem: read-only base image in the APK assets (fs/<root>/...)
 * plus a writable overlay in the app's private storage, with tombstones for
 * files deleted from the base image.
 */
final class Vfs {

    static final class Root {
        final String assetBase;      // e.g. "fs/CIRCUITPY"
        final File overlay;          // writable directory
        final File tombFile;
        final Set<String> tomb = new HashSet<>();
        // base image manifest: rel path -> size (files); dirs -> -1
        final Map<String, Long> base = new HashMap<>();
        final Map<String, TreeSet<String>> children = new HashMap<>();

        Root(String assetBase, File overlay) {
            this.assetBase = assetBase;
            this.overlay = overlay;
            overlay.mkdirs();
            tombFile = new File(overlay, ".tombstones");
            loadTomb();
            children.put("", new TreeSet<String>());
            base.put("", -1L);
        }

        void addBase(String rel, long size) {
            base.put(rel, size);
            String child = rel;
            while (true) {
                int i = child.lastIndexOf('/');
                String parent = i < 0 ? "" : child.substring(0, i);
                String name = i < 0 ? child : child.substring(i + 1);
                TreeSet<String> set = children.get(parent);
                if (set == null) {
                    set = new TreeSet<>();
                    children.put(parent, set);
                }
                set.add(name);
                if (parent.isEmpty()) break;
                if (!base.containsKey(parent)) base.put(parent, -1L);
                child = parent;
            }
        }

        private void loadTomb() {
            tomb.clear();
            if (!tombFile.exists()) return;
            try (BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(tombFile), "UTF-8"))) {
                String l;
                while ((l = r.readLine()) != null) if (!l.isEmpty()) tomb.add(l);
            } catch (IOException ignored) {
            }
        }

        private void saveTomb() {
            try (OutputStream o = new FileOutputStream(tombFile)) {
                StringBuilder sb = new StringBuilder();
                for (String t : tomb) sb.append(t).append('\n');
                o.write(sb.toString().getBytes("UTF-8"));
            } catch (IOException ignored) {
            }
        }

        boolean tombed(String rel) {
            if (tomb.isEmpty()) return false;
            String p = rel;
            while (true) {
                if (tomb.contains(p)) return true;
                int i = p.lastIndexOf('/');
                if (i < 0) return false;
                p = p.substring(0, i);
            }
        }

        File ov(String rel) {
            return rel.isEmpty() ? overlay : new File(overlay, rel);
        }

        /** "f size" / "d 0" / null */
        long[] stat(String rel) {
            if (rel.isEmpty()) return new long[]{1, 0};
            File o = ov(rel);
            if (o.exists()) return o.isDirectory() ? new long[]{1, 0} : new long[]{0, o.length()};
            if (tombed(rel)) return null;
            Long s = base.get(rel);
            if (s == null) return null;
            return s < 0 ? new long[]{1, 0} : new long[]{0, s};
        }

        boolean isDir(String rel) {
            long[] s = stat(rel);
            return s != null && s[0] == 1;
        }

        List<String> list(String rel) {
            if (!isDir(rel)) return null;
            TreeSet<String> names = new TreeSet<>();
            File o = ov(rel);
            String[] on = o.isDirectory() ? o.list() : null;
            if (on != null) for (String n : on) if (!n.equals(".tombstones")) names.add(n);
            if (rel.isEmpty() || !tombed(rel)) {
                TreeSet<String> b = children.get(rel);
                if (b != null) {
                    for (String n : b) {
                        String r = rel.isEmpty() ? n : rel + "/" + n;
                        if (!tombed(r)) names.add(n);
                    }
                }
            }
            return new ArrayList<>(names);
        }

        boolean ensureParent(String rel) {
            int i = rel.lastIndexOf('/');
            String parent = i < 0 ? "" : rel.substring(0, i);
            if (!parent.isEmpty() && !isDir(parent)) return false;
            ov(parent).mkdirs();
            return true;
        }

        int write(Vfs v, String rel, long off, byte[] data, boolean trunc) throws IOException {
            if (!ensureParent(rel)) return 404;
            File o = ov(rel);
            if (o.isDirectory()) return 409;
            if (!o.exists()) {
                long[] st = stat(rel);
                if (st != null && st[0] == 0 && !trunc) {
                    // copy-on-write from the base image
                    try (InputStream in = v.assets.open(assetBase + "/" + rel);
                         OutputStream out = new FileOutputStream(o)) {
                        byte[] buf = new byte[65536];
                        int n;
                        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                    }
                } else {
                    new FileOutputStream(o).close();
                }
            }
            if (tomb.remove(rel)) saveTomb();
            try (RandomAccessFile f = new RandomAccessFile(o, "rw")) {
                if (trunc) f.setLength(0);
                f.seek(off);
                f.write(data);
            }
            return 200;
        }

        int remove(String rel) {
            long[] st = stat(rel);
            if (st == null) return 404;
            if (st[0] == 1) return 409;
            File o = ov(rel);
            if (o.exists()) o.delete();
            if (base.containsKey(rel)) {
                tomb.add(rel);
                saveTomb();
            }
            return 200;
        }

        int mkdir(String rel) {
            if (stat(rel) != null) return 409;
            if (!ensureParent(rel)) return 404;
            ov(rel).mkdirs();
            if (tomb.remove(rel)) saveTomb();
            return 200;
        }

        int rmdir(String rel) {
            if (!isDir(rel)) return 404;
            List<String> l = list(rel);
            if (l != null && !l.isEmpty()) return 400;
            File o = ov(rel);
            if (o.isDirectory()) o.delete();
            if (base.containsKey(rel)) {
                tomb.add(rel);
                saveTomb();
            }
            return 200;
        }
    }

    final AssetManager assets;
    final Root c;
    final Root sd;
    volatile boolean sdMounted = false;

    // small cache of open asset streams for sequential reads
    private static final class Open {
        InputStream in;
        long pos;
    }

    private final LinkedHashMap<String, Open> openCache = new LinkedHashMap<String, Open>(8, 0.75f, true) {
        @Override
        protected boolean removeEldestEntry(Map.Entry<String, Open> e) {
            if (size() > 6) {
                try {
                    e.getValue().in.close();
                } catch (IOException ignored) {
                }
                return true;
            }
            return false;
        }
    };

    Vfs(AssetManager assets, File dataDir) throws IOException {
        this.assets = assets;
        c = new Root("fs/CIRCUITPY", new File(dataDir, "circuitpy"));
        sd = new Root("fs/sd", new File(dataDir, "sd"));
        try (BufferedReader r = new BufferedReader(new InputStreamReader(assets.open("fs/manifest.tsv"), "UTF-8"))) {
            String l;
            while ((l = r.readLine()) != null) {
                int t1 = l.indexOf('\t');
                int t2 = l.indexOf('\t', t1 + 1);
                if (t1 < 0 || t2 < 0) continue;
                String rootName = l.substring(0, t1);
                String rel = l.substring(t1 + 1, t2);
                long size = Long.parseLong(l.substring(t2 + 1));
                (rootName.equals("sd") ? sd : c).addBase(rel, size);
            }
        }
    }

    /** emulated absolute path -> {root, rel} */
    Object[] resolve(String path) {
        String p = path;
        while (p.startsWith("/")) p = p.substring(1);
        while (p.endsWith("/")) p = p.substring(0, p.length() - 1);
        if (sdMounted && (p.equals("sd") || p.startsWith("sd/"))) {
            return new Object[]{sd, p.length() > 2 ? p.substring(3) : ""};
        }
        return new Object[]{c, p};
    }

    synchronized long[] stat(String path) {
        Object[] r = resolve(path);
        return ((Root) r[0]).stat((String) r[1]);
    }

    synchronized List<String> list(String path) {
        Object[] r = resolve(path);
        return ((Root) r[0]).list((String) r[1]);
    }

    synchronized byte[] read(String path, long off, int n) throws IOException {
        Object[] r = resolve(path);
        Root root = (Root) r[0];
        String rel = (String) r[1];
        long[] st = root.stat(rel);
        if (st == null || st[0] == 1) return null;
        long size = st[1];
        if (off >= size || n <= 0) return new byte[0];
        int len = (int) Math.min(n, size - off);
        byte[] out = new byte[len];
        File o = root.ov(rel);
        if (o.exists()) {
            try (RandomAccessFile f = new RandomAccessFile(o, "r")) {
                f.seek(off);
                f.readFully(out);
            }
            return out;
        }
        String key = root.assetBase + "/" + rel;
        Open op = openCache.get(key);
        if (op == null || op.pos > off) {
            if (op != null) {
                try {
                    op.in.close();
                } catch (IOException ignored) {
                }
            }
            op = new Open();
            op.in = assets.open(key, AssetManager.ACCESS_RANDOM);
            op.pos = 0;
            openCache.put(key, op);
        }
        long skip = off - op.pos;
        while (skip > 0) {
            long s = op.in.skip(skip);
            if (s <= 0) {
                // fall back to reading
                byte[] tmp = new byte[(int) Math.min(65536, skip)];
                int k = op.in.read(tmp);
                if (k <= 0) throw new IOException("EOF while seeking");
                s = k;
            }
            skip -= s;
            op.pos += s;
        }
        int got = 0;
        while (got < len) {
            int k = op.in.read(out, got, len - got);
            if (k <= 0) break;
            got += k;
        }
        op.pos += got;
        return out;
    }

    /** opens a stream on a whole file (for media playback) */
    synchronized InputStream openStream(String path) throws IOException {
        Object[] r = resolve(path);
        Root root = (Root) r[0];
        String rel = (String) r[1];
        long[] st = root.stat(rel);
        if (st == null || st[0] == 1) return null;
        File o = root.ov(rel);
        if (o.exists()) return new FileInputStream(o);
        return assets.open(root.assetBase + "/" + rel);
    }

    private void invalidate(Root root, String rel) {
        openCache.remove(root.assetBase + "/" + rel);
    }

    synchronized int write(String path, long off, byte[] data, boolean trunc) throws IOException {
        Object[] r = resolve(path);
        invalidate((Root) r[0], (String) r[1]);
        return ((Root) r[0]).write(this, (String) r[1], off, data, trunc);
    }

    synchronized int remove(String path) {
        Object[] r = resolve(path);
        return ((Root) r[0]).remove((String) r[1]);
    }

    synchronized int mkdir(String path) {
        Object[] r = resolve(path);
        return ((Root) r[0]).mkdir((String) r[1]);
    }

    synchronized int rmdir(String path) {
        Object[] r = resolve(path);
        return ((Root) r[0]).rmdir((String) r[1]);
    }

    synchronized int rename(String a, String b) throws IOException {
        long[] st = stat(a);
        if (st == null) return 404;
        if (st[0] == 1) return 409;
        byte[] data = read(a, 0, (int) st[1]);
        if (stat(b) != null) remove(b);
        int s = write(b, 0, data, true);
        if (s == 200) remove(a);
        return s;
    }

    static List<String> sorted(List<String> l) {
        Collections.sort(l);
        return l;
    }
}

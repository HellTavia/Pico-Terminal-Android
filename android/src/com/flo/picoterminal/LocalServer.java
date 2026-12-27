package com.flo.picoterminal;

import android.util.Log;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.net.URLDecoder;
import java.security.SecureRandom;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Tiny HTTP/1.1 server bound to 127.0.0.1, serving the web runtime, the
 * emulated filesystem and the host API to the WebView. Every URL must start
 * with a random per-launch token so other apps cannot use it.
 */
final class LocalServer extends Thread {

    interface Handler {
        Response handle(String path, Map<String, String> query, Map<String, String> headers) throws Exception;
    }

    static final class Response {
        int code = 200;
        String mime = "text/plain; charset=utf-8";
        byte[] body;
        InputStream stream;
        long length = -1;
        final Map<String, String> headers = new HashMap<>();

        static Response bytes(int code, String mime, byte[] body) {
            Response r = new Response();
            r.code = code;
            r.mime = mime;
            r.body = body == null ? new byte[0] : body;
            return r;
        }

        static Response text(int code, String s) {
            try {
                return bytes(code, "text/plain; charset=utf-8", s.getBytes("UTF-8"));
            } catch (IOException e) {
                return bytes(code, "text/plain", new byte[0]);
            }
        }
    }

    private final ServerSocket server;
    private final Handler handler;
    final String token;
    private final ExecutorService pool = Executors.newCachedThreadPool();
    private volatile boolean running = true;

    LocalServer(Handler handler) throws IOException {
        super("pico-http");
        setDaemon(true);
        this.handler = handler;
        server = new ServerSocket(0, 64, InetAddress.getByName("127.0.0.1"));
        byte[] t = new byte[12];
        new SecureRandom().nextBytes(t);
        StringBuilder sb = new StringBuilder();
        for (byte b : t) sb.append(String.format(Locale.ROOT, "%02x", b & 0xff));
        token = sb.toString();
    }

    int port() {
        return server.getLocalPort();
    }

    String baseUrl() {
        return "http://127.0.0.1:" + port() + "/" + token + "/";
    }

    void shutdown() {
        running = false;
        try {
            server.close();
        } catch (IOException ignored) {
        }
        pool.shutdownNow();
    }

    @Override
    public void run() {
        while (running) {
            try {
                final Socket s = server.accept();
                pool.execute(new Runnable() {
                    @Override
                    public void run() {
                        serve(s);
                    }
                });
            } catch (IOException e) {
                if (!running) return;
            }
        }
    }

    private static String readLine(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream(128);
        int c;
        while ((c = in.read()) >= 0) {
            if (c == '\n') break;
            if (c != '\r') b.write(c);
            if (b.size() > 65536 * 4) throw new IOException("line too long");
        }
        if (c < 0 && b.size() == 0) return null;
        return b.toString("UTF-8");
    }

    static Map<String, String> parseQuery(String q) {
        Map<String, String> m = new HashMap<>();
        if (q == null || q.isEmpty()) return m;
        for (String part : q.split("&")) {
            int i = part.indexOf('=');
            try {
                if (i < 0) m.put(URLDecoder.decode(part, "UTF-8"), "");
                else m.put(URLDecoder.decode(part.substring(0, i), "UTF-8"), URLDecoder.decode(part.substring(i + 1), "UTF-8"));
            } catch (Exception ignored) {
            }
        }
        return m;
    }

    private static String reason(int code) {
        switch (code) {
            case 200: return "OK";
            case 206: return "Partial Content";
            case 400: return "Bad Request";
            case 403: return "Forbidden";
            case 404: return "Not Found";
            case 409: return "Conflict";
            case 416: return "Range Not Satisfiable";
            default: return "Error";
        }
    }

    private void serve(Socket s) {
        try {
            s.setTcpNoDelay(true);
            s.setSoTimeout(30000);
            InputStream in = new BufferedInputStream(s.getInputStream(), 16384);
            OutputStream out = new BufferedOutputStream(s.getOutputStream(), 65536);
            while (running) {
                String line;
                try {
                    line = readLine(in);
                } catch (SocketTimeoutException e) {
                    break;
                }
                if (line == null) break;
                if (line.isEmpty()) continue;
                String[] parts = line.split(" ");
                if (parts.length < 2) break;
                String method = parts[0];
                String target = parts[1];
                Map<String, String> hdr = new HashMap<>();
                String h;
                while ((h = readLine(in)) != null && !h.isEmpty()) {
                    int i = h.indexOf(':');
                    if (i > 0) hdr.put(h.substring(0, i).trim().toLowerCase(Locale.ROOT), h.substring(i + 1).trim());
                }
                // discard any request body
                String cl = hdr.get("content-length");
                if (cl != null) {
                    long n = Long.parseLong(cl);
                    while (n > 0) {
                        long k = in.skip(n);
                        if (k <= 0) {
                            if (in.read() < 0) break;
                            k = 1;
                        }
                        n -= k;
                    }
                }
                boolean keepAlive = !"close".equalsIgnoreCase(hdr.get("connection"));
                String path = target, query = null;
                int qi = target.indexOf('?');
                if (qi >= 0) {
                    path = target.substring(0, qi);
                    query = target.substring(qi + 1);
                }
                try {
                    path = URLDecoder.decode(path.replace("+", "%2B"), "UTF-8");
                } catch (Exception ignored) {
                }
                Response r;
                String prefix = "/" + token + "/";
                if (!path.startsWith(prefix)) {
                    r = Response.text(403, "");
                } else {
                    try {
                        r = handler.handle("/" + path.substring(prefix.length()), parseQuery(query), hdr);
                    } catch (Exception e) {
                        Log.e("PicoTerminal", "handler " + path, e);
                        r = Response.text(500, String.valueOf(e));
                    }
                    if (r == null) r = Response.text(404, "");
                }
                write(out, method, r, hdr, keepAlive);
                if (!keepAlive) break;
            }
        } catch (IOException ignored) {
        } finally {
            try {
                s.close();
            } catch (IOException ignored) {
            }
        }
    }

    private void write(OutputStream out, String method, Response r, Map<String, String> req, boolean keepAlive) throws IOException {
        long total = r.body != null ? r.body.length : r.length;
        long start = 0, end = total - 1;
        int code = r.code;
        String range = req.get("range");
        if (code == 200 && range != null && range.startsWith("bytes=") && total >= 0) {
            String spec = range.substring(6);
            int dash = spec.indexOf('-');
            try {
                String a = spec.substring(0, dash).trim(), b = spec.substring(dash + 1).trim();
                if (a.isEmpty()) {
                    long n = Long.parseLong(b);
                    start = Math.max(0, total - n);
                } else {
                    start = Long.parseLong(a);
                    if (!b.isEmpty()) end = Math.min(total - 1, Long.parseLong(b));
                }
                if (start > end || start >= total) {
                    code = 416;
                } else {
                    code = 206;
                }
            } catch (Exception e) {
                start = 0;
                end = total - 1;
            }
        }
        StringBuilder sb = new StringBuilder();
        sb.append("HTTP/1.1 ").append(code).append(' ').append(reason(code)).append("\r\n");
        sb.append("Content-Type: ").append(r.mime).append("\r\n");
        sb.append("Cross-Origin-Opener-Policy: same-origin\r\n");
        sb.append("Cross-Origin-Embedder-Policy: require-corp\r\n");
        sb.append("Cross-Origin-Resource-Policy: same-origin\r\n");
        sb.append("Cache-Control: no-store\r\n");
        sb.append("Accept-Ranges: bytes\r\n");
        for (Map.Entry<String, String> e : r.headers.entrySet()) {
            sb.append(e.getKey()).append(": ").append(e.getValue()).append("\r\n");
        }
        long len;
        if (code == 416) {
            len = 0;
            sb.append("Content-Range: bytes */").append(total).append("\r\n");
        } else if (code == 206) {
            len = end - start + 1;
            sb.append("Content-Range: bytes ").append(start).append('-').append(end).append('/').append(total).append("\r\n");
        } else {
            len = total;
        }
        if (len < 0) {
            keepAlive = false;
        } else {
            sb.append("Content-Length: ").append(len).append("\r\n");
        }
        sb.append(keepAlive ? "Connection: keep-alive\r\n" : "Connection: close\r\n");
        sb.append("\r\n");
        out.write(sb.toString().getBytes("UTF-8"));
        if (!"HEAD".equals(method) && code != 416) {
            if (r.body != null) {
                out.write(r.body, (int) start, (int) (len < 0 ? r.body.length : len));
            } else if (r.stream != null) {
                InputStream in = r.stream;
                try {
                    long skip = start;
                    while (skip > 0) {
                        long k = in.skip(skip);
                        if (k <= 0) {
                            if (in.read() < 0) break;
                            k = 1;
                        }
                        skip -= k;
                    }
                    byte[] buf = new byte[65536];
                    long left = len < 0 ? Long.MAX_VALUE : len;
                    while (left > 0) {
                        int n = in.read(buf, 0, (int) Math.min(buf.length, left));
                        if (n <= 0) break;
                        out.write(buf, 0, n);
                        left -= n;
                    }
                } finally {
                    in.close();
                }
            }
        } else if (r.stream != null) {
            r.stream.close();
        }
        out.flush();
    }
}

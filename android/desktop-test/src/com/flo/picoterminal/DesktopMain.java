package com.flo.picoterminal;
import android.content.res.AssetManager;
import java.io.*;
public class DesktopMain {
    public static void main(String[] a) throws Exception {
        File assetsDir = new File(a[0]);
        File data = new File(a[1]);
        data.mkdirs();
        final AssetManager am = new AssetManager(assetsDir);
        Vfs vfs = new Vfs(am, data);
        HostApi api = new HostApi(vfs, data, new HostApi.Assets() {
            public InputStream open(String n) throws IOException { return am.open(n); }
        }, new HostApi.Battery() {
            public int[] read() { return new int[]{87, 0}; }
        });
        LocalServer s = new LocalServer(api);
        s.start();
        System.out.println(s.baseUrl());
        System.out.flush();
        s.join();
    }
}

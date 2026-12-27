package android.content.res;
import java.io.*;
public final class AssetManager {
    public static final int ACCESS_RANDOM = 1;
    private final File root;
    public AssetManager(File root) { this.root = root; }
    public InputStream open(String name) throws IOException { return open(name, 0); }
    public InputStream open(String name, int mode) throws IOException {
        // emulate compressed assets: plain buffered stream (skip works)
        return new BufferedInputStream(new FileInputStream(new File(root, name)), 65536);
    }
}

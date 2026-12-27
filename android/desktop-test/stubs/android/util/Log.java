package android.util;
public final class Log {
    public static int d(String t, String m) { System.err.println("D/" + t + ": " + m); return 0; }
    public static int e(String t, String m) { System.err.println("E/" + t + ": " + m); return 0; }
    public static int e(String t, String m, Throwable e) { System.err.println("E/" + t + ": " + m); e.printStackTrace(); return 0; }
}

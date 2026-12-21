package org.nx2a;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.system.Os;
import android.widget.Toast;
import org.json.JSONObject;
import java.io.*;
import java.util.*;
import java.util.zip.*;

/** A driver choice belongs to this game. Publish imports only after validating their contents. */
final class GpuDrivers {
    static final int PICK = 7521;
    private static final long LIMIT = 192L * 1024 * 1024;
    private final Activity activity;
    private final SharedPreferences prefs;
    private final File root;

    GpuDrivers(Activity activity) {
        this.activity = activity;
        prefs = activity.getSharedPreferences("gpu-drivers", 0);
        root = new File(activity.getFilesDir(), "gpu-drivers");
    }

    private String selected() { return prefs.getString("selected", ""); }

    void prepareStartup() {
        String path = selected();
        // Preserve an explicitly bundled driver until the first menu choice.
        if (!prefs.contains("selected")) return;
        File file = new File(path);
        File parent = file.getParentFile();
        if (parent == null || !root.equals(parent.getParentFile()) ||
            !file.getName().equals(prefs.getString(parent.getName() + "-lib", "")) ||
            !file.isFile()) path = "";
        try { Os.setenv("NX2A_SELECTED_DRIVER", path, true); }
        catch (android.system.ErrnoException e) { throw new IllegalStateException(e); }
    }

    private boolean zh() { return activity.getResources().getConfiguration().locale.getLanguage().equals("zh"); }
    private String system() { return zh() ? "系统 Vulkan" : "System Vulkan"; }

    void show() {
        List<String> names = new ArrayList<>(), paths = new ArrayList<>();
        names.add(system());
        paths.add("");
        File[] dirs = root.listFiles(File::isDirectory);
        if (dirs != null) {
            Arrays.sort(dirs);
            for (File dir : dirs) {
                File library = new File(dir, prefs.getString(dir.getName() + "-lib", ""));
                if (!library.isFile()) continue;
                names.add(prefs.getString(dir.getName(), library.getName()));
                paths.add(library.getAbsolutePath());
            }
        }
        String active = Os.getenv("NX2A_ACTIVE_DRIVER");
        int idx = paths.indexOf(active);
        String current = idx < 0 ? (active == null ? system() : new File(active).getName()) : names.get(idx);
        new AlertDialog.Builder(activity)
            .setTitle((zh() ? "图形驱动 · 当前：" : "GPU driver · Current: ") + current)
            .setSingleChoiceItems(names.toArray(new String[0]), prefs.contains("selected") ? Math.max(0, paths.indexOf(selected())) : idx, (d, i) -> {
                prefs.edit().putString("selected", paths.get(i)).apply();
                d.dismiss();
                message(zh() ? "下次启动游戏时生效" : "Applies next launch");
            })
            .setPositiveButton(zh() ? "导入 Turnip…" : "Import Turnip…", (d, w) -> {
                Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                activity.startActivityForResult(intent, PICK);
            }).setNegativeButton(android.R.string.cancel, null).show();
    }

    private void message(String text) { Toast.makeText(activity, text, Toast.LENGTH_LONG).show(); }

    void importFrom(Uri uri) {
        new Thread(() -> {
            String result;
            try {
                String label = install(uri);
                result = (zh() ? "已导入：" : "Imported: ") + label;
            } catch (Exception e) {
                result = (zh() ? "导入失败：" : "Import failed: ") + e.getMessage();
            }
            final String feedback = result;
            activity.runOnUiThread(() -> {
                if (!activity.isFinishing() && !activity.isDestroyed()) { message(feedback); show(); }
            });
        }, "gpu-driver-import").start();
    }

    private static long copy(InputStream input, OutputStream output, long limit) throws IOException {
        byte[] buffer = new byte[65536];
        long total = 0;
        for (int n; (n = input.read(buffer)) != -1;) {
            total += n;
            if (total > limit) throw new IOException("Driver package too large");
            output.write(buffer, 0, n);
        }
        return total;
    }

    private String install(Uri uri) throws Exception {
        if (!root.isDirectory() && !root.mkdirs()) throw new IOException("Driver directory unavailable");
        File archive = File.createTempFile("driver-", ".zip", activity.getCacheDir());
        String id = UUID.randomUUID().toString();
        File stage = new File(root, "." + id);
        try {
            try (InputStream input = activity.getContentResolver().openInputStream(uri);
                 OutputStream output = new FileOutputStream(archive)) {
                if (input == null) throw new IOException("Cannot open file");
                copy(input, output, LIMIT);
            }
            try (ZipFile zip = new ZipFile(archive)) {
                ZipEntry meta = zip.getEntry("meta.json");
                if (meta == null || zip.size() > 128) throw new IOException("Expected a Turnip ZIP with meta.json");
                ByteArrayOutputStream json = new ByteArrayOutputStream();
                try (InputStream input = zip.getInputStream(meta)) { copy(input, json, 65536); }
                JSONObject info = new JSONObject(json.toString("UTF-8"));
                if (info.optInt("minApi", 0) > android.os.Build.VERSION.SDK_INT) throw new IOException("Android version too low");
                String lib = info.getString("libraryName");
                if (!lib.matches("[a-zA-Z0-9_+-][a-zA-Z0-9_.+-]*\\.so") || zip.getEntry(lib) == null)
                    throw new IOException("Missing driver library");
                String label = (info.getString("name") + " " + info.optString("driverVersion", "")).trim();
                if (label.isEmpty() || label.length() > 160 || label.matches("(?s).*\\p{Cntrl}.*"))
                    throw new IOException("Invalid driver name");
                if (!stage.mkdir()) throw new IOException("Cannot stage driver");
                long remaining = LIMIT;
                Enumeration<? extends ZipEntry> files = zip.entries();
                while (files.hasMoreElements()) {
                    ZipEntry entry = files.nextElement();
                    String name = entry.getName();
                    if (!name.matches("[a-zA-Z0-9_+-][a-zA-Z0-9_.+-]*\\.so")) continue;
                    File file = new File(stage, name);
                    if (!file.createNewFile()) throw new IOException("Duplicate library");
                    try (InputStream in = zip.getInputStream(entry); OutputStream out = new FileOutputStream(file)) {
                        remaining -= copy(in, out, remaining);
                    }
                    try (DataInputStream in = new DataInputStream(new FileInputStream(file))) {
                        byte[] header = new byte[20]; in.readFully(header);
                        if (header[0]!=127 || header[1]!='E' || header[2]!='L' || header[3]!='F' ||
                            header[4]!=2 || header[5]!=1 || header[16]!=3 || header[17]!=0 || header[18]!=(byte)183 || header[19]!=0)
                            throw new IOException("Expected Android arm64 shared library");
                    }
                    if (!file.setReadOnly()) throw new IOException("Cannot protect imported driver");
                }
                if (!stage.renameTo(new File(root, id))) throw new IOException("Cannot install driver");
                prefs.edit().putString(id, label).putString(id + "-lib", lib).apply();
                return label;
            }
        } finally {
            archive.delete();
            File[] files = stage.listFiles();
            if (files != null) for (File file : files) file.delete();
            stage.delete();
        }
    }
}

"""Generate the Android startup and data-import UI for a PS2 build."""
import re
import ps2_iso
from pathlib import Path
import xml.etree.ElementTree as ET

MANIFEST = "android/app/src/main/AndroidManifest.xml"
MAIN_CPP = "ps2xRuntime/src/main.cpp"
ACTIVITY = "com.ps2x.runner.LauncherActivity"
GAME_ACTIVITY = "com.ps2x.runner.GameActivity"
JAVA_DIR = "android/app/src/main/java/com/ps2x/runner"
ANDROID = "{http://schemas.android.com/apk/res/android}"

def patch_manifest(source,title=None):
    ET.register_namespace("android", ANDROID[1:-1])
    tree=ET.fromstring(source)
    app=tree.find("application")
    if app is None:
        raise ValueError("Unexpected Android manifest")
    activities=[a for a in app.findall("activity") if a.get(ANDROID+"name")=="android.app.NativeActivity"]
    if len(activities)!=1:
        raise ValueError("Unexpected native activity")
    native=activities[0]
    native.set(ANDROID+"name",GAME_ACTIVITY)
    native.set(ANDROID+"exported","false")
    native.set(ANDROID+"process",":game")
    for entry in native.findall("intent-filter"):
        native.remove(entry)
    app.set(ANDROID+"hasCode","true")
    if title:
        app.set(ANDROID+"label",title.replace("$","＄").replace("@","＠").replace("?","？"))
    launcher=ET.SubElement(app,"activity",{
        ANDROID+"name":ACTIVITY,ANDROID+"exported":"true",
        ANDROID+"configChanges":"orientation|screenSize|screenLayout|keyboard|keyboardHidden|navigation"})
    intent=ET.SubElement(launcher,"intent-filter")
    ET.SubElement(intent,"action",{ANDROID+"name":"android.intent.action.MAIN"})
    ET.SubElement(intent,"category",{ANDROID+"name":"android.intent.category.LAUNCHER"})
    return ET.tostring(tree,encoding="unicode",xml_declaration=True)+"\n"

def patch_main(source):
    def replace(old,new):
        nonlocal source
        if source.count(old)!=1:
            raise ValueError("Pinned PS2 Android runtime source changed")
        source=source.replace(old,new,1)
    replace("        g_logcatThread = std::thread([]()",
        """        FILE *runtimeLog = nullptr;
        if (const char *root = std::getenv("RECOMP_GAME_ROOT"))
        {
            const auto path = std::filesystem::path(root) / ".recomp-runtime.log";
            runtimeLog = std::fopen(path.string().c_str(), "w");
        }
        g_logcatThread = std::thread([runtimeLog]()""")
    replace("                                         char line[1024];",
        "                                         size_t logBytes = 0;\n                                         char line[1024];")
    replace('                                             __android_log_write(ANDROID_LOG_INFO, "ps2x", line);',
        """                                             __android_log_write(ANDROID_LOG_INFO, "ps2x", line);
                                             if (runtimeLog && logBytes < 4 * 1024 * 1024)
                                             {
                                                 std::fprintf(runtimeLog, "%s\\n", line);
                                                 std::fflush(runtimeLog);
                                                 logBytes += len + 1;
                                             }""")
    replace("                                             return;\n                                         }\n                                         size_t logBytes",
        "                                             if (runtimeLog) std::fclose(runtimeLog);\n                                             return;\n                                         }\n                                         size_t logBytes")
    replace("                                         fclose(reader);",
        "                                         fclose(reader);\n                                         if (runtimeLog) std::fclose(runtimeLog);")
    replace("        const std::filesystem::path configuredPath = std::filesystem::path(PS2X_DEFAULT_BOOT_ELF);",
        """        const std::filesystem::path configuredPath = std::filesystem::path(PS2X_DEFAULT_BOOT_ELF);
#if defined(__ANDROID__)
        if (const char *root = std::getenv("RECOMP_GAME_ROOT"))
        {
            if (const char *boot = std::getenv("RECOMP_BOOT_FILE"))
                return std::filesystem::path(root) / boot;
            return std::filesystem::path(root) / configuredPath.filename();
        }
#endif""")
    return source

GAME_JAVA = r'''package com.ps2x.runner;
import android.app.NativeActivity;
import android.os.Bundle;
import android.system.Os;
import java.io.File;

public final class GameActivity extends NativeActivity {
    @Override public void onCreate(Bundle state) {
        File root = getExternalFilesDir(null);
        if (root == null) throw new IllegalStateException("Game storage is unavailable");
        new File(root,".recomp-trap.txt").delete();
        try {
            Os.setenv("RECOMP_GAME_ROOT", root.getAbsolutePath(), true);
            File live=getFilesDir();
            for(String name:new String[]{".rm-sample",".rm-control",".rm-fault"})
                new File(live,name).delete();
            new File(live,".rm-fault").createNewFile();
            new File(live,".rm-sample").createNewFile();
            Os.setenv("RECOMP_LIVE_DIR",live.getAbsolutePath(),true);
            String boot=getIntent().getStringExtra("boot");
            if(boot!=null) Os.setenv("RECOMP_BOOT_FILE",boot,true);
        }
        catch (Exception e) { throw new IllegalStateException("Cannot configure game storage", e); }
        super.onCreate(state);
    }
}
'''

LAUNCHER_JAVA = r'''package com.ps2x.runner;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.ApplicationExitInfo;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.ParcelFileDescriptor;
import android.os.Bundle;
import android.provider.DocumentsContract;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.*;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.HashSet;
import java.util.Locale;

public final class LauncherActivity extends Activity {
    private static final String BOOT = "__BOOT__";
    private static final boolean DISC = __DISC__;
    private static final int PICK = 31, PICK_ISO = 32;
    private File root;
    private TextView status;
    private Button play, choose, report, iso;
    private boolean busy;
    private long copied;
    private int files;
    private final String[] cols = {
        DocumentsContract.Document.COLUMN_DOCUMENT_ID,
        DocumentsContract.Document.COLUMN_DISPLAY_NAME,
        DocumentsContract.Document.COLUMN_MIME_TYPE
    };
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        root = getExternalFilesDir(null);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        int pad = (int)(24 * getResources().getDisplayMetrics().density);
        panel.setPadding(pad,pad,pad,pad);
        TextView heading = new TextView(this);
        heading.setText(getApplicationInfo().loadLabel(getPackageManager())); heading.setTextSize(26);
        panel.addView(heading);
        TextView detail = new TextView(this);
        detail.setText(DISC ? "Choose the original PS2 ISO or an extracted game folder." :
            "Import the folder containing "+BOOT);
        panel.addView(detail);
        status = new TextView(this); status.setTextSize(16); panel.addView(status);
        if(DISC) iso = button(panel,"Import ISO",v -> {
            Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            i.addCategory(Intent.CATEGORY_OPENABLE);
            i.setType("*/*");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivityForResult(i,PICK_ISO);
        });
        choose = button(panel,"Import game folder",v -> {
            Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivityForResult(i,PICK);
        });
        play = button(panel,"Play",v -> launch());
        report = button(panel,"Share runtime report",v -> shareReport());
        ScrollView scroll = new ScrollView(this); scroll.addView(panel); setContentView(scroll);
        refresh();
    }
    private Button button(LinearLayout p,String label,View.OnClickListener action) {
        Button b = new Button(this); b.setText(label); b.setOnClickListener(action); p.addView(b); return b;
    }
    private void refresh() {
        if (busy) return;
        boolean ready = root != null && new File(root,selectedBoot()).isFile() &&
            !new File(root,".recomp-incomplete").exists();
        status.setText(ready ? "Game files found. Select Play." :
            DISC ? "Select Import ISO to get started." : "Select Import game folder to get started.");
        status.setKeepScreenOn(false);
        if(iso!=null) iso.setEnabled(root!=null);
        choose.setEnabled(root != null); play.setEnabled(ready); report.setEnabled(true);
    }
    @Override protected void onResume() { super.onResume(); if (status != null) refresh(); }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if ((request!=PICK && !(DISC && request==PICK_ISO)) || result!=RESULT_OK || data==null || data.getData()==null || busy) return;
        Uri tree=data.getData();
        setBusy(request==PICK_ISO ? "Checking ISO" : "Checking game folder");
        new Thread(() -> {
            try {
                if(request==PICK_ISO) importIso(tree); else importTree(tree);
                runOnUiThread(() -> { busy=false; refresh(); status.setText("Game data imported. Select Play."); });
            } catch (Exception e) {
                runOnUiThread(() -> { busy=false; refresh(); status.setText("Import failed: "+e.getMessage()); });
            }
        },"ps2-import").start();
    }
    private void setBusy(String message) {
        status.setKeepScreenOn(true);
        if(iso!=null) iso.setEnabled(false);
        busy=true; choose.setEnabled(false); play.setEnabled(false); report.setEnabled(false); status.setText(message);
    }
    private static String clean(String name) throws IOException {
        if(name==null) throw new IOException("Missing file name");
        name=name.replaceFirst(";[0-9]+$","");
        if(name.isEmpty() || name.equals(".") || name.equals("..") ||
            name.contains("/") || name.contains("\\") || name.indexOf('\0')>=0 ||
            name.toLowerCase(Locale.ROOT).startsWith(".recomp-"))
            throw new IOException("Unsupported file name");
        return name;
    }
    private Cursor children(Uri tree,String id) throws IOException {
        Uri uri=DocumentsContract.buildChildDocumentsUriUsingTree(tree,id);
        Cursor c=getContentResolver().query(uri,cols,null,null,null);
        if(c==null) throw new IOException("Cannot read selected folder");
        return c;
    }
    private InputStream open(Uri tree,String id) throws IOException {
        InputStream in=getContentResolver().openInputStream(DocumentsContract.buildDocumentUriUsingTree(tree,id));
        if(in==null) throw new IOException("Cannot read game file");
        return in;
    }
    private void importIso(Uri uri) throws Exception {
        if(root==null) throw new IOException("Game storage is unavailable");
        ParcelFileDescriptor descriptor=getContentResolver().openFileDescriptor(uri,"r");
        if(descriptor==null) throw new IOException("Cannot open ISO");
        try(ParcelFileDescriptor.AutoCloseInputStream stream=new ParcelFileDescriptor.AutoCloseInputStream(descriptor)) {
            stageImport(staging -> {
                Ps2Iso image=new Ps2Iso(stream.getChannel(),staging);
                image.extract(
                    (done,total) -> runOnUiThread(() -> status.setText("Importing ISO "+done/1048576+" of "+total/1048576+" MB")));
            });
        }
    }
    private void importTree(Uri tree) throws Exception {
        if(root==null) throw new IOException("Game storage is unavailable");
        String top=DocumentsContract.getTreeDocumentId(tree);
        stageImport(staging -> copyTree(tree,top,staging,0));
    }
    private interface Importer { void copy(File staging) throws Exception; }
    private void stageImport(Importer importer) throws Exception {
        File staging=new File(root,".recomp-import");
        deleteTree(staging);
        if(!staging.mkdir()) throw new IOException("Cannot prepare game storage");
        File incomplete=new File(root,".recomp-incomplete");
        copied=0; files=0;
        try {
            importer.copy(staging);
            // The incomplete marker prevents Play until the transfer is complete.
            if(!incomplete.exists() && !incomplete.createNewFile()) throw new IOException("Cannot mark import");
            merge(staging,root);
            if(!incomplete.delete()) throw new IOException("Cannot finish import");
        } finally {
            deleteTree(staging);
        }
    }
    private void copyTree(Uri tree,String id,File dest,int depth) throws Exception {
        if(depth>32) throw new IOException("Game folders are too deeply nested");
        HashSet<String> names=new HashSet<>();
        try(Cursor c=children(tree,id)) {
            while(c.moveToNext()) {
                String child=c.getString(0), name=clean(c.getString(1));
                if(depth==0 && name.equalsIgnoreCase("SYSTEM.CNF")) name="SYSTEM.CNF";
                if(!DISC && depth==0 && name.equalsIgnoreCase(BOOT)) name=BOOT;
                if(!names.add(name.toUpperCase(Locale.ROOT))) throw new IOException("Duplicate disc file name");
                File out=new File(dest,name);
                if(DocumentsContract.Document.MIME_TYPE_DIR.equals(c.getString(2))) {
                    if(!out.mkdir()) throw new IOException("Cannot create "+name);
                    copyTree(tree,child,out,depth+1);
                } else {
                    if(++files>100000) throw new IOException("Too many game files");
                    try(InputStream in=open(tree,child); OutputStream stream=new BufferedOutputStream(new FileOutputStream(out))) {
                        byte[] buf=new byte[262144]; int n; long last=copied;
                        while((n=in.read(buf))!=-1) {
                            stream.write(buf,0,n); copied+=n;
                            if(copied-last>=16*1024*1024) {
                                final long mb=copied/1048576;
                                runOnUiThread(() -> status.setText("Importing game data: "+mb+" MB"));
                                last=copied;
                            }
                        }
                    }
                }
            }
        }
    }
    private static void merge(File from,File to) throws IOException {
        File[] items=from.listFiles();
        if(items==null) throw new IOException("Cannot read imported game data");
        for(File item:items) {
            File target=new File(to,item.getName());
            if(item.isDirectory()) {
                if(!target.exists() && !target.mkdir()) throw new IOException("Cannot create game directory");
                if(!target.isDirectory()) throw new IOException("Game data path conflict");
                merge(item,target);
            } else {
                Files.move(item.toPath(),target.toPath(),StandardCopyOption.REPLACE_EXISTING);
            }
        }
    }
    private static void deleteTree(File f) {
        if(f.isDirectory()) {
            File[] list=f.listFiles(); if(list!=null) for(File child:list) deleteTree(child);
        }
        f.delete();
    }
    private void launch() {
        if(busy || root==null) return;
        String boot=selectedBoot();
        if(new File(root,".recomp-incomplete").exists() || !new File(root,boot).isFile()) {
            status.setText("Game executable missing");
            return;
        }
        startActivity(new Intent(this,GameActivity.class).putExtra("boot",boot));
    }
    private String selectedBoot() {
        return DISC && root!=null ? Ps2Iso.bootName(root,BOOT) : BOOT;
    }
    private void shareReport() {
        StringBuilder out=new StringBuilder("RECOMP MACHINE ANDROID REPORT\n");
        out.append("Package: ").append(getPackageName()).append("\nBoot: ").append(selectedBoot())
            .append("\nAndroid: ").append(Build.VERSION.RELEASE).append("\nDevice: ").append(Build.MODEL)
            .append("\nBoot present: ").append(root!=null && new File(root,selectedBoot()).isFile()).append("\n");
        if(Build.VERSION.SDK_INT>=30) {
            try {
                ActivityManager am=getSystemService(ActivityManager.class);
                for(ApplicationExitInfo exit:am.getHistoricalProcessExitReasons(getPackageName(),0,12)) {
                    if(!exit.getProcessName().endsWith(":game")) continue;
                    out.append("Game process exit reason: ").append(exit.getReason())
                        .append(" status: ").append(exit.getStatus())
                        .append("\nDescription: ").append(exit.getDescription()).append("\n");
                    break;
                }
            } catch(Exception e) { out.append("Exit history unavailable\n"); }
        }
        if(root!=null) {
            File trap=new File(root,".recomp-trap.txt");
            if(trap.isFile()) {
                try(FileInputStream input=new FileInputStream(trap)) {
                    byte[] bytes=new byte[256];
                    int n=input.read(bytes);
                    if(n>0) out.append(new String(bytes,0,n,java.nio.charset.StandardCharsets.UTF_8));
                } catch(IOException e) { out.append("Cannot read instruction report\n"); }
            }
            File log=new File(root,".recomp-runtime.log");
            if(log.isFile()) {
                try(RandomAccessFile input=new RandomAccessFile(log,"r")) {
                    long len=input.length();
                    byte[] first=new byte[(int)Math.min(len,16000)]; input.readFully(first);
                    out.append("\nRuntime log:\n").append(new String(first,java.nio.charset.StandardCharsets.UTF_8));
                    if(len>first.length) {
                        input.seek(Math.max(first.length,len-16000));
                        byte[] tail=new byte[(int)(len-input.getFilePointer())]; input.readFully(tail);
                        out.append("\nRuntime log tail:\n").append(new String(tail,java.nio.charset.StandardCharsets.UTF_8));
                    }
                } catch(IOException e) { out.append("Runtime log unreadable\n"); }
            } else out.append("No runtime log yet\n");
        }
        Intent send=new Intent(Intent.ACTION_SEND); send.setType("text/plain");
        send.putExtra(Intent.EXTRA_TEXT,out.toString());
        startActivity(Intent.createChooser(send,"Share runtime report"));
    }
}
'''

def java_source(boot,disc):
    if not re.fullmatch(r"[A-Z0-9_.-]{1,64}",boot):
        raise ValueError("Invalid Android boot identity")
    return LAUNCHER_JAVA.replace("__BOOT__",boot).replace("__DISC__","true" if disc else "false")

def write(root,read_original,boot,disc,title=None):
    root=Path(root)
    files={
        MANIFEST:patch_manifest(read_original(MANIFEST),title),
        MAIN_CPP:patch_main(read_original(MAIN_CPP))+"\n",
        JAVA_DIR+"/LauncherActivity.java":java_source(boot,disc),
        JAVA_DIR+"/GameActivity.java":GAME_JAVA,
        JAVA_DIR+"/Ps2Iso.java":ps2_iso.SOURCE,
    }
    for name,contents in files.items():
        path=root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.is_file() or path.read_text(encoding="utf-8")!=contents:
            path.write_text(contents,encoding="utf-8")

// Export decompiler results as individual C-like text files.
//@category RecompMachine
import ghidra.app.util.headless.HeadlessScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;

public class ExportFunctions extends HeadlessScript {
    @Override public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length != 1) throw new IllegalArgumentException("Output directory required");
        Path out = Paths.get(args[0]);
        Files.createDirectories(out);
        DecompInterface decomp = new DecompInterface();
        int count = 0, failed = 0;
        boolean timedOut = analysisTimeoutOccurred();
        try {
            if (!decomp.openProgram(currentProgram)) throw new IllegalStateException("Cannot open program");
            FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
            println("Export progress: 0 exported, 0 failed");
            while (it.hasNext() && !monitor.isCancelled()) {
                Function f = it.next();
                DecompileResults r = decomp.decompileFunction(f, 30, monitor);
                if (!r.decompileCompleted() || r.getDecompiledFunction() == null) {
                    failed++;
                } else {
                    String address = f.getEntryPoint().toString().replaceAll("[^A-Za-z0-9_-]", "_");
                    String name = f.getName().replaceAll("[^A-Za-z0-9_-]", "_");
                    if (name.length() > 80) name = name.substring(0, 80);
                    String content = "// " + f.getEntryPoint() + " " + f.getName() + "\n" + r.getDecompiledFunction().getC();
                    Path destination = out.resolve(address + "_" + name + ".c");
                    Path temp = out.resolve(address + ".tmp");
                    Files.write(temp, content.getBytes(StandardCharsets.UTF_8));
                    try {
                        Files.move(temp, destination, StandardCopyOption.ATOMIC_MOVE);
                    } catch (AtomicMoveNotSupportedException e) {
                        Files.move(temp, destination, StandardCopyOption.REPLACE_EXISTING);
                    }
                    count++;
                }
                if ((count + failed) % 25 == 0) {
                    println("Export progress: " + count + " exported, " + failed + " failed");
                }
            }
            println("Export progress: " + count + " exported, " + failed + " failed");
        } finally { decomp.dispose(); }
        Files.write(out.resolve("summary.txt"), ("Exported: " + count + "\nFailed: " + failed + "\nCancelled: " + monitor.isCancelled() + "\nAnalysis timed out: " + timedOut).getBytes(StandardCharsets.UTF_8));
        println("RecompMachine exported " + count + " functions; failed " + failed);
    }
}

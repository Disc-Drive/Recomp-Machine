//@category RecompMachine
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.symbol.SourceType;

public class SeedGba extends GhidraScript {
    @Override public void run() throws Exception {
        Address entry = toAddr(0x08000000L);
        if (!currentProgram.getMemory().contains(entry)) return;
        currentProgram.getSymbolTable().addExternalEntryPoint(entry);
        if (disassemble(entry) && getFunctionAt(entry) == null) {
            createFunction(entry, "rom_entry");
        }
        println("Seeded GBA ROM entry; further ARM/Thumb discovery may require manual analysis.");
    }
}

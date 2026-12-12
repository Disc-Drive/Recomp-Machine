//@category RecompMachine
import ghidra.app.script.GhidraScript;
import ghidra.framework.options.Options;
import ghidra.program.model.address.Address;
import ghidra.program.model.data.ArrayDataType;
import ghidra.program.model.data.ByteDataType;
import ghidra.program.model.lang.Register;
import ghidra.program.model.listing.Program;
import ghidra.program.model.mem.Memory;
import ghidra.program.model.mem.MemoryBlock;
import java.math.BigInteger;

public class SeedGba extends GhidraScript {
    private void region(String name, long address, long size) throws Exception {
        Memory mem = currentProgram.getMemory();
        Address start = toAddr(address);
        if (mem.contains(start)) return;
        MemoryBlock block = mem.createUninitializedBlock(name, start, size, false);
        block.setRead(true);
        block.setWrite(true);
        block.setExecute(false);
    }

    @Override public void run() throws Exception {
        String[] args = getScriptArgs();
        boolean full = args.length > 0 && Boolean.parseBoolean(args[0]);
        boolean raw = args.length < 2 || !args[1].equals("loader");
        Options options = currentProgram.getOptions(Program.ANALYSIS_PROPERTIES);
        String analyzer = "Non-Returning Functions - Discovered";
        if (options.getOptionNames().contains(analyzer)) {
            setAnalysisOption(currentProgram, analyzer, Boolean.toString(full));
            println("Non-returning function discovery: " + (full ? "enabled" : "disabled"));
        } else {
            println("Non-returning function discovery option unavailable");
        }

        if (!raw) {
            println("GBA loader memory map ready");
            return;
        }
        Address entry = toAddr(0x08000000L);
        Memory mem = currentProgram.getMemory();
        MemoryBlock rom = mem.getBlock(entry);
        if (rom == null) throw new IllegalStateException("ROM base address missing");
        rom.setRead(true);
        rom.setWrite(false);
        rom.setExecute(true);
        region("EWRAM", 0x02000000L, 0x40000);
        region("IWRAM", 0x03000000L, 0x8000);
        region("IO", 0x04000000L, 0x400);
        region("Palette", 0x05000000L, 0x400);
        region("VRAM", 0x06000000L, 0x18000);
        region("OAM", 0x07000000L, 0x400);

        // The cartridge header after the entry instruction is data, not code.
        // Only classify it if the fixed GBA header byte and ARM branch agree.
        int instruction = mem.getInt(entry);
        if (rom.getSize() >= 0xc0 && (mem.getByte(entry.add(0xb2)) & 0xff) == 0x96 &&
                (instruction & 0xff000000) == 0xea000000) {
            createData(entry.add(4), new ArrayDataType(ByteDataType.dataType, 0xbc, 1));
        }
        // The cartridge reset branch starts in ARM state. Ghidra's ARM analyzer
        // follows actual interworking branches to discover Thumb code.
        Register tmode = currentProgram.getProgramContext().getRegister("TMode");
        if (tmode != null) currentProgram.getProgramContext().setValue(tmode, entry, entry, BigInteger.ZERO);
        currentProgram.getSymbolTable().addExternalEntryPoint(entry);
        if (disassemble(entry) && getFunctionAt(entry) == null) createFunction(entry, "rom_entry");
        println("GBA memory map ready");
    }
}

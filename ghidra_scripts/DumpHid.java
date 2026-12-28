import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.address.*;
import ghidra.program.model.data.*;
import java.io.*;
import java.util.*;

// Decompiles functions related to HID I/O: callers of HID/file APIs
// (up to 2 levels up) and functions referencing interesting strings.
public class DumpHid extends GhidraScript {
    static final String[] APIS = {"HidD_SetFeature", "HidD_GetFeature", "WriteFile", "ReadFile",
        "HidD_GetAttributes", "HidP_GetCaps", "CreateFileW", "SetupDiGetClassDevsW", "HidD_GetInputReport", "HidD_SetOutputReport"};
    static final String[] KEYS = {"SendData", "GetData", "CheckPsd", "GetPower", "Dpi", "DPI", "EEPROM", "RGB",
        "Macro", "Debounce", "FindDev", "ReportRate", "UsbRate", "GetConnectStatus", "DRead", "Matrix", "LOD", "keyinfo", "Profile", "GetDevVersion"};

    @Override
    public void run() throws Exception {
        String out = getScriptArgs().length > 0 ? getScriptArgs()[0] : "/tmp/hid.c";
        FunctionManager fm = currentProgram.getFunctionManager();
        ReferenceManager rm = currentProgram.getReferenceManager();
        Map<Function, String> sel = new LinkedHashMap<>();

        for (Symbol s : currentProgram.getSymbolTable().getAllSymbols(true)) {
            String n = s.getName();
            for (String a : APIS) {
                if (!n.equals(a)) continue;
                for (Reference r : rm.getReferencesTo(s.getAddress())) {
                    Function f = fm.getFunctionContaining(r.getFromAddress());
                    if (f == null) continue;
                    sel.putIfAbsent(f, "calls " + a);
                    for (Function c : f.getCallingFunctions(monitor)) {
                        sel.putIfAbsent(c, "caller of " + f.getName() + " (" + a + ")");
                        for (Function c2 : c.getCallingFunctions(monitor))
                            sel.putIfAbsent(c2, "caller^2 of " + f.getName() + " (" + a + ")");
                    }
                }
            }
        }
        for (Data d : currentProgram.getListing().getDefinedData(true)) {
            if (!(d.getValue() instanceof String)) continue;
            String v = (String) d.getValue();
            boolean hit = false;
            for (String k : KEYS) if (v.contains(k)) { hit = true; break; }
            if (!hit) continue;
            for (Reference r : rm.getReferencesTo(d.getAddress())) {
                Function f = fm.getFunctionContaining(r.getFromAddress());
                if (f != null) sel.putIfAbsent(f, "string: " + v.replace("\n", "\\n"));
            }
        }

        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        try (PrintWriter w = new PrintWriter(new FileWriter(out))) {
            for (Map.Entry<Function, String> e : sel.entrySet()) {
                Function f = e.getKey();
                DecompileResults r = di.decompileFunction(f, 60, monitor);
                w.println("// ==== " + f.getName() + " @ " + f.getEntryPoint() + "  [" + e.getValue() + "]");
                if (r != null && r.decompileCompleted()) w.println(r.getDecompiledFunction().getC());
                else w.println("// decompile failed");
            }
        }
        println("DumpHid: " + sel.size() + " functions -> " + out);
    }
}

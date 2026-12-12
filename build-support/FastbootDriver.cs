// Windows x64. Select one already staged Zadig WinUSB driver for one present
// bootloader. No INF path, command line, download or USB request from the caller.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text.RegularExpressions;
using Microsoft.Win32;

[assembly: AssemblyTitle("BALMUDA Fastboot Driver")]
[assembly: AssemblyDescription("Select the installed Android Bootloader Interface driver")]
[assembly: DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
internal static class FastbootDriver {
    const string Hardware = @"USB\VID_18D1&PID_D00D";
    static readonly Guid Android = new Guid("F72FE0D4-CBCB-407D-8814-9ED673D0DD6B");
    const int Compatible = 2; // SPDIT_COMPATDRIVER
    const int NoMatch = 10, Ambiguous = 11, Changed = 12, Denied = 13, Failed = 14, Reboot = 15;
    [StructLayout(LayoutKind.Sequential)]
    struct Node { public int size; public Guid cls; public uint dev; public IntPtr reserved; }
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct Driver {
        public int size, kind;
        public IntPtr reserved;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=256)] public string description;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=256)] public string manufacturer;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=256)] public string provider;
        public System.Runtime.InteropServices.ComTypes.FILETIME date;
        public ulong version;
    }
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct Detail {
        public int size;
        public System.Runtime.InteropServices.ComTypes.FILETIME date;
        public int offset, length;
        public IntPtr reserved;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=256)] public string section;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=260)] public string path;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=256)] public string description;
        public ushort firstIdChar;
    }
    [DllImport("cfgmgr32.dll", CharSet=CharSet.Unicode)]
    static extern int CM_Locate_DevNodeW(out uint dev, string id, uint flags);
    [DllImport("cfgmgr32.dll", CharSet=CharSet.Unicode)]
    static extern int CM_Get_Device_Interface_List_SizeW(out uint count, ref Guid guid, string id, int flags);
    [DllImport("setupapi.dll")]
    static extern IntPtr SetupDiCreateDeviceInfoList(IntPtr cls, IntPtr hwnd);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode)]
    static extern bool SetupDiOpenDeviceInfoW(IntPtr set, string id, IntPtr hwnd, int flags, ref Node node);
    [DllImport("setupapi.dll")]
    static extern bool SetupDiBuildDriverInfoList(IntPtr set, ref Node node, int type);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool SetupDiEnumDriverInfoW(IntPtr set, ref Node node, int type, int index, ref Driver driver);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode)]
    static extern bool SetupDiGetDriverInfoDetailW(IntPtr set, ref Node node, ref Driver driver,
                                                 IntPtr detail, int bytes, out int needed);
    [DllImport("setupapi.dll")]
    static extern bool SetupDiDestroyDeviceInfoList(IntPtr set);
    [DllImport("newdev.dll", SetLastError=true)]
    static extern bool DiInstallDevice(IntPtr parent, IntPtr set, ref Node node, ref Driver driver,
                                      int flags, out bool reboot);

    static bool Eligible(string id, uint expected) {
        uint dev, count;
        Guid guid = Android;
        if (CM_Locate_DevNodeW(out dev, id, 0) != 0 || dev != expected ||
            CM_Get_Device_Interface_List_SizeW(out count, ref guid, id, 0) != 0 || count > 2)
            return false;
        using (var key = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Enum\" + id)) {
            if (key == null) return false;
            string service = (string)key.GetValue("Service", "");
            return service == "" || service.Equals("WinUSB", StringComparison.OrdinalIgnoreCase);
        }
    }

    // Use SetupAPI's compatible list and the system-published oem INF. Never
    // stage a new package or use a file from the user's extraction directory.
    static bool Preset(IntPtr set, ref Node node, ref Driver driver) {
        if (!String.Equals(driver.provider, "libwdi", StringComparison.OrdinalIgnoreCase)) return false;
        int bytes = 65536, needed;
        IntPtr ptr = Marshal.AllocHGlobal(bytes);
        try {
            Marshal.WriteInt32(ptr, Marshal.SizeOf(typeof(Detail)));
            if (!SetupDiGetDriverInfoDetailW(set, ref node, ref driver, ptr, bytes, out needed)) return false;
            var info = (Detail)Marshal.PtrToStructure(ptr, typeof(Detail));
            string inf = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "INF");
            if (!String.Equals(Path.GetDirectoryName(info.path), inf, StringComparison.OrdinalIgnoreCase)
                || !Regex.IsMatch(Path.GetFileName(info.path), @"\Aoem[0-9]+\.inf\z", RegexOptions.IgnoreCase)
                || !String.Equals(info.section, "USB_Install", StringComparison.OrdinalIgnoreCase)) return false;
            string text = File.ReadAllText(info.path);
            const RegexOptions flags = RegexOptions.IgnoreCase | RegexOptions.Multiline | RegexOptions.CultureInvariant;
            return Regex.IsMatch(text, "^DeviceID\\s*=\\s*\"VID_18D1&PID_D00D\"\\s*$", flags)
                && Regex.IsMatch(text, "^DeviceGUID\\s*=\\s*\"" + Regex.Escape(Android.ToString("B")) + "\"\\s*$", flags)
                && Regex.IsMatch(text, @"^AddService\s*=\s*WinUSB,", flags)
                && Regex.IsMatch(text, @"^HKR,,DeviceInterfaceGUIDs,0x10000,%DeviceGUID%\s*$", flags);
        } finally { Marshal.FreeHGlobal(ptr); }
    }

    static int Select(string id, bool apply) {
        IntPtr set = SetupDiCreateDeviceInfoList(IntPtr.Zero, IntPtr.Zero);
        if (set == new IntPtr(-1)) return Failed;
        try {
            Node node = new Node { size = Marshal.SizeOf(typeof(Node)) };
            if (!SetupDiOpenDeviceInfoW(set, id, IntPtr.Zero, 0, ref node) || !Eligible(id, node.dev))
                return Changed;
            if (!SetupDiBuildDriverInfoList(set, ref node, Compatible)) return Failed;
            Driver selected = new Driver();
            for (int i = 0; ; ++i) {
                Driver d = new Driver { size = Marshal.SizeOf(typeof(Driver)) };
                if (!SetupDiEnumDriverInfoW(set, ref node, Compatible, i, ref d)) {
                    if (Marshal.GetLastWin32Error() != 259) return Failed; // ERROR_NO_MORE_ITEMS
                    break;
                }
                if (!Preset(set, ref node, ref d)) continue;
                if (selected.size != 0) return Ambiguous;
                selected = d;
            }
            if (selected.size == 0) return NoMatch;
            if (!apply) return 0;
            if (!Eligible(id, node.dev)) return Changed;
            bool reboot;
            if (!DiInstallDevice(IntPtr.Zero, set, ref node, ref selected, 0, out reboot)) return Failed;
            return reboot ? Reboot : 0;
        } finally { SetupDiDestroyDeviceInfoList(set); }
    }

    static int Main(string[] args) {
        if (args.Length != 2 || !Regex.IsMatch(args[1], @"\A[A-Za-z0-9_.:-]{1,128}\z")) return Failed;
        string id = Hardware + "\\" + args[1];
        try {
            if (args[0] == "--apply") {
                if (!new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator))
                    return Denied;
                return Select(id, true);
            }
            if (args[0] != "--probe" && args[0] != "--request") return Failed;
            int status = Select(id, false);
            if (status != 0 || args[0] == "--probe") return status;
            var launch = new ProcessStartInfo(Assembly.GetExecutingAssembly().Location, "--apply " + args[1]) {
                UseShellExecute = true, Verb = "runas", WorkingDirectory = Environment.SystemDirectory
            };
            using (var child = Process.Start(launch)) {
                child.WaitForExit();
                return child.ExitCode;
            }
        } catch (Win32Exception ex) { return ex.NativeErrorCode == 1223 ? Denied : Failed; }
          catch (Exception) { return Failed; }
    }
}

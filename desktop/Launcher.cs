using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("TL仿真工坊")]
[assembly: AssemblyProduct("TLSim Workbench")]
[assembly: AssemblyVersion("1.1.0.0")]

internal static class Launcher {
    [STAThread]
    static void Main() {
        try {
            string cache = Path.Combine(Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData), "TLSim Workbench", "runtime");
            string home = Path.Combine(cache, Build.Id);
            if (!Directory.Exists(home)) {
                Directory.CreateDirectory(cache);
                string stage = Path.Combine(cache, Guid.NewGuid().ToString("N"));
                try {
                    using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("bundle.zip"))
                    using (var archive = new ZipArchive(stream, ZipArchiveMode.Read))
                        archive.ExtractToDirectory(stage);
                    try { Directory.Move(stage, home); }
                    catch (IOException) { if (!Directory.Exists(home)) throw; }
                } finally {
                    if (Directory.Exists(stage)) Directory.Delete(stage, true);
                }
            }
            Process.Start(new ProcessStartInfo(Path.Combine(home, "TLSim.exe")) {
                WorkingDirectory = home, UseShellExecute = false
            });
        } catch (Exception e) {
            MessageBox.Show(e.Message, "TL仿真工坊", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}

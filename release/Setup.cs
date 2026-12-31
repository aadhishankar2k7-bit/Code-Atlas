// Per-user installer. No elevation, network, startup tasks or project access.
using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using System.Drawing;
using System.Security.Cryptography;

internal static class Setup
{
    static readonly string Folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Code Atlas");
    static readonly string Target = Path.Combine(Folder, "Code Atlas.exe");
    static readonly string Shortcut = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Code Atlas.lnk");
    static readonly string Receipt = Path.Combine(Folder, "installed.sha256");

    static string Digest(Stream source)
    {
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(source)).Replace("-", "");
    }

    static Stream Payload()
    {
        return Assembly.GetExecutingAssembly().GetManifestResourceStream("CodeAtlas");
    }

    static bool Owned()
    {
        if (!File.Exists(Receipt) || !File.Exists(Target)) return false;
        using (var source = File.OpenRead(Target))
            return Digest(source) == File.ReadAllText(Receipt);
    }

    static void Install()
    {
        Directory.CreateDirectory(Folder);
        if ((File.Exists(Target) || File.Exists(Shortcut) || File.Exists(Receipt)) && !Owned())
            throw new IOException("The existing app or shortcut was created outside Setup. Move it first.");
        string temporary = Path.Combine(Folder, Path.GetRandomFileName());
        try
        {
            using (Stream input = Payload())
            using (var output = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write))
                input.CopyTo(output);
            string hash;
            using (var file = File.OpenRead(temporary)) hash = Digest(file);
            using (var input = Payload())
                if (hash != Digest(input)) throw new IOException("The installation copy is incomplete.");
            if (File.Exists(Target)) File.Replace(temporary, Target, null);
            else File.Move(temporary, Target);
            File.WriteAllText(Receipt, hash);
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic link = shell.CreateShortcut(Shortcut);
            link.TargetPath = Target;
            link.WorkingDirectory = Folder;
            link.IconLocation = Target + ",0";
            link.Save();
            Marshal.FinalReleaseComObject(link);
            Marshal.FinalReleaseComObject(shell);
        }
        finally { if (File.Exists(temporary)) File.Delete(temporary); }
    }

    static void Remove()
    {
        if (!Owned()) throw new IOException("The installed copy has changed. No files were removed.");
        File.Delete(Target);
        File.Delete(Receipt);
        File.Delete(Shortcut);
        if (Directory.GetFileSystemEntries(Folder).Length == 0) Directory.Delete(Folder);
    }

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length == 1 && args[0] == "--verify")
        {
            using (var input = Payload()) Console.WriteLine(Digest(input));
            return 0;
        }
        Application.EnableVisualStyles();
        var window = new Form {
            Text="Code Atlas Setup", Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath),
            StartPosition=FormStartPosition.CenterScreen, ClientSize=new Size(514,242),
            MaximizeBox=false, FormBorderStyle=FormBorderStyle.FixedDialog,
            BackColor=Color.FromArgb(23,23,26), ForeColor=Color.White, Font=new Font("Segoe UI",10)
        };
        var heading = new Label {Text="Code Atlas", Font=new Font("Segoe UI Semibold",19),AutoSize=true,Top=22,Left=24};
        var note = new Label {Text="Install for your Windows account and add a Start menu shortcut.\\nRun Setup again to update or remove the app.".Replace("\\n","\n"),Left=26,Top=79,Width=475,Height=50};
        var path = new Label {Text=Folder,AutoEllipsis=true,Left=26,Top=139,Width=466,Height=27,ForeColor=Color.Silver};
        bool installed = File.Exists(Receipt);
        var go = new Button {Text=installed?"Update":"Install",Left=375,Top=180,Width=110,Height=36,FlatStyle=FlatStyle.Flat,BackColor=Color.White,ForeColor=Color.Black};
        var remove = new Button {Text="Uninstall",Left=26,Top=180,Width=110,Height=36,FlatStyle=FlatStyle.Flat,Visible=installed};
        window.Controls.AddRange(new Control[] {heading,note,path,go,remove});
        go.Click += delegate {
            try { Install(); MessageBox.Show("Open Code Atlas from the Start menu.","Installed"); window.Close(); }
            catch (Exception e) { MessageBox.Show(e.Message,"Setup could not finish"); }
        };
        remove.Click += delegate {
            if (MessageBox.Show("Remove the installed app and its shortcut?", "Uninstall", MessageBoxButtons.YesNo) != DialogResult.Yes) return;
            try { Remove(); window.Close(); }
            catch (Exception e) { MessageBox.Show(e.Message,"Uninstall could not finish"); }
        };
        Application.Run(window);
        return 0;
    }
}

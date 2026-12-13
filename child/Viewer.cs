// SPDX-License-Identifier: AGPL-3.0-only
using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Rdp;

class ControlHost : AxHost
{
    public ControlHost() : base("a0c63c30-f08d-4ab4-907c-34905d770c7d") {}
    public object Com { get { return GetOcx(); } }
}

class Viewer : Form
{
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("wtsapi32.dll")] static extern bool WTSIsChildSessionsEnabled(out bool state);
    [DllImport("wtsapi32.dll")] static extern bool WTSEnableChildSessions(bool state);

    ControlHost host = new ControlHost();
    IMsRdpClient10 client;

    protected override bool ShowWithoutActivation { get { return true; } }

    Viewer()
    {
        Text = "Windows Computer Use MCP  |  Child desktop  1920 x 1080";
        var area = Screen.PrimaryScreen.WorkingArea;
        int scale = Math.Min(80, Math.Min((area.Width - 48) / 16, (area.Height - 80) / 9));
        ClientSize = new Size(16 * scale, 9 * scale);
        StartPosition = FormStartPosition.Manual;
        Location = new Point(area.Right - Width - 16, area.Bottom - Height - 16);
        host.Dock = DockStyle.Fill;
        Controls.Add(host);
        Shown += delegate { BeginInvoke((Action)Connect); };
        FormClosing += delegate {
            try { if (client != null && client.Connected == 1) client.Disconnect(); }
            catch (COMException) {}
        };
    }

    void Connect()
    {
        try {
            client = (IMsRdpClient10)host.Com;
            var settings = (IMsRdpExtendedSettings)host.Com;
            object enabled = true;
            settings.set_Property("ConnectToChildSession", ref enabled);
            if (!(bool)settings.get_Property("ConnectToChildSession"))
                throw new InvalidOperationException("Child connections unavailable");
            client.Server = "localhost";
            client.DesktopWidth = 1920;
            client.DesktopHeight = 1080;
            client.ColorDepth = 32;
            var options = client.AdvancedSettings9;
            options.EnableCredSspSupport = true;
            options.SmartSizing = true;
            options.RedirectClipboard = false;
            options.RedirectDrives = false;
            options.RedirectPrinters = false;
            options.AudioRedirectionMode = 2;
            ComEventsHelper.Combine(host.Com, typeof(IMsTscAxEvents).GUID, 4,
                new IMsTscAxEvents_OnDisconnectedEventHandler(delegate(int reason) {
                    if (!Disposing && IsHandleCreated) BeginInvoke((Action)Close);
                }));
            client.Connect();
        } catch (Exception ex) {
            MessageBox.Show(ex.Message, "Child connection failed");
            Close();
        }
    }

    [STAThread] static void Main(string[] args)
    {
        if (args.Length == 1 && (args[0] == "enable" || args[0] == "disable")) {
            if (!WTSEnableChildSessions(args[0] == "enable"))
                MessageBox.Show("Could not change Child Sessions. Check administrator rights.");
            return;
        }
        bool enabled;
        if (!WTSIsChildSessionsEnabled(out enabled) || !enabled) {
            MessageBox.Show("Enable Windows Child Sessions first. See the setup guide.");
            return;
        }
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.Run(new Viewer());
    }
}

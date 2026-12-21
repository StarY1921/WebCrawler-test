using System;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

class Station : Form {
    const string Root = "https://starry.invalid/";
    readonly WebView2 view = new WebView2();
    readonly bool proof;
    bool ready;
    static readonly string Folder = AppDomain.CurrentDomain.BaseDirectory;

    [STAThread]
    static int Main(string[] args) {
        Console.SetIn(new StreamReader(Console.OpenStandardInput(),new UTF8Encoding(false)));
        Console.SetOut(new StreamWriter(Console.OpenStandardOutput(),new UTF8Encoding(false)){AutoFlush=true});
        Application.EnableVisualStyles();
        Application.Run(new Station(Array.IndexOf(args,"--proof") >= 0));
        return Environment.ExitCode;
    }

    Station(bool check) {
        proof = check;
        Text = "星  STARRY    /    信息观测站";
        Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode = AutoScaleMode.Dpi;
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new System.Drawing.Size(900,615);
        var screen = Screen.PrimaryScreen.WorkingArea;
        Size = new System.Drawing.Size(Math.Min(1450,screen.Width),Math.Min(900,screen.Height));
        BackColor = System.Drawing.Color.FromArgb(242,243,238);
        var splash = new Label {Text="✦    S T A R R Y     /     星", Dock=DockStyle.Fill,
            Font=new System.Drawing.Font("Segoe UI",24,System.Drawing.FontStyle.Bold),
            TextAlign=System.Drawing.ContentAlignment.MiddleCenter};
        Controls.Add(splash);
        view.Dock = DockStyle.Fill;
        view.DefaultBackgroundColor = BackColor;
        Controls.Add(view);
        Shown += async (s,e) => {
            try {
                var profile = Path.GetFullPath(Path.Combine(Folder,"..","data",proof ? "Verify" : "StarryWebView"));
                Directory.CreateDirectory(profile);
                var env = await CoreWebView2Environment.CreateAsync(null,profile);
                await view.EnsureCoreWebView2Async(env);
                var core = view.CoreWebView2;
                core.Settings.AreDefaultContextMenusEnabled = false;
                core.Settings.AreDevToolsEnabled = false;
                core.Settings.IsStatusBarEnabled = false;
                core.SetVirtualHostNameToFolderMapping("starry.invalid",Path.Combine(Folder,"web"),
                    CoreWebView2HostResourceAccessKind.Deny);
                core.NavigationStarting += (a,b) => { b.Cancel = b.Uri != Root+"index.html"; };
                core.NewWindowRequested += (a,b) => { b.Handled=true; };
                core.PermissionRequested += (a,b) => { b.State=CoreWebView2PermissionState.Deny; };
                core.WebMessageReceived += (a,b) => {
                    if(b.Source != Root+"index.html") return;
                    if(b.WebMessageAsJson == "\"ready\"") {ready=true; splash.Hide(); return;}
                    if(b.WebMessageAsJson.Length < 16384) Console.WriteLine(b.WebMessageAsJson);
                };
                core.ProcessFailed += (a,b) => {if(b.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited) Fail();};
                core.Navigate(Root+"index.html");
                Listen();
                for(int n=0;n<150 && !ready;n++) await Task.Delay(100);
                if(IsDisposed) return;
                if(!ready) {Fail(); return;}
                if(proof) await Verify();
            } catch(Exception ex) {Console.Error.WriteLine(ex.ToString()); Fail();}
        };
    }

    void Fail(){ Environment.ExitCode=4; if(!IsDisposed) Close(); }

    async void Listen(){
        try {
            while(!IsDisposed) {
                string result=await Task.Run(()=>Console.ReadLine());
                if(result==null) { Close(); return; }
                if(!IsDisposed) view.CoreWebView2.PostWebMessageAsJson(result);
            }
        } catch(Exception) {if(!IsDisposed) Fail();}
    }

    async Task Verify() {
        foreach(string name in new[]{"home","port","space","line","cut","dial","factory","sample","archive","review"}) {
            await view.ExecuteScriptAsync("window.verify('"+name+"')");
            await Task.Delay(1650);
            string state = await view.ExecuteScriptAsync("document.body.dataset.proof");
            Console.Error.WriteLine(name+" "+state);
            if(state=="null" || state.IndexOf(name)<0) {Fail();return;}
            using(var stream=File.Create(Path.Combine(Folder,name+".png")))
                await view.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
        }
        Close();
    }
}
